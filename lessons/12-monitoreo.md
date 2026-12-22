# 12 — Monitorear un backend

[Índice del curso](../README.md). Sigue a [11 — CI/CD](11-ci-cd.md) y usa el mismo cluster de EKS, con `demo` desplegado en el namespace `backend`. Esta lección es opcional: necesita el laboratorio de AWS en pie y genera costos mientras exista. Instalarás Prometheus, Alertmanager y Grafana, medirás la API y harás saltar una alerta.

El throttling de CPU de la [04b](04b-recursos.md) no aparece en los logs de la app. Los logs cuentan lo que el programa decidió escribir. Las **métricas** cuentan lo que pasa aunque nadie lo escriba, y puedes consultarlas y alertar sobre ellas.

## 1. Qué mirar

Para un servicio, empieza por tres señales, conocidas como **RED**:

| Señal | Pregunta | En esta API |
| --- | --- | --- |
| **R**ate | ¿Cuántas peticiones llegan? | `http_requests_total` |
| **E**rrors | ¿Cuántas fallan? | las de `status` 5xx |
| **D**uration | ¿Cuánto tardan? | `http_request_duration_seconds` |

Y las de la plataforma, que ya tienes sin escribir código: reinicios del contenedor, `OOMKilled`, CPU frente a su límite y si Prometheus llega a raspar el servicio. Las dos mitades responden a preguntas distintas: RED dice si los usuarios sufren; las de plataforma, por qué.

## 2. La API expone `/metrics`

Prometheus **tira** de las métricas: cada pocos segundos hace `GET /metrics` a cada Pod. [`app/server.py`](../app/server.py) lo implementa en formato de texto, sin dependencias. Abre un túnel y míralo:

```bash
kubectl --context eks-backend-demo -n backend port-forward svc/demo 8080:80
```

```bash
curl -fsS http://127.0.0.1:8080/ >/dev/null
curl -s http://127.0.0.1:8080/fail
curl -fsS http://127.0.0.1:8080/metrics | grep -v '^#' | grep -v _bucket
```

```text
http_requests_total{path="/",status="200"} 1
http_requests_total{path="/fail",status="500"} 1
http_request_duration_seconds_sum{path="/"} 0.000212
http_request_duration_seconds_count{path="/"} 1
app_info{version="3f9c1e2…"} 1
```

- **`http_requests_total`** es un *contador*: solo sube (y vuelve a cero si el Pod reinicia). Lo útil no es su valor sino su ritmo: `rate()`.
- **`http_request_duration_seconds`** es un *histograma*: cuenta cuántas peticiones cayeron en cada tramo de duración (`_bucket`), y con eso se calculan percentiles.
- **`app_info`** vale siempre 1 y lleva la versión como etiqueta. Como la imagen se construye con `APP_VERSION=$GITHUB_SHA`, esta métrica te dice qué commit corre de verdad.
- **`/fail`** devuelve un 500 a propósito, igual que `/burn` gasta CPU: son controles para practicar. Una API real no los tiene.

Dos decisiones que importan en cualquier servicio:

- **La etiqueta `path` solo toma valores conocidos.** Una ruta inventada por un cliente (`/ruta-aleatoria-123`) se cuenta como `other`. Si la etiqueta aceptara cualquier valor, un escáner de rutas crearía miles de series y llenaría la memoria de Prometheus. Es el error clásico: *cardinalidad sin límite*. Por la misma razón, no pongas IDs de petición ni de usuario en etiquetas.
- **No hay nada sensible.** Un test lo comprueba: el token no aparece en `/metrics`. Cualquiera que pueda llegar al puerto lo lee.

Cierra el túnel. Los probes de readiness llaman a `/health` cada 5 segundos y también se cuentan, así que las consultas de abajo excluyen ese `path`.

## 3. Instalar la pila (plataforma)

