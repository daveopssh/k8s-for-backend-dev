# 08b — Diagnosticar una app rota

[Índice del curso](../README.md). Sigue a [08 — Operaciones](08-operaciones.md), con Deployment `demo`, Secret, ConfigMap y Service conservados, contexto `kind-backend`. Todo el laboratorio ocurre en el namespace `diagnostico`: `demo` en `default` no se toca.

```bash
kubectl config current-context
kubectl create namespace diagnostico
```

Aquí rompes cosas a propósito. Son siete fallos que verás en el trabajo, cada uno con su manifiesto en [`manifests/troubleshooting/`](../manifests/troubleshooting/). Los manifiestos no llevan namespace: los comandos lo ponen con `-n diagnostico`. En el cluster del trabajo, cambia ese namespace por el tuyo.

## El método

Un Pod que falla casi siempre te dice por qué. El estado de `kubectl get pods` te dice **dónde mirar**:

```mermaid
flowchart TD
    A["get pods"] --> B{"STATUS"}
    B -->|"Pending"| C["describe: FailedScheduling"]
    B -->|"ErrImagePull / ImagePullBackOff"| D["describe: tag, registry, credenciales"]
    B -->|"CreateContainerConfigError"| E["describe: ConfigMap o Secret que falta"]
    B -->|"Error / OOMKilled / CrashLoopBackOff"| F["logs + describe: Exit Code, BackOff"]
    B -->|"Running 0/1"| G["describe: Readiness probe failed"]
    B -->|"Running 1/1, nadie llega"| H["Service: selector, endpoints"]
```

## La caja de herramientas

- **`kubectl get pods -o wide`.** Estado, reinicios, IP y nodo. Sin nodo (`<none>`), nunca se programó.
- **`kubectl describe pod <pod>`.** `State`, `Last State`, `Exit Code`, `Conditions` y, al final, los **Events**. Empieza por abajo.
- **`kubectl get events --sort-by=.lastTimestamp`.** Lo que pasó en el namespace, en orden.
- **`kubectl logs <pod>` y `--previous`.** Lo que escribió la app. Si el contenedor espera su próximo reinicio, `logs` muestra la ejecución que acaba de morir. Cuando ya reinició, `--previous` muestra la anterior. Si `--previous` responde `unable to retrieve container logs`, usa `logs` a secas: el kubelet solo conserva el último contenedor muerto.
- **`kubectl exec`.** Un comando dentro del contenedor, si está corriendo.
- **`kubectl port-forward`.** Un túnel para probar desde tu laptop.
- **`kubectl debug -it <pod> --image=busybox:1.37 --target=app --profile=general -- sh`.** Agrega un **contenedor efímero** a un Pod que ya corre. Comparte la red y, con `--target`, los procesos de `app`. Sirve cuando la imagen no trae `sh` ni `wget`. No se quita hasta que el Pod desaparece.

Un Pod `Pending` o en `ImagePullBackOff` no tiene logs.

## 1. ImagePullBackOff

[`01-imagen.yaml`](../manifests/troubleshooting/01-imagen.yaml) pide `demo-api:9.9`, una imagen que ningún nodo tiene.

```bash
kubectl -n diagnostico apply -f manifests/troubleshooting/01-imagen.yaml
kubectl -n diagnostico get pods -l app=imagen
kubectl -n diagnostico describe pod -l app=imagen
```

Primero sale `ErrImagePull` y después `ImagePullBackOff`: Kubernetes espera cada vez más entre intentos. En **Events**: `Failed to pull image "demo-api:9.9"` con `pull access denied, repository does not exist or may require authorization`. La tag no existe: no la cargaste con `kind load` ni está en Docker Hub. En el trabajo, las causas típicas son un typo en la tag, un CI que no publicó la imagen o un registry privado sin credenciales.

```bash
kubectl -n diagnostico set image deployment/imagen app=demo-api:1.0
kubectl -n diagnostico rollout status deployment/imagen
kubectl -n diagnostico delete -f manifests/troubleshooting/01-imagen.yaml
```

**En tu repo,** corrige la tag en el YAML y haz commit; `set image` fue solo para el laboratorio.

## 2. CrashLoopBackOff

[`02-crash.yaml`](../manifests/troubleshooting/02-crash.yaml) cambia el comando del contenedor a `python -u servidor.py`. El archivo se llama `server.py`.

```bash
kubectl -n diagnostico apply -f manifests/troubleshooting/02-crash.yaml
kubectl -n diagnostico get pods -l app=crash
```

