# 03 — Qué es un Pod y cómo correrlo

[Índice del curso](../README.md). Cluster de [02](02-cluster-local-kind.md) creado, imagen `demo-api:1.0` cargada, contexto `kind-backend`.

```bash
kubectl config current-context
```

## Qué es un Pod

Kubernetes no corre un contenedor suelto: corre un **Pod**. Es la unidad más pequeña que puedes crear. Tiene uno o más contenedores que comparten red y pueden compartir volúmenes. En este curso, un Pod tiene un solo contenedor: nuestra API.

La imagen es `demo-api:1.0`. El contenedor es el proceso que corre esa imagen. El Pod es el objeto de Kubernetes que lo contiene y que se asigna a un nodo.

Un Pod tiene su propia IP. No es una dirección permanente: si borras el Pod y creas otro, puede tener otra IP.

Si el proceso falla, el kubelet puede reiniciar el contenedor dentro del mismo Pod. Si borras este Pod, nadie lo vuelve a crear. Reiniciar un contenedor y reemplazar un Pod no son lo mismo. En la [parte 04](04-deployment.md), un Deployment se encarga de mantener las copias.

## Crear uno con kubectl

La app escucha en el 8080. `GET /` devuelve el mensaje, la versión y si llegó un token; nunca el token. `GET /health` devuelve 200.

```bash
kubectl run demo-pod \
  --image=demo-api:1.0 \
  --image-pull-policy=IfNotPresent \
  --port=8080 \
  --env="MESSAGE=hola desde un pod"
kubectl wait --for=condition=Ready pod/demo-pod --timeout=90s
kubectl get pod demo-pod -o wide
```

`kubectl run` crea un Pod, no un Deployment. `IfNotPresent` permite usar la imagen que cargaste con `kind load`. `--port` documenta dónde escucha la app: no abre un puerto en tu laptop.

En `get`, mira `READY`, `STATUS`, `IP` y `NODE`. Si no llega a Ready:

```bash
kubectl describe pod demo-pod
kubectl logs demo-pod
```

`describe` muestra el estado y los eventos: si pudo encontrar la imagen y arrancar el contenedor. `logs` muestra lo que escribió la app. Si ves `ImagePullBackOff`, revisa la tag y el `kind load` de la parte 02.

## Probar la API

```bash
kubectl port-forward pod/demo-pod 18080:8080
```

Deja esa terminal abierta. En otra:

```bash
curl -s localhost:18080
curl -s localhost:18080/health
```

Respuesta de `/`:

```json
{"message": "hola desde un pod", "version": "1.0", "token_set": false, "token_len": 0}
```

No configuramos un token. `port-forward` es un túnel local hacia ese Pod, no una forma de publicar la API para otros servicios.

Cierra el port-forward con `Ctrl+C` antes de seguir.

## El mismo Pod, en YAML

Un comando sirve para probar. Un archivo permite leer qué vas a crear, guardarlo en Git y repetirlo.

Puedes ver el YAML sin crear otro Pod:

```bash
kubectl run demo-pod \
  --image=demo-api:1.0 \
  --image-pull-policy=IfNotPresent \
  --port=8080 \
  --env="MESSAGE=hola desde un pod" \
  --dry-run=client -o yaml
```

`--dry-run=client` solo genera la definición. [`manifests/pod.yaml`](../manifests/pod.yaml) es la versión que usamos:

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: demo-pod
  labels:
    app: demo-pod
spec:
  containers:
    - name: app
      image: demo-api:1.0
      imagePullPolicy: IfNotPresent
      ports:
        - containerPort: 8080
      env:
        - name: MESSAGE
          value: hola desde un pod
```

- `apiVersion` y `kind`: qué recurso estás creando. Un Pod usa `v1`.
- `metadata.name`: el nombre que usas en los comandos.
- `labels`: etiquetas para identificar y seleccionar recursos. No son el nombre.
- `spec.containers`: los contenedores del Pod. Aquí hay uno, llamado `app`.
- `image`: la imagen que corre el contenedor.
- `containerPort`: documenta el puerto. No publica nada.
- `env`: variables que recibe el proceso. `MESSAGE` es configuración pública, no un secreto.

No hace falta memorizar el esquema. `kubectl explain pod.spec.containers` es el diccionario.

Borra el Pod del comando antes de crear el del archivo. No son dos recursos distintos: tienen el mismo nombre. Además, muchas propiedades de un Pod no se pueden editar después de crearlo.

```bash
kubectl delete pod demo-pod
kubectl apply -f manifests/pod.yaml
kubectl wait --for=condition=Ready pod/demo-pod --timeout=90s
kubectl get pod demo-pod
```

Puedes abrir el mismo port-forward y repetir el curl. La respuesta es la misma. Cierra el túnel al terminar.

## Borrarlo y ver qué pasa

```bash
kubectl delete -f manifests/pod.yaml
kubectl get pod demo-pod
```

Devuelve `NotFound`. Esperar no lo trae de vuelta: creaste un Pod suelto, sin un controller que lo reemplace.

Esa es la pregunta para la parte 04: ¿cómo declaras que siempre quieres dos copias de esta app, aunque borres una?
