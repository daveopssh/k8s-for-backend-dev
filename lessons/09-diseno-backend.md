# 09 — Diseñar y desplegar un backend en Kubernetes

[Índice del curso](../README.md). Sigue a [08 — Operaciones](08-operaciones.md). Al final desplegarás una versión nueva de la misma API: primero en kind y, opcionalmente, con GitHub Actions, ECR y EKS.

## 1. Cómo organizar los manifiestos

En el repo de un backend, guarda juntos el código, el Dockerfile y los manifiestos que definen cómo corre tu servicio. Por ejemplo:

```text
orders/
├── src/
├── Dockerfile
└── k8s/
    ├── deployment.yaml
    └── service.yaml
```

El `Deployment` dice qué imagen corre y cómo arranca. El `Service` le da un nombre estable dentro del cluster. Si plataforma ya mantiene un Gateway compartido, tu repo puede incluir el `HTTPRoute` de tu API sin hacerse dueño del Gateway. Es la separación que vimos en la [parte 06](06-ingress-gateway.md).

Sube a Git los manifiestos y las referencias a Secrets, no los valores sensibles. Empieza con YAML plano. No necesitas un chart propio para desplegar dos archivos. Para el laboratorio usaremos [`deployment-03.yaml`](../manifests/deployment-03.yaml) y [`service.yaml`](../manifests/service.yaml).

## 2. Variables de entorno y Secrets

En nuestra API, `MESSAGE` es configuración normal; `API_TOKEN` es sensible. Para Python ambos son variables de entorno, pero Kubernetes obtiene sus valores de sitios distintos:

```yaml
env:
  - name: MESSAGE
    value: hola desde el deployment
  - name: API_TOKEN
    valueFrom:
      secretKeyRef:
        name: app-secret
        key: API_TOKEN
```

En una app real, usa el mismo criterio: `DB_HOST` y `PAYMENTS_URL` son configuración; una contraseña o una API key vienen de un Secret. La app no necesita permisos para leer el Secret por la API de Kubernetes: Kubernetes lo inyecta al arrancar el contenedor. El Secret debe existir en el mismo namespace.

El equipo que opera el entorno aprovisiona y rota los valores reales. No los pongas en el Dockerfile, los manifiestos ni los logs. Base64 no es cifrado; cambiar un Secret tampoco actualiza las env de un contenedor que ya corre. Para que la app lea el nuevo valor, reemplaza sus Pods.

## 3. Cómo llamar a otros backends

```text
orders → http://payments:80 → Service ClusterIP → Pods de payments
```

Usa el nombre DNS del Service, no la IP de un Pod ni la URL pública. En el mismo namespace basta `http://payments`; desde otro, usa `http://payments.<namespace>`. Si el Service no escucha en el puerto 80, inclúyelo. Pasa esa dirección en `PAYMENTS_URL` para no fijarla en el código.

Un Service no hace que la dependencia sea infalible. Pon timeouts y acota los reintentos. Si un cobro vence por timeout, no sabes si pagos llegó a procesarlo: no reintentes sin una clave de idempotencia. ClusterIP tampoco es autenticación ni cifrado; acuerda esos controles con plataforma.

## 4. No diseñes para SSH

No metas un servidor SSH ni claves en la imagen. Diagnostica con `kubectl logs` y `kubectl describe`; si hace falta y tienes permiso, usa `kubectl exec`. Si la imagen no tiene shell, plataforma puede habilitar `kubectl debug`. Ninguno de estos pasos es el flujo habitual de despliegue.

Para corregir, cambia el código o la configuración y vuelve a desplegar. Un archivo editado dentro de un Pod no cambia las demás réplicas y desaparece al reemplazarlo.

## 5. Logs a stdout y stderr

Escribe a `stdout` o `stderr`, no a un archivo dentro del contenedor. El runtime captura esas salidas y `kubectl logs` las muestra. La API del curso ya arranca con `python -u`: sus mensajes no esperan a que termine el proceso para salir.

En un backend real, prefiere un evento estructurado por línea:

```json
{"level":"info","service":"orders","event":"payment_completed","request_id":"req-123","duration_ms":42}
```

Después de una petición al demo, `kubectl logs -l app=demo --prefix --tail=10` te deja ver qué Pod escribió cada línea. La API del curso no genera el JSON del ejemplo. Evita tokens, headers de autorización y cuerpos sin filtrar. Búsqueda, retención y alertas más allá del Pod requieren un sistema de logging de la plataforma.