Repite el `get` unos segundos. El `STATUS` puede mostrar `Error` o `CrashLoopBackOff`, según el momento y la versión de Kubernetes: `CrashLoopBackOff` es una razón que muestra `kubectl`, no una fase del Pod. Lo que cuenta es que `RESTARTS` sigue creciendo (`3 (31s ago)`, `4 (68s ago)`...). El kubelet reinicia con esperas cada vez más largas (10 s, 20 s, 40 s... hasta 5 minutos) y en los eventos aparece `Back-off restarting failed container app in pod ...`, razón `BackOff`. El contenedor sí corrió, así que hay logs:

```bash
kubectl -n diagnostico logs deploy/crash
kubectl -n diagnostico describe pod -l app=crash
```

Aplican las reglas de la caja de herramientas (`logs` a secas mientras espera; `--previous` solo si ya reinició). El log dice `python: can't open file '/app/servidor.py': [Errno 2] No such file or directory`. En `describe`, mira `Last State: Terminated` y `Exit Code: 2`. El exit code orienta: `1` o `2`, la app o su comando fallaron; `137`, `SIGKILL`, típicamente falta de memoria (escenario 4); `143`, `SIGTERM`, un apagado normal.

Quita el comando y la imagen usa el suyo, `python -u server.py`:

```bash
kubectl -n diagnostico patch deployment crash --type=json \
  -p '[{"op":"remove","path":"/spec/template/spec/containers/0/command"}]'
kubectl -n diagnostico rollout status deployment/crash
kubectl -n diagnostico logs deploy/crash
kubectl -n diagnostico delete -f manifests/troubleshooting/02-crash.yaml
```

El log ahora dice `listening on 8080 version=1.0 token_set=False`. **En tu repo,** arregla el `command` (o bórralo) en el YAML: un `patch` en vivo se pierde en el siguiente apply.

## 3. Readiness que no pasa

[`03-readiness.yaml`](../manifests/troubleshooting/03-readiness.yaml) tiene un Deployment y un Service `probe`. El `readinessProbe` pregunta por `/healthz`, y la app solo conoce `/health`.

```bash
kubectl -n diagnostico apply -f manifests/troubleshooting/03-readiness.yaml
kubectl -n diagnostico get pods -l app=probe
```

Sale `0/1 Running` y **sin reinicios**: el proceso vive, pero Kubernetes no lo considera listo. Readiness no reinicia nada (lo vimos en la [04](04-deployment.md)). Mira el efecto en el Service y busca la causa:

```bash
kubectl -n diagnostico describe svc probe
kubectl -n diagnostico get endpointslices -l kubernetes.io/service-name=probe -o jsonpath='{.items[*].endpoints[*].conditions.ready}'
kubectl -n diagnostico describe pod -l app=probe
kubectl -n diagnostico logs deploy/probe --tail=5
```

`Endpoints:` sale vacío y el EndpointSlice marca el Pod con `false`: el Service no tiene a quién mandar tráfico. En Events: `Readiness probe failed: HTTP probe failed with statuscode: 404`, y los logs muestran `GET /healthz` con `404`. Pruébalo desde dentro:

```bash
kubectl -n diagnostico exec deploy/probe -- wget -qO- 127.0.0.1:8080/healthz
kubectl -n diagnostico exec deploy/probe -- wget -qO- 127.0.0.1:8080/health
```

Usamos `127.0.0.1` y no `localhost`: busybox resuelve `localhost` a `::1` (IPv6) y la app escucha solo en IPv4, así que daría `Connection refused`. La primera falla con `server returned error: HTTP/1.1 404 Not Found`; la segunda devuelve `{"ok": true}`.

Si la imagen no trajera `wget`, usa un contenedor efímero, que comparte la red del Pod. Abre una shell interactiva (un comando suelto termina antes de que `kubectl` se conecte y pierdes la salida):

```bash
POD=$(kubectl -n diagnostico get pod -l app=probe -o jsonpath='{.items[0].metadata.name}')
kubectl -n diagnostico debug -it "$POD" --image=busybox:1.37 --target=app --profile=general -- sh
```

Dentro, ejecuta `wget -qO- 127.0.0.1:8080/health` y sal con `exit`. El contenedor efímero se queda en el Pod hasta que el Pod se borre. Corrige la ruta del probe:

```bash
kubectl -n diagnostico patch deployment probe --type=json \
  -p '[{"op":"replace","path":"/spec/template/spec/containers/0/readinessProbe/httpGet/path","value":"/health"}]'
kubectl -n diagnostico rollout status deployment/probe
kubectl -n diagnostico describe svc probe | grep Endpoints
kubectl -n diagnostico delete -f manifests/troubleshooting/03-readiness.yaml
```

`Endpoints` ahora lista la IP del Pod con `:8080`. **En tu repo,** el path del probe tiene que coincidir con una ruta real de la app.

## 4. OOMKilled

