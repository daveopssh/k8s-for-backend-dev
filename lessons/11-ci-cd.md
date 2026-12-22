# 11 — CI/CD: de un commit a EKS

[Índice del curso](../README.md). Sigue a [10 — Diseñar y desplegar un backend](10-diseno-backend.md). En la 10 desplegaste una imagen nueva a mano en kind. Aquí lo hace un pipeline de GitHub Actions: prueba el cambio, publica la imagen en ECR y la despliega en EKS. Esta lección es opcional: necesita una cuenta de AWS y genera costos mientras el cluster exista.

## 1. Dos preguntas distintas

```text
PR ──▶ CI: ¿es seguro mergear esto?
         ├─ tests
         ├─ la imagen se construye
         └─ los manifiestos son válidos
                    │ merge
                    ▼
       CD: ponlo en el cluster
         ├─ build + push a ECR        (rol 1: solo ECR)
         └─ deploy + comprobar        (rol 2: solo el cluster)
              └─ si falla: rollout undo
```

**CI** (integración continua) responde si un cambio es seguro de mergear. No necesita AWS. **CD** (entrega continua) lleva una imagen concreta al cluster. Aquí el pipeline *empuja* el cambio al cluster. Existe también el modelo contrario, donde un agente dentro del cluster (Argo CD, Flux) lee Git y *tira* de él: lo nombramos, no lo usamos.

## 2. Pruebas

[`app/tests/test_server.py`](../app/tests/test_server.py) usa solo la biblioteca estándar, igual que la API. Arranca el servidor real en un puerto libre y le hace peticiones HTTP: `/health`, los campos de `/`, el 404, la validación de `/burn` y que **el token nunca aparece en la respuesta**. Las ejecutas desde `app/`:

```bash
cd app
python -m unittest discover -s tests -v
```

Una prueba que comprueba que un secreto no se filtra es más útil que diez que comprueban que `1 + 1 = 2`: protege justo lo que un cambio descuidado puede romper sin que nadie lo note.

## 3. CI en cada PR

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) corre en `pull_request` con tres jobs en paralelo:

| Job | Qué comprueba |
| --- | --- |
| `test` | Las pruebas, con la misma versión de Python que el Dockerfile. |
| `build` | `docker buildx build` **sin `--push`**: la imagen se construye, pero no se publica. |
| `manifests` | `kubeconform` valida `app/k8s/` e `infra/k8s/` contra el esquema de Kubernetes 1.37. |

Mira lo que **no** tiene: ni `id-token: write` ni un rol de AWS. Un PR, incluso de un fork, no puede tocar tu cuenta. Todo lo que cuesta dinero o cambia algo ocurre después del merge.

## 4. CD al hacer merge

[`.github/workflows/deploy-eks.yml`](../.github/workflows/deploy-eks.yml) corre al hacer push a la rama por defecto y encadena tres jobs con `needs`: `ci → build-push → deploy`. El primero llama al mismo `ci.yml` (`uses: ./.github/workflows/ci.yml`): lo que bloquea un PR también bloquea un deploy, aunque alguien haya hecho push directo.

### Dos roles, dos jobs

| Job | Rol de AWS | Puede | No puede |
| --- | --- | --- | --- |
| `build-push` | `…-github-push` | Publicar en el repositorio ECR del demo | Hablar con EKS |
| `deploy` | `…-github-deploy` | `eks:DescribeCluster` y, dentro del cluster, lo que RBAC permita | Publicar ni borrar imágenes |

Los dos roles están en [`infra/iam.tf`](../infra/iam.tf) y confían en lo mismo: este repositorio y esta rama, por OIDC, sin access keys. Si se compromete el job que construye la imagen, no tiene llave del cluster; si se compromete el que despliega, no puede publicar una imagen distinta. Cada job pide solo los permisos que usa (`permissions:` por job).

Dentro del cluster, el rol de deploy es un usuario más: [`infra/k8s/bootstrap.yaml`](../infra/k8s/bootstrap.yaml) le da, solo en el namespace `backend`, permisos sobre Deployments, lectura de ReplicaSets y `get` sobre el proxy del Service `demo`. No ve Secrets, no ve otros namespaces.

### Una imagen inmutable, por digest