## 6. OpenTelemetry: seguir una petición entre servicios

Si `POST /orders` tarda dos segundos, el log de pedidos dice cuánto tardó. Una traza puede mostrar que casi todo el tiempo se fue esperando a pagos:

```text
POST /orders            2.0 s
└─ POST payments/charge 1.8 s
   └─ consulta a DB     1.6 s
```

**OpenTelemetry (OTel)** permite generar y exportar trazas, métricas y logs. Empieza instrumentando HTTP entrante, clientes HTTP y acceso a la base de datos. Propaga el contexto de traza cuando pedidos llama a pagos y agrega el `trace_id` activo a tus logs para saltar del evento a la traza. Las métricas te dicen si esa latencia fue un caso aislado o está subiendo para todos.

Usa un nombre de servicio estable y exporta al destino acordado con plataforma, normalmente un OTel Collector que reenvía a un backend de observabilidad. OTel no es el dashboard. No pongas secretos en atributos ni IDs de petición en labels de métricas. En esta parte leemos la traza de ejemplo; no instalamos un pipeline.

## 7. Demo: de un cambio a un despliegue

### En kind: desplegar una imagen nueva desde el manifiesto

Cierra los port-forwards anteriores. Usamos un namespace nuevo para no pisar el ejercicio de la 08. Seguimos en el cluster `backend` de la parte 02, con `demo-api:1.0` ya cargada. Ejecuta los bloques desde la raíz del repo, en Bash:

```bash
kubectl --context kind-backend create namespace backend-capstone
kubectl --context kind-backend -n backend-capstone apply \
  -f manifests/secret.yaml -f manifests/service.yaml -f manifests/deployment-03.yaml
kubectl --context kind-backend -n backend-capstone rollout status deploy/demo --timeout=2m
kubectl --context kind-backend -n backend-capstone port-forward svc/demo 18080:80
```

En otra terminal, `curl -fsS http://127.0.0.1:18080/` muestra `"version": "1.0"` y `"token_set": true`. Cierra el túnel. Ahora construye una versión nueva con el mismo Dockerfile; `APP_VERSION` es el cambio visible de este demo:

```bash
docker build -t demo-api:1.2 --build-arg APP_VERSION=1.2 app
kind load docker-image demo-api:1.2 --name backend

set -o pipefail
kubectl set image --local -f manifests/deployment-03.yaml app=demo-api:1.2 -o yaml |
  kubectl --context kind-backend -n backend-capstone apply -f -
kubectl --context kind-backend -n backend-capstone rollout status deploy/demo --timeout=2m
kubectl --context kind-backend -n backend-capstone port-forward svc/demo 18080:80
```

Repite el curl: ahora debe devolver `"version": "1.2"` y `"token_set": true`. El túnel nuevo evita quedarte conectado al Pod anterior. Después del curl, `kubectl --context kind-backend -n backend-capstone logs -l app=demo --prefix --tail=10` muestra el arranque de los Pods y la petición sin revelar el token.

`set image --local` no toca el cluster: toma el YAML guardado y escribe una copia con la imagen de este release. `apply` despliega esa copia. No apliques el archivo base sin renderizar si quieres conservar la `1.2`: el archivo sigue apuntando a `1.0`. CI hará lo mismo, pero la imagen vendrá de un registry.

### Opcional: GitHub Actions → ECR → EKS

Sigue [Desplegar en EKS](../README.md#desplegar-en-eks-opcional) para crear el cluster de prueba con OpenTofu, configurar el workflow y probar la API con `kubectl port-forward` y un `Service` de tipo `ClusterIP`, sin balanceador público.

Después del primer deploy, haz un cambio visible en `app/server.py` y súbelo a la rama por defecto. **Actions obtiene credenciales temporales, publica la imagen en ECR y le dice a EKS qué desplegar; los nodos la descargan.** El digest `@sha256:…` fija la imagen y la respuesta de `/` indica el SHA del commit que está en ejecución. Prueba la reversión y borra los recursos de AWS como indica el README: dejar de usar el workflow no detiene los costos.

### Cerrar el laboratorio local

Cierra los túneles. Si ya terminaste el curso, borra el cluster local y vuelve al contexto que anotaste en la parte 02 (si tenías uno):

```bash
kind delete cluster --name backend
# kubectl config use-context CONTEXTO_ANTERIOR
```
