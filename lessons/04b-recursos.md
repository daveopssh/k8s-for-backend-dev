# 04b — Requests y limits

[Índice del curso](../README.md). Sigue el cluster de la [parte 04](04-deployment.md), con Deployment `demo` en `1.0` (`deployment-03.yaml`) y Secret creados, sin Service todavía, contexto `kind-backend`.

```bash
kubectl config current-context
kubectl get deploy demo
```

## Por qué te toca a ti

El nodo es compartido. Tu API, la de otro equipo y los componentes del sistema usan las mismas CPU y la misma RAM. Kubernetes no sabe cuánto necesita tu app. Se lo dices en el Deployment, en el bloque `resources`.

Dos cosas dependen de ese bloque:

- El **scheduler** elige el nodo según lo que **pides** (`requests`), no según lo que usas.
- El **kernel** del nodo hace cumplir lo máximo que **permites** (`limits`). Si tu proceso se pasa de memoria, lo matan. Ese reinicio a las 2 a.m. es tuyo.

## Leer el bloque

Es el que trae [`manifests/deployment-04.yaml`](../manifests/deployment-04.yaml), dentro del contenedor `app`:

```yaml
resources:
  requests:
    cpu: 50m
    memory: 64Mi
  limits:
    cpu: 200m
    memory: 128Mi
```

**requests.** Lo que reservas. El scheduler solo coloca el Pod en un nodo con esa capacidad libre. En CPU, también es tu parte del reparto cuando varios procesos compiten.

**limits.** Lo máximo que el contenedor puede usar. Puede ser mayor que el request: así tu app tiene margen en un pico.

**Unidades.** `50m` son 50 milicores: 5 % de una CPU. `1` es un core completo. En memoria, `Mi` son mebibytes (`64Mi` ≈ 67 MB). `M` son megabytes decimales: no los mezcles.

## CPU se comprime, la memoria no

Pasarse del límite no cuesta lo mismo en cada recurso.

| | CPU | Memoria |
| --- | --- | --- |
| Al pasar el límite | El kernel hace *throttling*: tu proceso espera su turno | El kernel mata el proceso: `OOMKilled` |
| ¿Reinicia el contenedor? | No | Sí, con backoff si se repite |
| Cómo se nota | Latencia más alta, sin errores | `RESTARTS` sube, exit code 137 |

La CPU es **compresible**: se puede quitar tiempo sin romper el proceso, solo lo vuelve lento. La memoria no: no se le puede quitar a un proceso lo que ya guardó. El contenedor termina con exit code **137** (128 + la señal 9, `SIGKILL`) y el kubelet lo reinicia. Si pasa una y otra vez, `RESTARTS` sube y puede aparecer `CrashLoopBackOff` entre reinicios. Los logs no dicen nada: el proceso muere sin escribir un error.

## Clases de QoS

Kubernetes clasifica cada Pod según lo que declaraste. No la eliges: sale de `requests` y `limits`.

| Clase | Cuándo | Si el nodo se queda sin memoria |
| --- | --- | --- |
| **Guaranteed** | Cada contenedor tiene `requests` y `limits` de `cpu` y `memory`, y son iguales | Se desaloja al final |
| **Burstable** | Hay algún request o limit, pero no cumple Guaranteed | En medio |
| **BestEffort** | Ningún request ni limit | Se desaloja primero |

Nuestro `demo` es **Burstable**: los requests son menores que los limits. Si defines solo limits, Kubernetes copia ese valor a los requests. Un Pod sin `resources` es BestEffort: en un nodo con presión, tu API es la primera en irse.

## Cómo usa el scheduler tus requests

El scheduler suma los requests de los Pods que ya están en el nodo y compara con lo que el nodo puede asignar. Míralo así:

```bash
kubectl describe node | grep -A 9 "Allocated resources"
```

Cuenta lo **reservado**, no lo que se usa ahora. Si ningún nodo tiene hueco, tu Pod queda en `Pending` con el evento `0/1 nodes are available: 1 Insufficient cpu`. Requests inflados desperdician capacidad; requests muy bajos llenan un nodo de Pods que luego compiten. Ese `Pending` lo provocas tú en la [08b](08b-troubleshooting.md).

## Aplicar y comprobar

```bash
kubectl apply -f manifests/deployment-04.yaml
kubectl rollout status deployment/demo
kubectl get pod -l app=demo -o custom-columns=NAME:.metadata.name,QOS:.status.qosClass,CPU_REQ:.spec.containers[0].resources.requests.cpu,MEM_LIM:.spec.containers[0].resources.limits.memory
```

Cambió la plantilla, así que hay un rollout. Las dos filas tienen que decir `Burstable` en `QOS`, con `50m` y `128Mi`. Si ves Pods `BestEffort`, son los viejos que aún están terminando: repite el comando en unos segundos.

```bash
kubectl describe pod -l app=demo
```

Busca `Limits`, `Requests` y `QoS Class`. El Deployment sigue en `1.0`, con el Secret.

