#!/usr/bin/env python3
"""Ejemplo de OpenTelemetry: una traza que cruza dos servicios.

No forma parte de la API: el Dockerfile solo copia server.py y nada del curso
lo despliega. Sirve para ver en código lo que explica la lección 10:

  1. Configurar el SDK una vez al arrancar (nombre del servicio y exportador).
  2. Abrir un span por petición y propagar el contexto al llamar a otro servicio.
  3. Poner el trace_id en los logs para saltar del evento a la traza.

Aquí "orders" y "payments" corren en el mismo proceso, cada uno con su propio
servidor HTTP, para que se pueda ejecutar sin cluster:

    python -m venv .venv && . .venv/bin/activate
    pip install opentelemetry-sdk opentelemetry-exporter-otlp-proto-http
    python app/examples/otel_tracing.py

Sin OTEL_EXPORTER_OTLP_ENDPOINT, los spans salen por la terminal. Verás que
los tres comparten el mismo trace_id y que cada uno apunta a su padre
(parent_id). En un cluster, cada servicio sería su propio Deployment con:

    env:
      - name: OTEL_SERVICE_NAME
        value: orders
      - name: OTEL_EXPORTER_OTLP_ENDPOINT   # lo da plataforma, normalmente un Collector
        value: http://otel-collector.observability:4318

En un servicio real casi nunca se escriben los spans a mano: las bibliotecas
de instrumentación (Flask, FastAPI, requests, psycopg...) crean los de HTTP y
base de datos y propagan el contexto solas. Aquí van a mano para que se vea
qué hacen por dentro.
"""

import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from opentelemetry import propagate, trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)
from opentelemetry.trace import SpanKind, Status, StatusCode


# --- 1. SDK: una vez por proceso, al arrancar --------------------------------
def provider_for(service_name):
    """Un TracerProvider por servicio. En un servicio real hay uno solo y el
    nombre sale de OTEL_SERVICE_NAME; aquí son dos porque conviven en un proceso."""
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        # Lee el endpoint de la variable y envía en lotes, sin frenar las peticiones.
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    else:
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    return provider


orders_provider = provider_for("orders")
payments_provider = provider_for("payments")
orders_tracer = orders_provider.get_tracer("orders")
payments_tracer = payments_provider.get_tracer("payments")


# --- 3. Logs con trace_id ----------------------------------------------------
def log(service, event, **fields):
    ctx = trace.get_current_span().get_span_context()
    line = {"service": service, "event": event, "trace_id": format(ctx.trace_id, "032x")}
    print(json.dumps(line | fields), flush=True)


# --- payments: recibe el contexto en las cabeceras ---------------------------
class Payments(BaseHTTPRequestHandler):
    def do_POST(self):
        # traceparent viene en las cabeceras: este span es hijo del de orders.
        parent = propagate.extract(self.headers)
        with payments_tracer.start_as_current_span(
            "POST /charge", context=parent, kind=SpanKind.SERVER
        ) as span:
            span.set_attribute("http.request.method", "POST")
            span.set_attribute("http.route", "/charge")
            with payments_tracer.start_as_current_span("consulta a DB"):
                time.sleep(0.3)  # la parte lenta de la traza
            log("payments", "charge_completed")
            span.set_attribute("http.response.status_code", 200)
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, *args):
        pass


# --- orders: llama a payments y propaga el contexto ---------------------------
class Orders(BaseHTTPRequestHandler):
    payments_url = ""

    def do_POST(self):
        with orders_tracer.start_as_current_span(
            "POST /orders", context=propagate.extract(self.headers), kind=SpanKind.SERVER
        ) as span:
            span.set_attribute("http.request.method", "POST")
            span.set_attribute("http.route", "/orders")
            status = 201
            try:
                self.charge()
            except OSError as exc:
                span.record_exception(exc)
                span.set_status(Status(StatusCode.ERROR))
                status = 502
            log("orders", "order_created", status=status)
            span.set_attribute("http.response.status_code", status)
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def charge(self):
        with orders_tracer.start_as_current_span("POST payments/charge", kind=SpanKind.CLIENT):
            headers = {}
            # 2. Propagación: escribe traceparent con el span actual como padre.
            # Sin esto, payments empezaría una traza nueva y no se verían juntas.
            propagate.inject(headers)
            req = urllib.request.Request(self.payments_url, method="POST", headers=headers)
            urllib.request.urlopen(req, timeout=5).close()

    def log_message(self, *args):
        pass


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    payments = serve(Payments)
    Orders.payments_url = f"http://127.0.0.1:{payments.server_port}/charge"
    orders = serve(Orders)
    urllib.request.urlopen(
        urllib.request.Request(f"http://127.0.0.1:{orders.server_port}/orders", method="POST"),
        timeout=10,
    ).close()
    orders.shutdown()
    payments.shutdown()
    # Al apagar, el SDK envía los spans que queden en el lote. Sin esto se pierden.
    orders_provider.shutdown()
    payments_provider.shutdown()
