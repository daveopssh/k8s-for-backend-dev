# 04 — El Deployment

[Índice del curso](../README.md). Cluster de la [parte 03](03-pod.md), Pod suelto borrado, imágenes `1.0` y `1.1` cargadas, contexto `kind-backend`.

```bash
kubectl config current-context
```

En la parte 03 borraste un Pod y no volvió. Para desplegar nuestra app usamos un **Deployment**: repone los Pods que faltan y permite actualizar la app sin cambiar los Pods a mano. Tú le das la plantilla y le dices cuántas copias quieres.

La base es [`manifests/deployment-01.yaml`](../manifests/deployment-01.yaml). Los tres archivos de esta lección actualizan el mismo Deployment, `demo`, y cada uno añade algo al anterior. Empieza con el primero:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: demo
spec:
  replicas: 2
  selector:
    matchLabels:
      app: demo
  template:
    metadata:
      labels:
        app: demo
    spec:
      containers:
        - name: app
          image: demo-api:1.0
          imagePullPolicy: IfNotPresent
          ports:
            - containerPort: 8080
          readinessProbe:
            httpGet:
              path: /health
              port: 8080
            periodSeconds: 5
```

**apiVersion y kind.** `apps/v1` y `Deployment`. Un Pod suelto es `v1` / `Pod`. No los cambies de sitio.

**metadata.name.** `demo`. Los comandos dicen `deployment/demo` o `deploy/demo`.

**replicas.** Cuántas copias quieres. El controller crea o mata Pods hasta ese número. Kubernetes guarda la plantilla en un ReplicaSet. No lo edites: el Deployment lo pisa.

**selector.** Qué Pods son de este Deployment. Tiene que ser igual a los labels de la plantilla. Si no coinciden, no avanza.

**template.** El Pod que va a crear. Cambiar algo aquí (imagen, env, probe) es un rollout: nacen Pods nuevos. `replicas` no está en la plantilla. Escalar no la cambia.

**containers.name.** `app`. `kubectl set image` usa ese nombre, no el de la imagen.

**image.** Qué corre. La tag es la versión. `demo-api:1.0` hoy. Cambiarla está más abajo.

**imagePullPolicy.** `IfNotPresent` porque `kind load` ya metió la imagen en el nodo. Si el nodo no la tiene, igual intenta bajarla.

**containerPort.** Documenta el 8080. No publica nada. Aquí probamos con `port-forward`; en la [parte 05](05-service.md) damos acceso estable con un Service.

**readinessProbe.** Cada 5 segundos, `GET /health` al 8080. No pregunta si el proceso está vivo. Pregunta si puede recibir tráfico. Si responde 200, el Pod está Ready y el Service le manda peticiones. Si falla, el Pod sigue corriendo y sale del Service. Nadie lo reinicia por esto.

El otro probe se llama liveness. Si ese falla, Kubernetes mata el contenedor. No está en este archivo. No los mezcles: readiness saca del tráfico, liveness reinicia.

`port-forward` no mira el probe. El Service sí.

## Crear

```bash
kubectl apply -f manifests/deployment-01.yaml
kubectl rollout status deployment/demo
kubectl get deploy demo
```

`READY 2/2` es el número que importa. Un Pod de más puede quedar un momento en `Terminating`.

```bash
kubectl describe pod -l app=demo
```

Busca `Readiness` y `Conditions`. `Ready True` es el probe en verde.

Borra las dos copias de demo y mira cómo aparecen otras con nombres distintos:

```bash
kubectl delete pod -l app=demo
kubectl rollout status deployment/demo
kubectl get pods -l app=demo
```

El comando borra las dos copias de demo. El Deployment las reemplaza; el Pod suelto de la parte 03 no volvía.

## Probar la API

Todavía no hay Service. `port-forward` puede elegir un Pod del Deployment y conectar tu puerto local directamente al 8080 de ese Pod:

```bash
kubectl port-forward deploy/demo 8080:8080
```

No balancea entre las réplicas ni publica la app para otros servicios. Es solo el túnel local de esta prueba.

En otra terminal:

```bash
curl -s localhost:8080
```

```json
{"message": "sin MESSAGE", "version": "1.0", "token_set": false, "token_len": 0}
```

No hay env. La app usa el default.

## Editar

Mismo nombre, otro archivo: no crea un segundo Deployment. [`deployment-02.yaml`](../manifests/deployment-02.yaml) es el 01 más `MESSAGE`.

```bash
kubectl apply -f manifests/deployment-02.yaml
kubectl rollout status deployment/demo
```

Cierra el port-forward y ábrelo. El túnel anterior puede seguir en el Pod viejo o cerrarse cuando ese Pod termina.

```bash
kubectl port-forward deploy/demo 8080:8080
```

En otra terminal:

```bash
curl -s localhost:8080
```

`"message"` pasa a `"hola desde el deployment"`. Cambió la plantilla, así que los Pods son nuevos.

`kubectl edit deployment/demo` cambia el objeto vivo y no el archivo. Al siguiente apply, el archivo gana. No lo uses si el YAML es la fuente.

`kubectl set env deployment/demo MESSAGE=otro` hace lo mismo sin abrir el archivo. El archivo no se entera. El apply de después lo pisa.

## Escalar

`kubectl scale` cambia `replicas`. No toca la imagen ni las env. Aquí no hay autoescalado: el número se queda hasta que lo cambies.

```bash
kubectl scale deployment/demo --replicas=3
kubectl rollout status deployment/demo
kubectl get deploy demo
kubectl get pods -l app=demo
kubectl scale deployment/demo --replicas=2
kubectl rollout status deployment/demo
```

Lo mismo, en el archivo: cambias `replicas` y haces apply. `scale` no guarda ese cambio en el YAML.

## Cambiar la imagen

La tag `1.1` ya tiene que estar cargada (`kind load` en la parte 02). `APP_VERSION=1.1` va dentro de la imagen, no en el YAML. `app` es el nombre del contenedor.

```bash
kubectl set image deployment/demo app=demo-api:1.1
kubectl rollout status deployment/demo
```

El rollout no mata las dos copias a la vez. La nueva no entra al Service hasta que `/health` pasa.

`port-forward` se queda pegado al Pod que eligió al arrancar. Ciérralo y ábrelo para probar un Pod nuevo.

```bash
kubectl port-forward deploy/demo 8080:8080
```

En otra terminal:

```bash
curl -s localhost:8080
```

`"version"` tiene que ser `"1.1"`.

Si la imagen nueva está mal:

```bash
kubectl rollout undo deployment/demo
kubectl rollout status deployment/demo
```

Eso vuelve a la tag anterior. No edites el YAML a mano para deshacer si el undo ya lo hace.

## Variables de entorno y Secrets

### Una variable con valor directo

Ya usamos `MESSAGE` en [`manifests/deployment-02.yaml`](../manifests/deployment-02.yaml). Dentro del contenedor, el proceso recibe una variable de entorno:

```yaml
env:
  - name: MESSAGE
    value: hola desde el deployment