`build-push` etiqueta la imagen con el SHA del commit, el ID de la ejecución y el intento, y el repositorio de ECR tiene las etiquetas inmutables. Pero lo que pasa al siguiente job no es la etiqueta, sino el **digest** (`…@sha256:…`), que identifica el contenido exacto. `deploy` aplica esa referencia con la misma técnica de la 10:

```bash
kubectl set image --local -f app/k8s/deployment.yaml "app=$IMAGE" -o yaml | kubectl apply -f -
```

El YAML en Git no cambia: el pipeline renderiza una copia con la imagen de este release.

### Comprobar, y volver atrás si falla

`kubectl rollout status` dice que los Pods nuevos están Ready, no que el servicio responda bien. Después, `deploy`:

1. Comprueba que el Deployment usa la imagen que se pretendía desplegar.
2. Llama a `/health` y a `/` **a través del API server** (`kubectl get --raw /api/v1/namespaces/backend/services/demo:80/proxy/…`), sin `port-forward` ni acceso a los Pods, y exige que `version` sea el SHA del commit. Prueba que lo que corre es el commit que acabas de mergear.
3. Si algo falla, ejecuta `kubectl rollout undo` y marca el job como fallido.

El Deployment tiene `progressDeadlineSeconds: 120`: una versión que no llega a Ready falla en dos minutos, no en diez. Mientras tanto, los Pods anteriores siguen sirviendo tráfico, porque el rollout no retira un Pod viejo hasta que hay uno nuevo listo.

Los despliegues se encolan (`concurrency` sin `cancel-in-progress`): cancelar un `apply` a medias es peor que esperar.

## 5. Preparar el laboratorio

Sigue [Desplegar en EKS](../README.md#desplegar-en-eks-opcional): `tofu apply` de `infra/`, `bootstrap.yaml` y las variables del repo. Hay dos de rol, `AWS_PUSH_ROLE_ARN` y `AWS_DEPLOY_ROLE_ARN`; sin ellas, el workflow no hace nada.

## 6. Pruébalo

**Un cambio que CI bloquea.** En una rama, rompe `/health` en `app/server.py` (que devuelva 500) y abre un PR. `test` falla y el PR queda bloqueado. Corrígelo y mergea.

**Un cambio que CI deja pasar.** Ahora uno que las pruebas no pueden ver: en `app/k8s/deployment.yaml`, cambia el `path` del `readinessProbe` a `/nope`. Las pruebas pasan, la imagen se construye y el manifiesto es válido. Mergea:

1. `build-push` publica la imagen y `deploy` la aplica.
2. Los Pods nuevos nunca llegan a Ready (`kubectl -n backend get pods` muestra `0/1`) y el Pod anterior sigue sirviendo.
3. A los dos minutos `rollout status` falla, el job ejecuta `rollout undo` y termina en rojo.
4. `kubectl -n backend rollout history deploy/demo` muestra las revisiones. El Deployment vuelve a correr la versión anterior: `curl` a `/` devuelve el SHA anterior.

Git sigue teniendo el cambio malo: **el rollback automático arregla el cluster, no el repo**. Revierte el commit o el siguiente push lo desplegará otra vez.

Los rollbacks manuales (`rollout undo` y `set image` al digest anterior) siguen en el [paso 5 del README](../README.md#5-volver-a-la-versión-anterior).

## 7. Qué dejamos fuera

- **Secrets en el pipeline.** El workflow no crea ni lee Secrets. En producción se sincronizan desde un gestor (AWS Secrets Manager con External Secrets, por ejemplo); aquí `token_set` es `false`.
- **Varios entornos.** Un solo cluster y una sola rama. Con staging y producción, repetirías el job `deploy` por entorno, con su propio rol y, si lo necesitas, una aprobación manual (`environment` de GitHub con revisores).
- **Kustomize o Helm.** `set image --local` basta para dos archivos. Cuando haya valores distintos por entorno, el siguiente paso natural es Kustomize.
- **Escaneo de imágenes y firma.** Existen (ECR puede escanear al subir); no los usamos.

## Siguiente

El pipeline sabe si el servicio *arrancó*, no cómo se comporta con tráfico real. La [lección 12](12-monitoreo.md) añade métricas, un dashboard y alertas sobre el mismo cluster.

## Cierre

Si vas a hacer la lección 12, conserva el cluster y bórralo al terminar. Si paras aquí, sigue el [paso 6 del README](../README.md#6-borrar-el-laboratorio). Dejar de usar el workflow no detiene los costos.