Prometheus, Alertmanager y Grafana se instalan una vez por cluster y los usan todos los equipos. Es trabajo de plataforma, así que no lo hace el pipeline: usa las credenciales con las que creaste el cluster. Los valores del laboratorio están en [`infra/monitoring/values.yaml`](../infra/monitoring/values.yaml) y se instalan con el chart [kube-prometheus-stack](https://github.com/prometheus-community/helm-charts/tree/main/charts/kube-prometheus-stack):

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm --kube-context eks-backend-demo upgrade --install kube-prometheus-stack \
  prometheus-community/kube-prometheus-stack --version 94.1.0 \
  --namespace monitoring --create-namespace \
  -f infra/monitoring/values.yaml --wait --timeout 15m
```

Los valores toman decisiones pensadas para un laboratorio que se borra entero:

- **Sin volúmenes persistentes.** Prometheus guarda 6 horas en un `emptyDir`: si su Pod reinicia, pierde los datos. Un volumen EBS es justo lo que sobrevive a `tofu destroy` y sigue cobrándote. En producción usarías almacenamiento persistente o un servicio gestionado.
- **Sin LoadBalancer ni Ingress.** Entras con `port-forward`.
- **Sin los componentes del control plane.** En EKS no puedes raspar etcd, el scheduler ni el controller manager: dejarlos activos solo produciría alertas falsas.
- **Recursos acotados**, con las mismas reglas de la [04b](04b-recursos.md): requests pequeñas y un limit por componente.
- **Sin filtro por release.** Prometheus puede leer los `ServiceMonitor` y `PrometheusRule` de la app aunque no los haya instalado Helm.

Comprueba que cabe en el nodo. Un `t3.medium` tiene unos 17 huecos de Pod y la pila añade unos 6:

```bash
kubectl --context eks-backend-demo -n monitoring get pods
kubectl --context eks-backend-demo describe node | grep -A8 'Allocated resources'
```

Si `Allocated resources` se acerca al 100% de CPU o memoria, o algún Pod queda `Pending` con `Insufficient`, el nodo es pequeño: sube `instance_types` en `infra/main.tf` y vuelve a aplicar.

## 4. Que Prometheus raspe la API

Prometheus no sabe qué Services medir. Se lo dice un **ServiceMonitor**, un recurso que instala la pila, y el equipo del backend lo mantiene junto a su código: [`app/k8s/monitoring/servicemonitor.yaml`](../app/k8s/monitoring/servicemonitor.yaml) selecciona el Service `demo` por su propia label `app: demo` (no por el `selector` de sus Pods) y raspa su puerto `http` en `/metrics` cada 15 segundos. Por eso [`service.yaml`](../app/k8s/service.yaml) lleva esa label y nombra su puerto.

Como el Service y los recursos de monitoreo no los aplica el workflow (su rol solo toca Deployments), los aplicas tú:

```bash
kubectl --context eks-backend-demo apply -f app/k8s/service.yaml -f app/k8s/monitoring/
```

Abre Prometheus:

```bash
kubectl --context eks-backend-demo -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090:9090
```

En <http://127.0.0.1:9090/targets> debe aparecer `serviceMonitor/backend/demo/0` en estado `UP`. Si falta, revisa que el Service tenga la label `app: demo` y el puerto nombrado `http`; si está `DOWN`, la API no responde en `/metrics`. En **Graph**, la consulta `up{job="demo"}` devuelve `1`. Deja este túnel abierto.

## 5. Genera tráfico y lee las métricas

En otra terminal, abre un túnel a la API y genera tráfico mixto durante unos dos minutos:

```bash
kubectl --context eks-backend-demo -n backend port-forward svc/demo 8080:80
```

```bash
for i in $(seq 1 90); do
  curl -s http://127.0.0.1:8080/ >/dev/null
  curl -s "http://127.0.0.1:8080/burn?seconds=1" >/dev/null
  if [ $((i % 20)) -eq 0 ]; then curl -s http://127.0.0.1:8080/fail >/dev/null; fi
  sleep 0.3
done
```

Un `/fail` cada 20 vueltas da alrededor de un 2% de errores: se ve en las consultas, pero queda por debajo del umbral de la alerta de la sección 7, que harás saltar a propósito más adelante.

Ejecuta estas consultas en la pestaña **Graph** (dale 30 segundos para que haya datos). Todas usan `rate()` sobre una ventana de un minuto:

```promql
# Rate: peticiones por segundo, por ruta y estado
sum by (path, status) (rate(http_requests_total{job="demo", path!="/health"}[1m]))

# Errors: proporción de 5xx
sum(rate(http_requests_total{job="demo", status=~"5..", path!="/health"}[1m]))
  / sum(rate(http_requests_total{job="demo", path!="/health"}[1m]))

# Duration: p95 por ruta
histogram_quantile(0.95, sum by (le, path) (rate(http_request_duration_seconds_bucket{job="demo"}[1m])))
```

El p95 de `/burn` ronda 1 segundo; el de `/` es de milisegundos. Una media de todo mezclado ocultaría esa diferencia: por eso se mide por ruta y con percentiles.

Y las de plataforma, con lo que ya conoces:

```promql
# La versión que corre (el SHA del commit desplegado)
app_info

# CPU del contenedor: sube hacia su limit (200m) mientras dura /burn
rate(container_cpu_usage_seconds_total{namespace="backend", container="app"}[1m])

# Throttling: la fracción de periodos en que el kernel frenó al contenedor (lección 04b)
rate(container_cpu_cfs_throttled_periods_total{namespace="backend", container="app"}[1m])
  / rate(container_cpu_cfs_periods_total{namespace="backend", container="app"}[1m])

# Reinicios y motivo de la última muerte
kube_pod_container_status_restarts_total{namespace="backend", container="app"}
kube_pod_container_status_last_terminated_reason{namespace="backend", reason="OOMKilled"}
```

Con el Pod sano, las dos últimas valen 0 o no devuelven series. Si algún día un `OOMKilled` lo reinicia, será ahí donde lo veas, aunque los logs estén en silencio.

## 6. Grafana

Prometheus responde consultas; Grafana las dibuja. Abre un túnel y busca la contraseña del usuario `admin` en el Secret que crea el chart:

```bash
kubectl --context eks-backend-demo -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80
kubectl --context eks-backend-demo -n monitoring get secret kube-prometheus-stack-grafana \
  -o jsonpath='{.data.admin-password}' | base64 -d; echo
```

En <http://127.0.0.1:3000>, el chart ya trae dashboards de Kubernetes. Abre **Dashboards → Kubernetes / Compute Resources / Pod**, elige el namespace `backend` y el Pod `demo-…`: verás CPU y memoria frente a sus requests y limits, que es lo que configuraste en la [04b](04b-recursos.md). Para tus propias consultas, usa **Explore** con el origen *Prometheus* y pega los PromQL de arriba. Esta contraseña es solo del laboratorio; en producción, el acceso a Grafana va por el SSO de la empresa.

## 7. Alertas

Un dashboard solo sirve si alguien lo mira. Una **alerta** avisa cuando una condición se cumple durante un tiempo. [`app/k8s/monitoring/prometheusrule.yaml`](../app/k8s/monitoring/prometheusrule.yaml) define tres para `demo`:

| Alerta | Se dispara si… |
| --- | --- |
| `DemoHighErrorRatio` | más del 5% de las peticiones (sin probes) devuelven 5xx durante 1 minuto |
| `DemoDown` | Prometheus no puede raspar ningún Pod de `demo` durante 1 minuto |
| `DemoContainerRestarting` | el contenedor reinició en los últimos 10 minutos |

La cláusula `for:` evita que un pico de un segundo despierte a alguien. Aquí es de 1 minuto para ver el resultado en una demo; en producción suele ser de 5 a 15.

Provócala con solo errores:

```bash
for i in $(seq 1 600); do curl -s http://127.0.0.1:8080/fail >/dev/null; sleep 0.2; done
```

En <http://127.0.0.1:9090/alerts>, `DemoHighErrorRatio` pasa de *Inactive* a **Pending** (la condición se cumple, pero aún no pasó el `for:`) y, un minuto después, a **Firing**. Prometheus entonces se la entrega a **Alertmanager**, que agrupa, silencia y decide a quién avisar:

```bash
kubectl --context eks-backend-demo -n monitoring port-forward svc/kube-prometheus-stack-alertmanager 9093:9093
```

En <http://127.0.0.1:9093> aparece la alerta activa. El laboratorio no la envía a ningún sitio (`receiver: "null"`); en producción, esa ruta apunta a Slack, correo o a una herramienta de guardias. Cuando el bucle termina y los errores salen de la ventana, la alerta pasa a *resolved* sola.

## 8. Con el pipeline

Haz un cambio visible en `app/server.py`, sube a la rama por defecto y espera a que el [pipeline de la lección 11](11-ci-cd.md) despliegue. Después de `rollout status`, consulta otra vez `app_info`: la serie con la versión anterior deja de actualizarse y aparece una con el SHA nuevo. El pipeline comprueba que el servicio responde; las métricas te dicen cómo se comporta **después**, con tráfico real. Un despliegue sano a las 3 de la tarde puede degradarse a las 3 de la mañana, y ahí no hay `rollout status` que lo vea.

## 9. Qué es esto y qué no

- **Es efímero.** Seis horas de datos y sin réplicas: sirve para aprender, no para sobrevivir a un reinicio.
- **En producción, este Prometheus suele solo recolectar.** Raspa los Pods igual que aquí (o lo hace Grafana Alloy, que entiende los mismos `ServiceMonitor`) y envía los datos con `remote_write` a un almacenamiento de largo plazo: Mimir, Grafana Cloud o Amazon Managed Prometheus. Junto con Loki para los logs y Tempo para las trazas, es lo que se conoce como **stack LGTM** (Loki, Grafana, Tempo, Mimir). No lo instalamos porque cada pieza necesita almacenamiento en S3 y no cabe en un nodo de laboratorio, pero lo que escribiste aquí sigue valiendo: el formato de `/metrics`, el `ServiceMonitor`, el PromQL y las alertas funcionan igual. Cambia dónde se guardan los datos y quién opera ese almacenamiento.
- **Faltan logs y trazas.** Las métricas dicen *qué* y *cuánto*; las trazas de [OpenTelemetry](10-diseno-backend.md#6-opentelemetry-seguir-una-petición-entre-servicios) dicen *dónde* (en LGTM las guarda Tempo); los logs, *por qué* (Loki). Son tres señales complementarias. La búsqueda de logs centralizada tampoco la trae Kubernetes.
- **Alertar sobre síntomas.** Alerta por lo que sufre el usuario (errores, latencia, caída), no por cada métrica rara. La CPU al 90% sin errores no despierta a nadie.
- **Objetivos de servicio (SLO).** Alertar sobre cuánto del presupuesto de errores se consume es el siguiente nivel; aquí nos quedamos en umbrales simples.

## 10. Limpiar

Los recursos de monitoreo de la API viven en `backend`; la pila, en `monitoring`. Antes de destruir la infraestructura, desinstala la pila:

```bash
kubectl --context eks-backend-demo delete -f app/k8s/monitoring/
helm --kube-context eks-backend-demo uninstall kube-prometheus-stack -n monitoring
kubectl --context eks-backend-demo delete namespace monitoring
```

Helm no borra los CRDs que instaló (`ServiceMonitor`, `PrometheusRule`…). No importa si vas a ejecutar `tofu destroy`, que se lleva el cluster entero; sí importa si quieres reutilizarlo. Como no hay volúmenes ni balanceadores, el borrado de la VPC no se queda bloqueado. Después, sigue el [paso 6 del README](../README.md#6-borrar-el-laboratorio).