```

La app la lee con `os.environ.get("MESSAGE", "sin MESSAGE")`. Cambiar el mensaje no necesita reconstruir la imagen: cambias el YAML y haces apply. Como cambia la plantilla, el Deployment crea Pods nuevos con ese valor.

### Una variable desde un Secret

El token vive en un **Secret**. Puedes pasarlo al Pod como variable de entorno o montarlo como archivo. Aquí empezamos con la variable. Este es [`manifests/secret.yaml`](../manifests/secret.yaml):

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: app-secret
type: Opaque
stringData:
  API_TOKEN: demo-token-no-es-real
```

El Deployment referencia el nombre y la key, no copia el token:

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

Para Python, `API_TOKEN` también es una variable de entorno. La app la lee con `os.environ.get("API_TOKEN", "")`: no necesita hablar con la API de Kubernetes.

### Cuándo usar cada uno

No es **env o Secret**: `env` es cómo recibe el dato el proceso; un Secret es dónde guardas el valor sensible en Kubernetes.

- **`env` con `value`:** configuración no sensible, como un mensaje, un nivel de logs o una URL pública. El valor queda visible en el Deployment.
- **Secret con `secretKeyRef`:** contraseñas, tokens y API keys. El Deployment solo guarda la referencia.
- **Secret como archivo:** si la app espera un certificado, una clave o un archivo de credenciales en una ruta, monta el Secret como volumen en vez de convertirlo en env.

Las env se fijan al arrancar el contenedor. Si actualizas solo el Secret, las env de los contenedores existentes no cambian: necesitas recrear los Pods, por ejemplo con `kubectl rollout restart deployment/demo`. Un Secret montado sin `subPath` sí actualiza sus archivos con el tiempo, pero la app tiene que releerlos.

### Quién puede acceder al Secret

Base64 no es cifrado. Restringimos el acceso a la API de Secrets con **RBAC** (control de acceso basado en roles). Un `Role` define qué operaciones se permiten en el namespace y un `RoleBinding` asigna esos permisos a usuarios, grupos o ServiceAccounts. Da `get`, `list` o `watch` sobre `secrets` solo a quien los necesite: las tres operaciones pueden revelar valores.

Para comprobar si tu usuario puede leer `app-secret` en el namespace actual, sin imprimir el valor:

```bash
kubectl auth can-i get secret/app-secret
```

Un `no` solo comprueba ese acceso directo. Quien puede crear un Pod que monte el Secret, o usar `kubectl exec` en un contenedor que ya lo recibe, también puede llegar al valor. No pongas un token real en Git, en pantalla ni en el chat de la IA.

### Aplicar y comprobar

[`manifests/deployment-03.yaml`](../manifests/deployment-03.yaml) trae las dos env de arriba y, para mostrar ambas formas, monta el mismo Secret, readOnly, en `/var/run/secrets/app`. Nuestra app usa la env, no el archivo: no necesita las dos formas para funcionar. Ese volumen no es un disco persistente.

Primero crea `app-secret` en el mismo namespace que el Deployment. Puedes aplicar el YAML del curso:

```bash
kubectl apply -f manifests/secret.yaml
```

O, si todavía no existe, crearlo directamente con `kubectl`. Elige una de las dos formas: ambas crean un Secret de tipo `Opaque` con la clave `API_TOKEN`.

```bash
kubectl create secret generic app-secret \
  --from-literal=API_TOKEN=demo-token-no-es-real
```

Usa `--from-literal` aquí solo con el token falso: el comando puede quedar en el historial de la terminal. Después aplica el Deployment:

```bash
kubectl apply -f manifests/deployment-03.yaml
kubectl rollout status deployment/demo
kubectl exec deploy/demo -- sh -c 'echo "MESSAGE=$MESSAGE token_len=${#API_TOKEN} version=$APP_VERSION"'
```

Este archivo deja la imagen en `1.0`. Tiene que decir `token_len=21` y `version=1.0`, sin mostrar el token.

Cierra el port-forward y ábrelo otra vez. En otra terminal, haz el curl:

```bash
kubectl port-forward deploy/demo 8080:8080
```

```bash
curl -s localhost:8080
```

La respuesta debe traer `"token_set": true`. La [parte 04b](04b-recursos.md) parte de este Deployment con el Secret y le agrega requests y limits.

Cierra el port-forward al terminar.