[`04-oom.yaml`](../manifests/troubleshooting/04-oom.yaml) reemplaza el servidor por un `python -c` que reserva 128 MiB y se queda dormido. El límite de memoria es `32Mi`. La memoria se escribe de verdad: `b"x" * N` no es un bloque perezoso.

```bash
kubectl -n diagnostico apply -f manifests/troubleshooting/04-oom.yaml
kubectl -n diagnostico get pods -l app=oom
```

Repite el `get` unos segundos. El `STATUS` puede mostrar `OOMKilled` o `CrashLoopBackOff`, `RESTARTS` crece y hay un evento `BackOff`, como en el escenario 2. Esto lo anticipaba la [04b](04b-recursos.md). Los logs no muestran ningún error:

```bash
kubectl -n diagnostico logs deploy/oom
kubectl -n diagnostico describe pod -l app=oom
```

Mismas reglas de `--previous` que en el escenario 2. El log solo dice `reservando 128 MiB`: el kernel mató el proceso, y un proceso muerto no escribe nada. La pista está en `describe`: `Last State: Terminated`, `Reason: OOMKilled`, `Exit Code: 137` (128 + 9, `SIGKILL`). Compara con `Limits: memory: 32Mi`. Hay dos arreglos, y elegir bien importa. Si la app **necesita** esa memoria (un caché, un lote grande), sube el límite al uso medido más un margen. Si el uso **crece sin parar** (una fuga, o cargar todo en memoria por petición), subir el límite solo retrasa la muerte: arregla el código. Mira el uso en el tiempo (`kubectl top pod` si instalaste metrics-server en la 04b, o tus métricas): si se estabiliza, es necesidad; si sube sin parar, es una fuga. Aquí la reserva es fija, así que sube el límite:

```bash
kubectl -n diagnostico set resources deployment/oom --limits=memory=256Mi
kubectl -n diagnostico rollout status deployment/oom
kubectl -n diagnostico logs deploy/oom
kubectl -n diagnostico delete -f manifests/troubleshooting/04-oom.yaml
```

El log ahora dice `listo 128 MiB`. **En tu repo,** cambia `limits.memory` en el YAML con el valor que mediste, no uno al azar.

## 5. Pending

[`05-pending.yaml`](../manifests/troubleshooting/05-pending.yaml) pide `cpu: "100"` de request: cien CPU enteras. Ningún nodo de kind las tiene.

```bash
kubectl -n diagnostico apply -f manifests/troubleshooting/05-pending.yaml
kubectl -n diagnostico get pods -l app=pending -o wide
kubectl -n diagnostico get events --sort-by=.lastTimestamp
kubectl get node -o custom-columns=NAME:.metadata.name,CPU:.status.allocatable.cpu,MEMORIA:.status.allocatable.memory
```

El Pod queda en `Pending`, con `NODE` en `<none>`: nunca llegó a un nodo, así que no hay contenedor ni logs. El evento es `FailedScheduling` con `0/1 nodes are available: 1 Insufficient cpu`. Compara lo que pides con lo que el nodo puede asignar. Otras causas de `Pending` tienen otro mensaje: `untolerated taint`, `didn't match Pod's node affinity/selector` o un PVC sin enlazar. Lee el evento, no adivines.

```bash
kubectl -n diagnostico set resources deployment/pending --requests=cpu=50m,memory=64Mi
kubectl -n diagnostico rollout status deployment/pending
kubectl -n diagnostico delete -f manifests/troubleshooting/05-pending.yaml
```

**En tu repo,** ajusta `requests` según el uso real (ver [04b](04b-recursos.md)).

## 6. Service sin endpoints

[`06-selector.yaml`](../manifests/troubleshooting/06-selector.yaml) crea un Deployment y un Service `etiqueta`. El Pod es sano. El selector del Service tiene un typo: `etiquetas`.

```bash
kubectl -n diagnostico apply -f manifests/troubleshooting/06-selector.yaml
kubectl -n diagnostico get pods -l app=etiqueta
```

`1/1 Running`: **no hay nada raro en el Pod**. El problema está entre el Service y él. Compara los labels del Pod con el selector del Service:

```bash
kubectl -n diagnostico get pods --show-labels
kubectl -n diagnostico get svc etiqueta -o wide
kubectl -n diagnostico describe svc etiqueta
```

El Pod tiene `app=etiqueta`; la columna `SELECTOR` del Service dice `app=etiquetas`, y `Endpoints:` sale vacío. Compruébalo llamando al Service por su nombre desde el Pod de este escenario, que trae `wget`. Es la misma llamada que haría otro servicio del namespace:

```bash
kubectl -n diagnostico exec deploy/etiqueta -- wget -qO- -T 3 http://etiqueta
```

