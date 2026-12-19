# Kubernetes para backend devs

Si ya empaquetas tu backend con Docker, este curso te enseña a leer sus manifiestos de Kubernetes, desplegarlo y diagnosticar qué pasa cuando no arranca. Trabajarás con una API pequeña en Python y un cluster local. No necesitas administrar un cluster de producción.

## Antes de empezar

- Ten [Docker](https://docs.docker.com/get-docker/) en ejecución e instala [kind](https://kind.sigs.k8s.io/docs/user/quick-start/) y [kubectl](https://kubernetes.io/docs/tasks/tools/). Para la lección 06 también necesitas [Helm](https://helm.sh/docs/intro/install/). Las lecciones 05b y 08b usan las imágenes públicas `nginx:1.30-alpine` y `busybox:1.37`: el nodo las descarga la primera vez, así que necesitas conexión a internet.
- Ejecuta los comandos desde la raíz de este repositorio, no desde `lessons/`. Usa dos terminales cuando un ejercicio combine `kubectl port-forward` y `curl`.
- Anota tu contexto actual antes de crear el cluster. En los ejercicios locales, comprueba que estás en `kind-backend` y en el namespace `default`, salvo cuando la lección indique otro namespace.
- Sigue las lecciones en orden: varios ejercicios reutilizan lo que desplegaste en la lección anterior. La limpieza final está en la lección 09.

## Lecciones

| Lección | Qué vas a aprender o practicar |
| --- | --- |
| [01 · Qué es Kubernetes](lessons/01-que-es-kubernetes.md) | Entender el estado deseado, el control plane y los nodos. |
| [02 · Cluster local con kind](lessons/02-cluster-local-kind.md) | Crear el cluster, construir la API y cargar sus imágenes. |
| [03 · Pods](lessons/03-pod.md) | Crear un Pod, leer su YAML y probar la API con `port-forward`. |
| [04 · Deployments](lessons/04-deployment.md) | Mantener réplicas, actualizar una imagen y pasar configuración y Secrets. |
| [04b · Requests y limits](lessons/04b-recursos.md) | Reservar CPU y memoria, leer las clases de QoS y ver el throttling. Opcional: `kubectl top` con metrics-server. |
| [05 · Services](lessons/05-service.md) | Darle a la API un nombre estable y comprobar qué Pods reciben tráfico. |
| [05b · ConfigMaps](lessons/05b-configmap.md) | Sacar la configuración de la imagen, con env y con un `nginx.conf` montado como archivo. |
| [06 · De Ingress a Gateway API](lessons/06-ingress-gateway.md) | Enrutar por host con NGINX Gateway Fabric. Extra: probar y revertir un cambio blue/green. |
| [07 · Workers, Jobs y CronJobs](lessons/07-cronjobs.md) | Ejecutar una tarea manual y otra programada que llama a la API dentro del cluster. |
| [08 · Operaciones](lessons/08-operaciones.md) | Revisar logs, abrir una shell, copiar archivos y resolver un ejercicio de configuración. |
| [08b · Diagnosticar una app rota](lessons/08b-troubleshooting.md) | Romper siete cosas a propósito en un namespace aparte y leer cada síntoma: imagen, crash, readiness, OOM, Pending, Service y ConfigMap. |
| [09 · Diseñar y desplegar un backend](lessons/09-diseno-backend.md) | Diseñar para Kubernetes y desplegar una versión nueva en kind. |
| [10 · CI/CD: de un commit a EKS](lessons/10-ci-cd.md) | Opcional. Probar cada PR, publicar la imagen en ECR y desplegarla en EKS con GitHub Actions, con dos roles y vuelta atrás automática. |
| [11 · Monitorear un backend](lessons/11-monitoreo.md) | Opcional, sobre el mismo EKS. Exponer `/metrics`, instalar Prometheus, Alertmanager y Grafana, leer RED y hacer saltar una alerta. |

## Archivos del laboratorio

- [`app/`](app/): la API, sus pruebas, su Dockerfile y, en [`app/k8s/`](app/k8s/), los manifiestos con los que corre en EKS (incluido el monitoreo en `monitoring/`). Es la forma que recomienda la lección 09: el código y sus manifiestos, juntos.
- [`kind.yaml`](kind.yaml): configuración del cluster local de un nodo.
- [`manifests/`](manifests/): empieza con `pod.yaml`; usa `deployment-01.yaml`, `deployment-02.yaml` y `deployment-03.yaml` en el orden de la lección 04, `deployment-04.yaml` (requests y limits) en la 04b y `deployment-05.yaml` con `configmap-app.yaml` en la 05b. Incluye también el Service, el Gateway y las rutas, el CronJob, el proxy nginx con su [`nginx/nginx.conf`](manifests/nginx/nginx.conf) y los siete escenarios rotos de [`troubleshooting/`](manifests/troubleshooting/). Aplica solo los archivos que indica cada lección, no todo el directorio de una vez: los de `troubleshooting/` están rotos a propósito y van solo al namespace `diagnostico`.
- [`infra/`](infra/): la parte de plataforma de las lecciones 10 y 11 (EKS): OpenTofu, [`k8s/bootstrap.yaml`](infra/k8s/bootstrap.yaml) (namespace y permisos de CI) y los valores de Helm del monitoreo en [`monitoring/`](infra/monitoring/). El laboratorio local no requiere una cuenta de AWS.

## Desplegar en EKS (opcional)

Publica esta carpeta como raíz de tu propio repositorio de GitHub para que Actions encuentre [`ci.yml`](.github/workflows/ci.yml) (pruebas en cada PR) y [`deploy-eks.yml`](.github/workflows/deploy-eks.yml) (publica y despliega al hacer merge). Los workflows corren en los runners que da GitHub (`ubuntu-latest`); el de despliegue no hace nada hasta que configures las variables `AWS_PUSH_ROLE_ARN` y `AWS_DEPLOY_ROLE_ARN`. La [lección 10](lessons/10-ci-cd.md) explica el pipeline. Usa una cuenta AWS de pruebas, OpenTofu 1.11.x, AWS CLI v2, `kubectl` 1.37 y `jq`. Ejecuta los comandos desde la raíz del curso, en Bash. EKS, el nodo y la NAT generan costos incluso sin tráfico: borra el laboratorio al terminar.

### 1. Crear la infraestructura

Autentícate en AWS con el rol de administración del laboratorio y verifica la cuenta con `aws sts get-caller-identity`. Tu máquina y el runner de GitHub se conectan al endpoint público de EKS, que el laboratorio deja accesible desde Internet y protegido por autenticación de IAM y RBAC. Los runners de GitHub no tienen IP fijas, así que el laboratorio no restringe `endpoint_public_access_cidrs`. El nodo usa el endpoint privado y una sola NAT para salir.

El laboratorio usa los módulos `terraform-aws-modules/vpc/aws` y `terraform-aws-modules/eks/aws` con OpenTofu. Usa EKS estándar con un único `t3.medium` On-Demand y cuatro add-ons gestionados: VPC CNI, CoreDNS, `kube-proxy` y EKS Pod Identity Agent. Solo `aws-node` recibe el rol IAM del CNI mediante Pod Identity; la API del demo no recibe permisos de AWS. La región por defecto es `eu-west-1` (Irlanda). Crea `infra/terraform.tfvars` (está ignorado por Git), sustituyendo los valores de ejemplo:

```hcl
aws_region        = "eu-west-1"
github_repository = "OWNER@123456/REPO@456789"
github_branch     = "main"
# github_oidc_provider_exists = true # si la cuenta ya tiene el proveedor OIDC de GitHub
```

Usa la rama por defecto del repo, sea `main` o `master`. En los repos nuevos, GitHub incluye los IDs en el sujeto OIDC. Con `gh` autenticado puedes obtener ese valor con `gh api repos/OWNER/REPO --jq '"\(.owner.login)@\(.owner.id)/\(.name)@\(.id)"'`. Si tu repo todavía usa el [formato anterior](https://docs.github.com/en/actions/reference/security/oidc#immutable-subject-claims), usa `OWNER/REPO` sin IDs. Si ya existe un proveedor OIDC de GitHub en la cuenta, configúralo como reutilizado antes del primer `apply` y comprueba que admite la audiencia `sts.amazonaws.com`.

> **Si ya tienes un cluster con Auto Mode:** guarda una copia del estado local y del Service anterior. Primero, conserva el `compute_config` y los ajustes IAM de Auto Mode tal como están desplegados y añade el grupo gestionado y los add-ons. Confirma que el nuevo nodo esté `Ready` y que sus add-ons estén sanos. Si existe el Service `LoadBalancer` anterior, retíralo con Auto Mode aún activo y espera a que desaparezca el balanceador. Después deshabilita Auto Mode con `compute_config.enabled = false`, manteniendo sus roles y políticas con `create_auto_mode_iam_resources = true` y los mismos ajustes IAM. Por último, vuelve a la configuración final para retirar el IAM de Auto Mode. Revisa un plan por etapa y no aceptes un reemplazo del cluster. Deshabilitar Auto Mode termina sus nodos y borra sus balanceadores; volver a habilitarlo no recupera el hostname anterior.

```bash
tofu -chdir=infra init
tofu -chdir=infra fmt -check -recursive
tofu -chdir=infra validate
tofu -chdir=infra test
tofu -chdir=infra plan -out=demo.tfplan
tofu -chdir=infra show demo.tfplan
# Solo después de revisar el plan:
tofu -chdir=infra apply demo.tfplan
```

Conserva el estado local de OpenTofu para poder desmontar el laboratorio. No lo subas al repo; sí conserva `infra/.terraform.lock.hcl` en Git para fijar la versión de los proveedores. Si ya creaste el laboratorio en otra región, no reutilices su estado con esta configuración: desmonta primero el despliegue anterior con sus archivos y estado originales, o usa otra cuenta y un estado separado.

### 2. Preparar el namespace y el Service

Usa el mismo rol de AWS que creó el cluster. [`infra/k8s/bootstrap.yaml`](infra/k8s/bootstrap.yaml) es la parte de plataforma: crea el namespace y da al rol de despliegue de Actions acceso solo a los Deployments de ese namespace (y lectura de sus ReplicaSets, para poder volver atrás). Los manifiestos de la API viven con su código, en [`app/k8s/`](app/k8s/): el ServiceAccount `demo` con el que corre y su `Service`, que es `ClusterIP` y no crea un balanceador ni expone la API a Internet. El Deployment lo aplica el workflow.

```bash
SETTINGS=$(tofu -chdir=infra output -json github_actions)
REGION=$(jq -er '.AWS_REGION' <<<"$SETTINGS")
CLUSTER=$(jq -er '.EKS_CLUSTER' <<<"$SETTINGS")
aws eks update-kubeconfig --region "$REGION" --name "$CLUSTER" --alias eks-backend-demo
kubectl --context eks-backend-demo get nodes -L node.kubernetes.io/instance-type
kubectl --context eks-backend-demo -n kube-system get pods -o wide
kubectl --context eks-backend-demo apply -f infra/k8s/bootstrap.yaml
kubectl --context eks-backend-demo apply -f app/k8s/serviceaccount.yaml -f app/k8s/service.yaml
```

### 3. Desplegar y comprobar la versión

El workflow usa `ubuntu-latest`, que ya trae AWS CLI, Docker con Buildx y `jq`; instala `kubectl` 1.37 en cada ejecución para que coincida con el cluster.

En **Settings → Secrets and variables → Actions → Variables**, copia `AWS_REGION`, `EKS_CLUSTER`, `ECR_IMAGE` y, al final, `AWS_PUSH_ROLE_ARN` y `AWS_DEPLOY_ROLE_ARN` de `tofu -chdir=infra output -json github_actions`. Son dos roles: el primero solo publica en ECR y el segundo solo despliega en el cluster. No necesitas access keys. En **Actions → Deploy demo to EKS**, pulsa **Run workflow** en la rama por defecto. Los siguientes cambios de la app o de su Deployment en esa rama se despliegan automáticamente.

Actions prueba el cambio, publica la imagen en ECR, aplica el Deployment por digest, espera a que la réplica esté lista y comprueba que la API responde con el SHA del commit. Si algo falla, vuelve a la revisión anterior. El nodo descarga la imagen con su propio rol. Cuando termine el workflow, abre el túnel en una terminal:

```bash
kubectl --context eks-backend-demo -n backend port-forward svc/demo 18080:80
```

Desde otra terminal:

```bash
curl -fsS http://127.0.0.1:18080/health
curl -fsS http://127.0.0.1:18080/ | jq -er '.version'
```

La versión debe coincidir con el SHA del commit de la ejecución.

### 4. Comprobar Pod Identity

[`infra/pod-identity.tf`](infra/pod-identity.tf) crea un bucket S3 de prueba, un rol de IAM que solo puede leer y escribir en él, y una asociación de EKS Pod Identity entre ese rol y el ServiceAccount `backend/demo`. La lección 09 explica cómo funciona. Los Pods con ese ServiceAccount reciben credenciales temporales del rol sin ninguna clave en el YAML ni en un Secret.

La API del curso no usa S3, pero sus Pods ya reciben las variables que EKS inyecta:

```bash
kubectl --context eks-backend-demo -n backend get pod -l app=demo -o yaml | grep -A1 AWS_CONTAINER
aws eks list-pod-identity-associations --cluster-name "$CLUSTER" --namespace backend
```

Para usar las credenciales, lanza un Pod temporal con AWS CLI y el mismo ServiceAccount:

```bash
BUCKET=$(tofu -chdir=infra output -json demo_pod_identity | jq -er '.BUCKET')
kubectl --context eks-backend-demo -n backend run s3-check --rm -i --restart=Never \
  --image=public.ecr.aws/aws-cli/aws-cli:2.43.2 \
  --overrides='{"apiVersion":"v1","spec":{"serviceAccountName":"demo"}}' \
  --command -- sh -c "aws sts get-caller-identity --query Arn --output text &&
    echo hola | aws s3 cp - s3://$BUCKET/hola.txt &&
    aws s3 ls s3://$BUCKET/"
```

El ARN es `assumed-role/backend-dev-curso-demo-api/...`, y el Pod escribe y lista `hola.txt`. Con cualquier otro bucket, S3 responde `AccessDenied`: el rol solo tiene permisos sobre el suyo. Si el Pod no recibe credenciales, revisa que el ServiceAccount sea `demo` y que el Pod se haya creado después de la asociación.

### 5. Volver a la versión anterior

Si un despliegue no llega a Ready o la API no responde con el SHA esperado, el workflow ya ejecuta `rollout undo` por ti (lección 10). Estas son las dos formas de hacerlo a mano. Cierra el túnel antes de cualquiera de las dos.

**Con `rollout undo`.** El Deployment guarda sus revisiones anteriores. `undo` vuelve a la anterior sin que tengas que saber qué imagen era:

```bash
kubectl --context eks-backend-demo -n backend rollout history deploy/demo
kubectl --context eks-backend-demo -n backend rollout undo deploy/demo
kubectl --context eks-backend-demo -n backend rollout status deploy/demo --timeout=5m
```

**Con la imagen exacta.** Cada ejecución del workflow termina con `Deployed <ECR_IMAGE>@sha256:…`. Copia esa línea de la ejecución anterior y asigna la referencia completa a `PREVIOUS_IMAGE`:

```bash
PREVIOUS_IMAGE='<referencia completa con @sha256:...>'
kubectl --context eks-backend-demo -n backend set image \
  deploy/demo "app=${PREVIOUS_IMAGE:?falta la imagen anterior}"
kubectl --context eks-backend-demo -n backend rollout status deploy/demo --timeout=5m
```

`undo` es más rápido cuando el problema es el último despliegue. La imagen exacta sirve para volver a cualquier versión que siga en ECR. En los dos casos, vuelve a abrir el túnel y comprueba que `version` muestra el SHA anterior.

Las dos cambian el cluster, no Git: el siguiente push vuelve a desplegar lo que haya en la rama. Si el cambio no debe volver, revierte también el commit. Revertir la imagen no deshace datos ni migraciones.

### 6. Borrar el laboratorio

Deshabilita el workflow, cancela las ejecuciones pendientes y cierra los túneles. Si hiciste la [lección 11](lessons/11-monitoreo.md), desinstala antes la pila de monitoreo (el final de esa lección tiene los comandos).

```bash
tofu -chdir=infra plan -destroy -out=borrar.tfplan
tofu -chdir=infra show borrar.tfplan
# Solo después de confirmar que son recursos del demo:
tofu -chdir=infra apply borrar.tfplan
```

El plan de borrado incluye EKS, el grupo de nodos, la VPC y su NAT, los roles del demo, la asociación de Pod Identity, el bucket S3 y ECR con **todos sus objetos e imágenes**. No elimina un proveedor OIDC reutilizado. Retira también las variables del repo.

## Referencias

| Tema | Lecturas y herramientas |
| --- | --- |
| Arquitectura | [How Kubernetes works (CNCF)](https://www.cncf.io/blog/2019/08/19/how-kubernetes-works/) · [Diagrama de la CNCF](https://www.cncf.io/wp-content/uploads/2020/09/Kubernetes-architecture-diagram-1-1-1024x698.png) · [Componentes de Kubernetes](https://kubernetes.io/docs/concepts/overview/components/) |
| Cluster local | [Guía de kind](https://kind.sigs.k8s.io/docs/user/quick-start/) · [Instalar kubectl](https://kubernetes.io/docs/tasks/tools/) |
| Pods y Deployments | [Pods](https://kubernetes.io/docs/concepts/workloads/pods/) · [Deployments](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/) · [Probes](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/) · [Secrets](https://kubernetes.io/docs/concepts/configuration/secret/) |
| Recursos y configuración | [Gestión de recursos de contenedores](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/) · [Clases de QoS de un Pod](https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/) · [Limit Ranges](https://kubernetes.io/docs/concepts/policy/limit-range/) · [Resource Quotas](https://kubernetes.io/docs/concepts/policy/resource-quotas/) · [metrics-server](https://github.com/kubernetes-sigs/metrics-server) · [ConfigMaps](https://kubernetes.io/docs/concepts/configuration/configmap/) · [Configurar un Pod con un ConfigMap](https://kubernetes.io/docs/tasks/configure-pod-container/configure-pod-configmap/) |
| Red | [Services](https://kubernetes.io/docs/concepts/services-networking/service/) · [DNS para Services y Pods](https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/) · [Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/) · [Retiro de ingress-nginx](https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/) |
| Gateway API | [Migrar desde Ingress](https://gateway-api.sigs.k8s.io/guides/getting-started/migrating-from-ingress/) · [Repartir tráfico](https://gateway-api.sigs.k8s.io/guides/user-guides/traffic-splitting/) · [CRDs usadas en el laboratorio](https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml) · [Compatibilidad de NGINX Gateway Fabric](https://docs.nginx.com/nginx-gateway-fabric/overview/technical-specifications/) · [Instalar NGINX Gateway Fabric con Helm](https://docs.nginx.com/nginx-gateway-fabric/install/helm/) · [Instalar Helm](https://helm.sh/docs/intro/install/) |
| Diagnóstico | [Depurar Pods](https://kubernetes.io/docs/tasks/debug/debug-application/debug-pods/) · [Depurar Pods en ejecución](https://kubernetes.io/docs/tasks/debug/debug-application/debug-running-pod/) · [Razón de un fallo de Pod](https://kubernetes.io/docs/tasks/debug/debug-application/determine-reason-pod-failure/) · [Depurar Services](https://kubernetes.io/docs/tasks/debug/debug-application/debug-service/) · [Contenedores efímeros](https://kubernetes.io/docs/concepts/workloads/pods/ephemeral-containers/) |
| Tareas y operaciones | [Jobs](https://kubernetes.io/docs/concepts/workloads/controllers/job/) · [Cuándo crea Jobs un CronJob](https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/#job-creation) · [Referencia de kubectl](https://kubernetes.io/docs/reference/kubectl/) · [OpenTelemetry](https://opentelemetry.io/docs/what-is-opentelemetry/) |
| CI/CD opcional en AWS | [Reutilizar workflows](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows) · [kubeconform](https://github.com/yannh/kubeconform) · [Estrategia de rollout y `progressDeadlineSeconds`](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/#progress-deadline-seconds) · [OpenTofu](https://opentofu.org/docs/) · [Módulo EKS](https://registry.terraform.io/modules/terraform-aws-modules/eks/aws/latest) · [EKS Pod Identity](https://docs.aws.amazon.com/eks/latest/userguide/pod-identities.html) · [OIDC de GitHub Actions en AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) · [Permisos de publicación en ECR](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html) · [Descargar imágenes de ECR desde EKS](https://docs.aws.amazon.com/AmazonECR/latest/userguide/ECR_on_EKS.html) · [Entradas de acceso en EKS](https://docs.aws.amazon.com/eks/latest/userguide/creating-access-entries.html) |