## Opcional: `kubectl top` con metrics-server

`kubectl top` muestra el uso real. Necesita **metrics-server**, que kind no trae. En un cluster del trabajo, plataforma suele tenerlo instalado: prueba `kubectl top pod` antes de instalar nada.

```bash
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.9.1/components.yaml
kubectl patch -n kube-system deployment metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
kubectl -n kube-system rollout status deploy/metrics-server
```

El `patch` agrega `--kubelet-insecure-tls` porque el kubelet de kind usa certificados autofirmados. Es **solo para este laboratorio local**: no lo copies a un cluster real.

Espera un minuto, porque las primeras métricas tardan en llegar. Después:

```bash
kubectl top node
kubectl top pod -l app=demo
```

Verás algo así, con números distintos en tu máquina:

```text
NAME              CPU(cores)   MEMORY(bytes)
demo-7d9c-4kq2x   1m           18Mi
demo-7d9c-m8v5z   1m           18Mi
```

## Ver el throttling con `/burn`

La API tiene una ruta que hasta ahora no usábamos. `GET /burn?seconds=N` mantiene un core al 100 % durante `N` segundos (de 1 a 30). Sirve para ver el límite de CPU. Necesitas metrics-server.

En una terminal, abre un túnel a un Pod:

```bash
kubectl port-forward deploy/demo 18080:8080
```

En otra terminal, lanza el burn y mira el uso mientras corre:

```bash
curl -s "localhost:18080/burn?seconds=30" &
sleep 25
kubectl top pod -l app=demo
wait
```

El Pod ocupado marca cerca de `200m`, su límite (en nuestras pruebas entre unos `150m` y `200m`, según cuándo caiga la muestra), y nunca por encima. Intentaba usar un core entero y el kernel lo frenó. El otro Pod sigue en `1m`. metrics-server se actualiza cada pocos segundos y va con retraso, así que la primera muestra aún puede salir baja. Si pasa, repite `kubectl top pod -l app=demo` antes de que termine el burn. Al final, `curl` imprime `{"burned": 30, "version": "1.0"}`.

`/burn` gira un tiempo fijo de reloj. Por eso la respuesta tarda lo mismo con límite o sin él. En un handler real, que calcula algo y termina, el mismo trabajo tardaría más con `200m`: eso es latencia sin ningún error en los logs.

Cierra el port-forward.

## El límite de memoria

El límite de memoria no se prueba con un curl. Si el proceso pasa `128Mi`, el kernel lo mata y el Pod muestra `OOMKilled`. En la [08b](08b-troubleshooting.md) lo provocas y aprendes a leerlo en `describe`.

## Guardarraíles de la plataforma

Plataforma puede poner reglas por namespace. Un **LimitRange** da valores por defecto a los contenedores sin `resources`, o los acota. Un **ResourceQuota** limita lo que suma todo el namespace. Si tu Pod no entra, el error aparece al crearlo, o el Deployment no logra crear Pods y verás por qué en `kubectl describe replicaset`. Cuando pasa, pregunta qué reglas hay antes de tocar los números.

## Valores de partida para un backend

- **Mide primero.** Corre tu servicio con tráfico realista y mira `kubectl top`, o tus métricas. No copies números de un blog.
- **Memoria.** `request` cerca del uso normal. `limit` igual al request o un poco arriba. Un límite muy justo mata la app en un pico; uno enorme esconde fugas.
- **CPU.** Pon siempre `request`: el scheduler y el reparto lo usan. Los `limits` de CPU son debate abierto: algunos equipos los ponen para que un Pod no consuma de más, otros los quitan para evitar el throttling. Sigue la política de tu plataforma.
- **El runtime tiene que respetar el contenedor.** Un `limit` de memoria no cambia cuánta memoria cree el runtime que tiene. En la JVM, usa `-XX:MaxRAMPercentage`. En Node, `--max-old-space-size`. En Python, cada worker (gunicorn, uvicorn) es otro proceso con su memoria: cuenta cuántos lanzas.

## Para la siguiente lección

`demo` se queda en `deployment-04.yaml`: dos réplicas, imagen `1.0`, Secret y `resources`. Si instalaste metrics-server, puede quedarse. La [parte 05](05-service.md) parte de este estado y crea el Service.

## Referencias

Consultadas el 2 de diciembre de 2026.

- [Resource management for Pods and containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/): requests, limits, unidades, throttling y OOM.
- [Pod Quality of Service classes](https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/): reglas de Guaranteed, Burstable y BestEffort.
- [Node-pressure eviction](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/): orden de desalojo.
- [Limit Ranges](https://kubernetes.io/docs/concepts/policy/limit-range/) y [Resource Quotas](https://kubernetes.io/docs/concepts/policy/resource-quotas/).
- [metrics-server v0.9.1](https://github.com/kubernetes-sigs/metrics-server/releases/tag/v0.9.1): la versión fijada en esta lección.
