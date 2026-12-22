# 10 — Diseñar y desplegar un backend en Kubernetes

[Índice del curso](../README.md). Sigue a [09 — Operaciones](09-operaciones.md), con `demo` todavía en `default`. Al final desplegarás una versión nueva de la misma API: en kind. La lección siguiente lo automatiza con GitHub Actions, ECR y EKS.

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

La [lección 11](11-ci-cd.md) sigue esta forma: [`app/`](../app/) tiene `server.py`, el `Dockerfile` y [`k8s/`](../app/k8s/) con el Deployment, el Service y el ServiceAccount de la API. Lo que es de plataforma (la infraestructura, el namespace y los permisos de CI) vive aparte, en [`infra/`](../infra/).

Sube a Git los manifiestos y las referencias a Secrets, no los valores sensibles. Empieza con YAML plano. No necesitas un chart propio para desplegar dos archivos. Para el laboratorio usaremos [`deployment-05.yaml`](../manifests/deployment-05.yaml), su [`configmap-app.yaml`](../manifests/configmap-app.yaml) y [`service.yaml`](../manifests/service.yaml).

## 2. Variables de entorno y Secrets

En nuestra API, `MESSAGE` es configuración normal; `API_TOKEN` es sensible. Para Python ambos son variables de entorno, pero Kubernetes obtiene sus valores de sitios distintos: `MESSAGE` vive en un ConfigMap ([lección 07](07-configmap.md)) y `API_TOKEN` en un Secret ([lección 04](04-deployment.md)). El repo guarda estas referencias, no los valores reales.

```yaml
env:
  - name: MESSAGE
    valueFrom:
      configMapKeyRef:
        name: app-config
        key: MESSAGE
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

Usa un nombre de servicio estable y exporta al destino acordado con plataforma, normalmente un OTel Collector que reenvía a un backend de observabilidad. OTel no es el dashboard. No pongas secretos en atributos ni IDs de petición en labels de métricas. En esta parte leemos la traza de ejemplo; no instalamos un pipeline de trazas. Las métricas sí las instalamos y medimos en la [lección 12](12-monitoreo.md).

Para ver cómo se ve en código, [`app/examples/otel_tracing.py`](../app/examples/otel_tracing.py) monta `orders` y `payments` en un solo proceso, sin cluster: configura el SDK, abre un span por petición, propaga el contexto en la cabecera `traceparent` y escribe el `trace_id` en cada log. No es parte de la API ni se despliega:

```bash
python -m venv .venv && . .venv/bin/activate
pip install opentelemetry-sdk opentelemetry-exporter-otlp-proto-http
python app/examples/otel_tracing.py
```

Los spans salen por la terminal: los cuatro comparten `trace_id`, y el `POST /charge` de `payments` tiene como padre (`parent_id`) la llamada que hizo `orders`. Las dos líneas de log llevan ese mismo `trace_id`. En un servicio real, las bibliotecas de instrumentación crean esos spans por ti; el ejemplo los escribe a mano para que se vea qué hacen.

## 7. En EKS: permisos de AWS con Pod Identity

Tu backend `orders` guarda facturas en S3. En la laptop, el SDK de AWS usa tus credenciales. En EKS, ¿con qué credenciales llama a S3?

No con una access key en un Secret. Esa clave no caduca, hay que rotarla a mano y la tiene cualquiera que lea el Secret o haga `exec` en el Pod. Tampoco con el rol del nodo: lo comparten todos los Pods de esa máquina, así que cualquiera de ellos podría leer tu bucket.

**EKS Pod Identity** asocia un **ServiceAccount** de Kubernetes a un **rol de IAM**. Los Pods que corren con ese ServiceAccount reciben credenciales temporales de ese rol, y solo de ese.

### Las piezas

| Pieza | Dónde vive | Quién la mantiene, normalmente |
| --- | --- | --- |
| Rol de IAM con la política de S3 | AWS | Plataforma, en OpenTofu |
| Asociación: cluster + namespace + ServiceAccount → rol | EKS | Plataforma, en OpenTofu |
| Agente de Pod Identity (add-on `eks-pod-identity-agent`) | Un Pod por nodo | Plataforma, una vez por cluster |
| ServiceAccount y `serviceAccountName` en el Deployment | Kubernetes, en el repo de la app | Equipo del backend |
| SDK de AWS con la cadena de credenciales por defecto | Tu código | Equipo del backend |

El laboratorio de EKS de este curso lo usa de verdad. [`infra/pod-identity.tf`](../infra/pod-identity.tf) crea un bucket de prueba, el rol `backend-dev-curso-demo-api` y su asociación con el ServiceAccount `backend/demo`, definido en [`app/k8s/serviceaccount.yaml`](../app/k8s/serviceaccount.yaml) y usado por [`app/k8s/deployment.yaml`](../app/k8s/deployment.yaml). Lo compruebas en el paso [Comprobar Pod Identity](../README.md#4-comprobar-pod-identity) del README, después de montar el laboratorio de la [lección 11](11-ci-cd.md). El plugin de red usa el mismo mecanismo: en [`infra/iam.tf`](../infra/iam.tf), el rol `vpc_cni` se asocia al ServiceAccount `aws-node`. Detalles en [Cómo funciona EKS Pod Identity](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-how-it-works.html).

### El rol y la asociación, en OpenTofu

```hcl
resource "aws_iam_role" "orders" {
  name = "orders-s3"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
      Condition = {
        StringEquals = {
          "aws:RequestTag/kubernetes-namespace"       = "orders"
          "aws:RequestTag/kubernetes-service-account" = "orders"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "orders_invoices" {
  name = "invoices-bucket"
  role = aws_iam_role.orders.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject"]
      Resource = "arn:aws:s3:::orders-invoices/*"
    }]
  })
}