Falla con `Connection refused` y `command terminated with exit code 1` (o con un timeout, según cómo enrute tu cluster). Corrige el selector y repite la prueba:

```bash
kubectl -n diagnostico patch service etiqueta -p '{"spec":{"selector":{"app":"etiqueta"}}}'
kubectl -n diagnostico get endpointslices -l kubernetes.io/service-name=etiqueta
kubectl -n diagnostico describe svc etiqueta | grep Endpoints
kubectl -n diagnostico exec deploy/etiqueta -- wget -qO- -T 3 http://etiqueta
kubectl -n diagnostico delete -f manifests/troubleshooting/06-selector.yaml
```

`Endpoints` ahora lista la IP del Pod con `:8080` y la llamada devuelve el JSON de la app. **En tu repo,** haz que el selector y los labels del Pod salgan de la misma fuente; escritos a mano en dos archivos, este typo te va a pasar.

## 7. ConfigMap que falta

[`07-configmap-faltante.yaml`](../manifests/troubleshooting/07-configmap-faltante.yaml) lee `MESSAGE` de `configMapKeyRef` con el ConfigMap `app-config`. Ese ConfigMap existe en `default` desde la [05b](05b-configmap.md), pero no en `diagnostico`.

```bash
kubectl -n diagnostico apply -f manifests/troubleshooting/07-configmap-faltante.yaml
kubectl -n diagnostico get pods -l app=faltante
kubectl -n diagnostico describe pod -l app=faltante
kubectl -n default get configmap app-config
kubectl -n diagnostico get configmap
```

El estado es `CreateContainerConfigError`: el contenedor ni siquiera se creó, así que no hay logs. En Events: `Error: configmap "app-config" not found`. Un ConfigMap vive en un namespace: el de `default` no le sirve a un Pod de `diagnostico`. Con un Secret o con `envFrom` pasa igual. Si la referencia lleva `optional: true`, el Pod arranca sin ella.

Crea el ConfigMap. No hace falta tocar el Deployment: el kubelet reintenta solo.

```bash
kubectl -n diagnostico create configmap app-config --from-literal=MESSAGE="hola desde diagnostico"
kubectl -n diagnostico wait --for=condition=Ready pod -l app=faltante --timeout=120s
kubectl -n diagnostico exec deploy/faltante -- sh -c 'echo "MESSAGE=$MESSAGE"'
kubectl -n diagnostico delete -f manifests/troubleshooting/07-configmap-faltante.yaml
```

Puede tardar unos segundos mientras el kubelet reintenta. Al final, `MESSAGE=hola desde diagnostico`. **En tu repo,** el ConfigMap o el Secret van en el repo y se despliegan **antes** que el Deployment que los usa, en el mismo namespace.

## Checklist

1. `kubectl get pods`: lee `STATUS`, `READY` y `RESTARTS`.
2. `kubectl describe pod`: baja a **Events**; mira `Last State`, `Exit Code` y el evento `BackOff`.
3. `kubectl logs` (y `--previous` solo si ya reinició; si falla, vuelve a `logs`). Sin contenedor no hay logs.
4. `kubectl exec` o `kubectl debug` para probar desde dentro. Si el Pod está bien y nadie le llega: Service, selector y endpoints.
5. Corrige en Git y vuelve a desplegar. Un `patch` en vivo confirma la causa, no es el arreglo.

## Limpieza

Borra el namespace, con el `app-config` que creaste dentro, y confirma que `demo` sigue intacto en `default`:

```bash
kubectl delete namespace diagnostico
kubectl -n default get deploy,svc,configmap
```

Tiene que seguir `demo` con `2/2`, el Service `demo` y `app-config`. Conserva `kind-backend`: en la [parte 09](09-diseno-backend.md) lo usarás para desplegar una versión nueva de la API. El borrado del cluster queda para el final de esa parte.

## Referencias

Consultadas el 2 de diciembre de 2026.

- [Depurar Pods](https://kubernetes.io/docs/tasks/debug/debug-application/debug-pods/) y [depurar Pods en ejecución](https://kubernetes.io/docs/tasks/debug/debug-application/debug-running-pod/): `describe`, eventos, `kubectl debug` y contenedores efímeros.
- [Determinar la razón de un fallo de Pod](https://kubernetes.io/docs/tasks/debug/debug-application/determine-reason-pod-failure/): `Last State` y `Exit Code`.
- [Ciclo de vida del Pod](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/): `CrashLoopBackOff` y el backoff de hasta 5 minutos.
- [Depurar Services](https://kubernetes.io/docs/tasks/debug/debug-application/debug-service/) y [recursos de contenedores](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/): endpoints, `OOMKilled`, `Insufficient cpu`.
