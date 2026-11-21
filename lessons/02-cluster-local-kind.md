# 02 — Cluster local con kind

[Índice del curso](../README.md).

kind mete Kubernetes en Docker. Cada nodo del cluster es un contenedor. Mismo `kubectl` que en producción. No sirve para correr el tráfico real.

## La app

[`app/server.py`](../app/server.py) es la API de este curso. Unas 60 líneas, Python de la biblioteca estándar, sin dependencias. Escucha en el 8080.

`GET /` devuelve `message`, `version` y si llegó un token. No imprime el token. `version` queda dentro de la imagen al construirla (`APP_VERSION`). El mensaje y el token no van en la imagen: llegan después, por variables. Las rutas y el YAML son la parte 03.

El [`Dockerfile`](../app/Dockerfile) parte de `python:3.12-alpine`. Hay dos tags, `demo-api:1.0` y `demo-api:1.1`. Es la misma app. La segunda sirve cuando cambies la imagen.

Hace falta Docker, `kubectl` y `kind`. Versiones de referencia: kind 0.32.0 (nodo v1.36.1) y kubectl 1.35.0.

```bash
docker info
kind version
kubectl version --client
kubectl config current-context   # anótalo
```

Si `kind` no está:

```bash
curl -Lo kind https://kind.sigs.k8s.io/dl/v0.32.0/kind-linux-amd64
chmod +x kind
sudo install kind /usr/local/bin/kind
```

`kubectl`: https://kubernetes.io/docs/tasks/tools/

## Crear

[`kind.yaml`](../kind.yaml) define un solo nodo. Para este laboratorio no hacen falta workers.

```bash
kind create cluster --config kind.yaml
kubectl get nodes
kubectl get pods -A
```

El contexto queda en `kind-backend`. `kind create` lo deja como contexto actual. Antes de cada `apply`, mira `kubectl config current-context`.

Volver al contexto de antes, sin borrar el cluster:

```bash
kubectl config use-context <el-que-anotaste>
```

## La imagen

En el trabajo la imagen no se queda en la laptop. Se construye, se etiqueta con la dirección de un registry y se hace `docker push`. El nodo no tiene tu daemon de Docker. Cuando nace el Pod, el runtime la baja de ese registry. Si es privado, hacen falta credenciales. En la [parte 09](09-diseno-backend.md) hay un ejemplo opcional con un registry privado y CI.

Aquí no hay push. kind corre cada nodo como un contenedor, con su propio containerd. No ve las imágenes que acabas de construir. `kind load` las copia adentro. Sin eso, el Pod queda en `ImagePullBackOff`.

```bash
docker build -t demo-api:1.0 --build-arg APP_VERSION=1.0 app
docker build -t demo-api:1.1 --build-arg APP_VERSION=1.1 app
kind load docker-image demo-api:1.0 --name backend
kind load docker-image demo-api:1.1 --name backend
```

Carga las dos ahora. La `1.1` se usa en la parte 04.

## Otras formas de tener un cluster

Para practicar en la laptop, kind no es el único. minikube y k3d también dan un cluster chico y el mismo `kubectl`. Sirven para aprender. No cambies de herramienta a mitad del curso. Ninguno de los tres es producción.

En producción nadie corre `kind create`. En la nube el cluster lo pide quien opera la plataforma: EKS en AWS, GKE en Google, AKS en Azure. Te entregan un kubeconfig. El control plane no es tuyo.

En máquinas propias, una vía es Talos. Es un Linux que solo corre Kubernetes: el nodo no es un Ubuntu al que le instalas paquetes. Tampoco lo montamos aquí.

El YAML de tu servicio no cambia según quién creó el cluster. Todo el recorrido obligatorio se queda en kind.

## Borrar

Si sigues con el curso, espera al final de la [parte 09](09-diseno-backend.md).

```bash
kind delete cluster --name backend
kubectl config use-context <el-que-anotaste>
```