resource "aws_eks_pod_identity_association" "orders" {
  cluster_name    = module.eks.cluster_name
  namespace       = "orders"
  service_account = "orders"
  role_arn        = aws_iam_role.orders.arn
}
```

- **La política de confianza** no nombra tu cluster: confía en el servicio `pods.eks.amazonaws.com`. `sts:TagSession` es obligatorio, porque EKS etiqueta cada sesión con el cluster, el namespace, el ServiceAccount y el Pod. La condición usa esas etiquetas para que el rol solo sirva a `orders/orders`, aunque alguien lo asocie por error a otro ServiceAccount.
- **La política de permisos** es mínima: un bucket, dos acciones. Un rol por servicio, no un rol genérico que compartan todos.
- **La asociación** es la pieza que conecta los dos mundos. Sin ella, el rol existe pero ningún Pod lo recibe.

### En Kubernetes: un ServiceAccount

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: orders
  namespace: orders
```

En el Deployment:

```yaml
spec:
  template:
    spec:
      serviceAccountName: orders
      containers:
        - name: app
          env:
            - name: INVOICES_BUCKET
              value: orders-invoices
```

No hay ARN, anotación ni clave en el YAML. El nombre del bucket es configuración; las credenciales no aparecen en ningún sitio.

### En el código

```python
import os
import boto3

s3 = boto3.client("s3")
s3.put_object(Bucket=os.environ["INVOICES_BUCKET"], Key=f"{order_id}.pdf", Body=pdf)
```

El cliente no recibe claves. El SDK recorre su cadena de credenciales por defecto y, en EKS, encuentra las de Pod Identity. Necesitas una [versión del SDK que la soporte](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-minimum-sdk.html); con una antigua, la llamada falla por falta de credenciales.

### Qué pasa cuando arranca el Pod

```text
1. kubectl apply ──▶ API server ──▶ webhook de EKS: inyecta env + token
2. SDK en el Pod ──token──▶ agente en el nodo (169.254.170.23)
3. agente ──▶ EKS Auth: AssumeRoleForPodIdentity ──▶ rol orders-s3
4. SDK ◀── credenciales temporales ── agente
5. SDK ──petición firmada──▶ S3
```

1. **Al crear el Pod**, un webhook de EKS ve que existe una asociación para `orders/orders` y modifica el Pod antes de guardarlo. Añade dos variables, `AWS_CONTAINER_CREDENTIALS_FULL_URI` y `AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE`, y monta un token del ServiceAccount con audiencia `pods.eks.amazonaws.com`.
2. **En la primera llamada a S3**, el SDK lee esas variables y pide credenciales a la URL que indican: el agente de Pod Identity de su mismo nodo. Le envía el token.
3. **El agente** llama a la API de EKS (`AssumeRoleForPodIdentity`) con ese token. EKS comprueba que el token pertenece a ese ServiceAccount, busca la asociación y asume el rol, con las etiquetas de sesión.
4. **El SDK** recibe credenciales temporales y las renueva antes de que caduquen. Tu código no se entera.
5. **S3** recibe una petición firmada por el rol `orders-s3`. Si la política no lo permite, responde `AccessDenied`.

### Comprobarlo

