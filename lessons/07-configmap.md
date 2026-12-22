# 07 — ConfigMaps: la configuración fuera de la imagen

[Índice del curso](../README.md). Sigue el cluster de [06 — De Ingress a Gateway API](06-ingress-gateway.md), con el Gateway ya retirado y el Deployment `demo` en `1.0` (`deployment-04.yaml`), Secret y Service `demo` creados, contexto `kind-backend`.

```bash
kubectl config current-context
kubectl get deploy,svc demo
```

## Para qué sirve un ConfigMap

Una imagen se construye una vez. La configuración cambia entre dev, staging y producción: una URL, un nivel de logs, un archivo de configuración. Si la metes en la imagen, necesitas una imagen por entorno. Con un **ConfigMap**, la imagen es la misma y la configuración llega desde fuera.

Un ConfigMap es un objeto con pares clave-valor, de hasta 1 MiB. Vive en un namespace y solo lo ven los Pods de ese namespace. El Pod lo recibe como **variables de entorno** o como **archivos** en un volumen, uno por clave.

## ConfigMap o Secret

| | ConfigMap | Secret |
| --- | --- | --- |
| Guarda | Configuración no sensible | Tokens, contraseñas, certificados |
| Se ve como | Texto plano | base64, que **no** es cifrado |
| Llega al Pod | Env o archivos | Env o archivos |

Los permisos (RBAC) se dan aparte en ambos; en los Secrets conviene que sean más estrictos. Si dudas, pregúntate: ¿pasaría algo si este valor aparece en un log o en Git? Si pasaría, es un Secret. `MESSAGE` es público; `API_TOKEN` no.

## Un ConfigMap para `MESSAGE`

[`manifests/configmap-app.yaml`](../manifests/configmap-app.yaml):

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: app-config
data:
  MESSAGE: hola desde un ConfigMap
```

El valor cambia a propósito (antes era `hola desde el deployment`) para ver que el cambio llegó.

[`manifests/deployment-05.yaml`](../manifests/deployment-05.yaml) es el 04 con una sola diferencia: `MESSAGE` ya no lleva `value`, sino una referencia, igual que el Secret:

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

Existe también `envFrom`, que importa **todas** las claves:

```yaml
envFrom:
  - configMapRef:
      name: app-config
```

Es más corta, pero el YAML ya no dice qué variables recibe la app, y una clave nueva en el ConfigMap crea una variable sin que cambie tu Deployment. Para pocas variables, prefiere las referencias explícitas: un typo falla pronto y el YAML documenta lo que la app lee.

### Aplicar y comprobar

El ConfigMap tiene que existir antes que los Pods que lo usan. Si no, el Pod no arranca.

```bash
kubectl apply -f manifests/configmap-app.yaml
kubectl apply -f manifests/deployment-05.yaml
kubectl rollout status deployment/demo
kubectl exec deploy/demo -- sh -c 'echo "MESSAGE=$MESSAGE token_len=${#API_TOKEN} version=$APP_VERSION"'
```

Tiene que decir `MESSAGE=hola desde un ConfigMap`, `token_len=21` y `version=1.0`. Antes de abrir el túnel, repite esto hasta que no quede ningún Pod `Terminating`; un túnel sobre un Pod viejo te mostraría el mensaje anterior:

```bash
kubectl get pods -l app=demo
```

Abre el túnel por el Service y, en otra terminal, haz el curl:

```bash
kubectl port-forward svc/demo 8080:80
curl -s localhost:8080   # en otra terminal
```

El JSON trae `"message": "hola desde un ConfigMap"`, `"version": "1.0"` y `"token_set": true`. Cierra el port-forward.

## Un archivo completo: nginx como proxy

Un ConfigMap también guarda **archivos**. Caso habitual: un proxy delante de tu API, con su configuración fuera de la imagen. En [`manifests/nginx/nginx.conf`](../manifests/nginx/nginx.conf), el bloque que importa:

```nginx
location / {
    proxy_pass http://demo;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    add_header X-Proxy nginx-configmap always;
}
```

El archivo real también trae `events`, `http`, `mime.types`, el log de acceso a stdout y `/nginx-health`. `proxy_pass http://demo` usa el nombre del Service de la [parte 05](05-service.md); `add_header` identifica al proxy.

### Crear el ConfigMap desde el archivo

El archivo real se queda en Git; el ConfigMap se genera a partir de él:

```bash
kubectl create configmap nginx-config --from-file=nginx.conf=manifests/nginx/nginx.conf --dry-run=client -o yaml | kubectl apply -f -
kubectl get configmap nginx-config
```

`--dry-run=client -o yaml` imprime el YAML sin crear nada y `apply` lo aplica, así que puedes repetirlo cada vez que cambie el archivo. `nginx.conf=` es la clave y será el nombre del archivo en el Pod. `DATA` tiene que decir `1`.

### El Deployment del proxy

La imagen es `nginx:1.30-alpine`. El nodo la descarga de Docker Hub la primera vez, así que necesitas internet y el primer rollout puede tardar. [`manifests/proxy.yaml`](../manifests/proxy.yaml) trae un Deployment `proxy` de una réplica (con readiness en `/nginx-health` y `resources`, como en la [04b](04b-recursos.md)) y un Service `proxy`. Lo importante está en el volumen:

```yaml
volumeMounts:
  - name: nginx-config
    mountPath: /etc/nginx/nginx.conf
    subPath: nginx.conf
    readOnly: true
volumes:
  - name: nginx-config
    configMap:
      name: nginx-config
```

**subPath.** Sin `subPath`, el volumen tapa el directorio entero: si montaras el ConfigMap en `/etc/nginx`, desaparecería `mime.types` y nginx no arrancaría. Con `subPath: nginx.conf` montas **solo ese archivo**. Tiene un costo, que verás en un momento.

```bash
kubectl apply -f manifests/proxy.yaml
kubectl rollout status deployment/proxy
kubectl get pods -l app=proxy
```

Tiene que salir `1/1 Running`. Abre el túnel al Service del proxy y, en otra terminal, haz el curl con `-i`:

```bash
kubectl port-forward svc/proxy 18081:80
curl -si localhost:18081   # en otra terminal
```

Ves `HTTP/1.1 200 OK`, la cabecera `X-Proxy: nginx-configmap` y el JSON de `demo`. Nginx agregó la cabecera y `demo` respondió el cuerpo: la petición pasó por el proxy y por el Service. `kubectl logs deploy/proxy` muestra el log de acceso.

## Cambiar la configuración

Un ConfigMap no llega igual a todos lados:

- **Env.** Se fijan al arrancar el contenedor. Cambiar el ConfigMap no cambia un Pod que ya corre: hay que reemplazarlo.
- **Archivo montado sin `subPath`.** El kubelet lo actualiza en cerca de un minuto. La app tiene que volver a leerlo.
- **Archivo montado con `subPath`.** Nunca se actualiza en un Pod existente.

Además, nginx lee su configuración al arrancar y no se entera de cambios sin `nginx -s reload`. Compruébalo. Genera una copia con otro valor de cabecera y actualiza el ConfigMap:

```bash
sed 's/nginx-configmap/nginx-configmap-v2/' manifests/nginx/nginx.conf > /tmp/nginx-v2.conf
kubectl create configmap nginx-config --from-file=nginx.conf=/tmp/nginx-v2.conf --dry-run=client -o yaml | kubectl apply -f -
```

El ConfigMap ya tiene el valor nuevo. El Pod, no:

```bash
kubectl get configmap nginx-config -o jsonpath='{.data.nginx\.conf}' | grep X-Proxy
kubectl exec deploy/proxy -- grep X-Proxy /etc/nginx/nginx.conf
```

La primera línea dice `nginx-configmap-v2`; la segunda sigue con `nginx-configmap`, por el `subPath`. Reemplaza el Pod:

```bash
kubectl rollout restart deployment/proxy
kubectl rollout status deployment/proxy
kubectl exec deploy/proxy -- grep X-Proxy /etc/nginx/nginx.conf
```

Ahora sí dice `nginx-configmap-v2`. Cierra el port-forward anterior, que seguía en el Pod viejo, y repite `kubectl get pods -l app=proxy` hasta que solo quede el Pod nuevo. Luego ábrelo otra vez:

```bash
kubectl port-forward svc/proxy 18081:80
curl -si localhost:18081 | grep -i x-proxy   # en otra terminal
```

La cabecera es `X-Proxy: nginx-configmap-v2`. Cierra el túnel. En tu repo, edita `nginx.conf` en Git, regenera el ConfigMap con el mismo comando y reinicia; la copia en `/tmp` fue solo para el laboratorio.

### Que el cambio de config provoque un rollout

`rollout restart` a mano es fácil de olvidar. Un patrón común es guardar un hash de la configuración en una anotación de la plantilla del Pod (`checksum/config`). Si cambia la configuración, cambia el hash y la plantilla, y Kubernetes hace el rollout solo; los charts de Helm lo hacen así. Aquí solo lo nombramos.

Un ConfigMap también puede marcarse con `immutable: true`: ya no se edita. Para cambiarlo creas uno nuevo (`nginx-config-v2`) y apuntas el Deployment a ese nombre, lo que provoca el rollout. Evita ediciones accidentales.

## Limpieza

Borra el proxy y su configuración. Conserva `app-config` y el Deployment `demo` en `deployment-05.yaml`, además del Secret y el Service `demo`:

```bash
kubectl delete -f manifests/proxy.yaml
kubectl delete configmap nginx-config
kubectl get deploy,svc,configmap
```

Tiene que quedar `demo` con `2/2`, el Service `demo` y `app-config`. `kube-root-ca.crt` lo crea Kubernetes en cada namespace; déjalo. La [parte 08 — Workers, Jobs y CronJobs](08-cronjobs.md) parte de este estado: imagen `1.0`, Secret, ConfigMap y Service.

## Referencias

Consultadas el 2 de diciembre de 2026.

- [ConfigMaps](https://kubernetes.io/docs/concepts/configuration/configmap/): límite de 1 MiB, uso como env y como volumen, actualizaciones, `subPath` e `immutable`.
- [Configurar un Pod para usar un ConfigMap](https://kubernetes.io/docs/tasks/configure-pod-container/configure-pod-configmap/): `configMapKeyRef`, `envFrom` y `--from-file`.
- [Secrets](https://kubernetes.io/docs/concepts/configuration/secret/): por qué base64 no es cifrado.