```bash
kubectl -n orders get pod -l app=orders -o yaml | grep -A1 AWS_CONTAINER
aws eks list-pod-identity-associations --cluster-name <cluster> --namespace orders
```

Si el Pod no tiene esas variables, el webhook no encontró una asociación al crearlo. Si la imagen trae AWS CLI, `kubectl exec deploy/orders -- aws sts get-caller-identity` muestra `assumed-role/orders-s3/...`.

### Errores típicos

- **El Pod es anterior a la asociación.** El webhook solo actúa al crear el Pod. Si creas la asociación después del Deployment, haz `kubectl rollout restart`.
- **`AccessDenied`** viene de IAM, no de Kubernetes. El Pod sí tiene credenciales: revisa la política del rol (bucket, prefijo, acción), no el YAML.
- **`Unable to locate credentials`** o similar: falta la asociación, el `serviceAccountName` no coincide o el SDK es antiguo.
- **El rol del nodo con permisos de datos.** Si un Pod sin asociación llega a los metadatos de la instancia, el SDK usaría el rol del nodo. Ese rol solo debe tener lo que necesita el nodo (ECR, red), nunca tu bucket.

### IRSA y kind

Puede que encuentres **IRSA** (IAM Roles for Service Accounts) en clusters existentes: es el mecanismo anterior. Usa un proveedor OIDC por cluster y una anotación `eks.amazonaws.com/role-arn` en el ServiceAccount. Para un cluster nuevo, Pod Identity es más simple: no hay OIDC por cluster ni ARN en el YAML.

En kind no existe nada de esto. En local, el SDK usa tu perfil de AWS o un S3 compatible como MinIO. El código es el mismo: el SDK decide de dónde salen las credenciales, y tu app no.

## 8. Demo: de un cambio a un despliegue

### En kind: desplegar una imagen nueva desde el manifiesto

Cierra los port-forwards anteriores. Usamos un namespace nuevo para no pisar el ejercicio de la 09. Seguimos en el cluster `backend` de la parte 02, con `demo-api:1.0` ya cargada. Ejecuta los bloques desde la raíz del repo, en Bash:

```bash
kubectl --context kind-backend create namespace backend
kubectl --context kind-backend -n backend apply \
  -f manifests/configmap-app.yaml -f manifests/secret.yaml -f manifests/service.yaml \
  -f manifests/deployment-05.yaml
kubectl --context kind-backend -n backend rollout status deploy/demo --timeout=2m
kubectl --context kind-backend -n backend port-forward svc/demo 8080:80
```

En otra terminal, `curl -fsS http://127.0.0.1:8080/` muestra `"version": "1.0"`, `"message": "hola desde un ConfigMap"` y `"token_set": true`. Cierra el túnel. Ahora construye una versión nueva con el mismo Dockerfile; `APP_VERSION` es el cambio visible de este demo:

```bash
docker build -t demo-api:1.2 --build-arg APP_VERSION=1.2 app
kind load docker-image demo-api:1.2 --name backend

set -o pipefail
kubectl set image --local -f manifests/deployment-05.yaml app=demo-api:1.2 -o yaml |
  kubectl --context kind-backend -n backend apply -f -
kubectl --context kind-backend -n backend rollout status deploy/demo --timeout=2m
kubectl --context kind-backend -n backend port-forward svc/demo 8080:80
```

Repite el curl: ahora debe devolver `"version": "1.2"`, `"message": "hola desde un ConfigMap"` y `"token_set": true`. El túnel nuevo evita quedarte conectado al Pod anterior. Después del curl, `kubectl --context kind-backend -n backend logs -l app=demo --prefix --tail=10` muestra el arranque de los Pods y la petición sin revelar el token.

`set image --local` no toca el cluster: toma el YAML guardado y escribe una copia con la imagen de este release. `apply` despliega esa copia. No apliques el archivo base sin renderizar si quieres conservar la `1.2`: el archivo sigue apuntando a `1.0`. CI hará lo mismo, pero la imagen vendrá de un registry.

### Siguiente: que lo haga un pipeline

Lo que hiciste a mano (probar, construir, publicar la imagen y aplicarla desde el YAML guardado) es lo que automatiza la [lección 11](11-ci-cd.md) con GitHub Actions, ECR y EKS. Es opcional: necesita una cuenta de AWS y genera costos.

### Cerrar el laboratorio local

Cierra los túneles. Si ya terminaste el curso, borra el cluster local y vuelve al contexto que anotaste en la parte 02 (si tenías uno):

```bash
kind delete cluster --name backend
# kubectl config use-context CONTEXTO_ANTERIOR
```
