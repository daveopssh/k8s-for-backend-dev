# 05 — Services: un nombre estable para tu API

[Índice del curso](../README.md). Sigue el cluster de la [parte 04b](04b-recursos.md), con Deployment `demo` (con requests y limits) y Secret creados, contexto `kind-backend`.

```bash
kubectl config current-context
kubectl rollout status deployment/demo
kubectl get pods -l app=demo -o wide
```

## Por qué hace falta un Service

El Deployment mantiene las copias, pero sus Pods cambian de nombre e IP cuando los reemplaza. Otro backend no debería guardar esas IPs ni enterarse de cada rollout.

Un **Service** ofrece un punto de acceso estable. En el caso habitual, tiene un nombre DNS y una IP virtual que se mantienen mientras exista el Service. Su selector identifica los Pods que reciben tráfico; no crea ni mantiene esas copias.

En el mismo namespace, otro servicio llama a `http://demo`. Desde otro namespace puede usar `http://demo.<namespace>`. El cliente no necesita saber qué Pod atendió.

## Tipos de Service y cuándo usarlos

### ClusterIP: acceso dentro del cluster

Es el tipo por defecto. Da una IP interna y un nombre DNS. Úsalo para que un backend llame a otro dentro del cluster.

No publica tu API en Internet. Este es el que creamos en el curso.

### NodePort: un puerto en los nodos

Expone el Service en un puerto de los nodos, normalmente entre `30000` y `32767`. El cliente conecta a `IP-del-nodo:nodePort` y el tráfico llega a los Pods del Service.

Sirve cuando tienes una forma de llegar a los nodos y necesitas ese punto de entrada, por ejemplo detrás de un balanceador externo que configuras tú. No configura DNS público, TLS ni reglas de firewall por ti.

En kind, los nodos son contenedores: ese puerto no aparece automáticamente en `localhost` de tu laptop. Nuestro `kind.yaml` no configura esos mapeos. No lo usamos aquí.

### LoadBalancer: entrada mediante un balanceador externo

Pide a la infraestructura un balanceador que exponga el Service. En un cluster de nube con la integración correspondiente, puede recibir una IP o un hostname externo.

Úsalo cuando necesitas exponer un servicio fuera del cluster y la plataforma ofrece esa integración. Puede ser público o interno según la configuración del proveedor, y puede tener costo. No agrega HTTPS automáticamente.

kind no trae esa integración por defecto: cambiar solo el `type` puede dejar `EXTERNAL-IP` en `<pending>`. Aquí no instalamos un proveedor de balanceadores.

### ExternalName: un alias DNS

En vez de seleccionar Pods, hace que el nombre del Service resuelva como alias de otro nombre, por ejemplo `db.proveedor.example`.

Úsalo si necesitas un nombre interno que apunte por DNS a un servicio externo. No crea un proxy ni reescribe puertos. En HTTP y TLS, el nombre que usa el cliente puede no coincidir con el que espera el servidor: no es un reemplazo transparente para cualquier URL.

### Headless: sin IP virtual

No es un quinto tipo: es un Service con `type: ClusterIP` y `clusterIP: None`. Con selector, su DNS devuelve las IPs de los Pods disponibles en vez de una sola IP virtual.

Sirve cuando el cliente necesita descubrir y elegir instancias, como en ciertos sistemas con estado. El Service no balancea esas conexiones: el cliente decide. Nuestra API no lo necesita.

**Para este backend:** ClusterIP para llamadas internas. Para acceso externo, depende de la entrada que ofrezca tu plataforma: no cambies a NodePort o LoadBalancer solo para hacer un curl desde la laptop. Para eso tenemos `port-forward`.

## Leer nuestro YAML

[`manifests/service.yaml`](../manifests/service.yaml):

```yaml
apiVersion: v1
kind: Service
metadata:
  name: demo
spec:
  selector:
    app: demo
  ports:
    - port: 80
      targetPort: 8080
```

- `metadata.name`: el nombre DNS corto, `demo`.
- `type`: omitido, así que es `ClusterIP`.
- `selector`: busca Pods con label `app: demo`, no un Deployment llamado `demo`. Puede seleccionar Pods de cualquier origen que tengan ese label en el mismo namespace.
- `port`: el puerto del Service, 80. Por eso el cliente usa `http://demo` sin escribir puerto.
- `targetPort`: el puerto donde escucha la app, 8080.

`containerPort` en el Deployment no abre un puerto. `targetPort` debe apuntar al puerto real del proceso.

## Crear y revisar

```bash
kubectl apply -f manifests/service.yaml
kubectl get svc demo
kubectl describe svc demo
kubectl get endpointslices -l kubernetes.io/service-name=demo
```

En `get svc`, mira `TYPE`, `CLUSTER-IP` y `PORT(S)`. En `describe`, `Endpoints` debe listar los destinos. Los EndpointSlices mantienen la información de los Pods que respaldan al Service.

Si no hay destinos disponibles, revisa:

```bash
kubectl get pods -l app=demo --show-labels
kubectl describe pod -l app=demo
```

El selector debe coincidir con los labels, y los Pods deben estar Ready. Readiness decide qué Pods reciben tráfico nuevo del Service; no reinicia contenedores.

## Probar desde otro Pod

**1. Abre una shell en un Pod temporal.** Lo creamos en `default`, el mismo namespace que el Service `demo`. La imagen ya trae `curl`.

```bash
kubectl -n default run curl-demo \
  --image=curlimages/curl:8.18.0 \
  --restart=Never --rm -it \
  --command -- /bin/sh
```

**2. Desde la shell del Pod, prueba el nombre corto y el completo.**

```bash
curl -w '\n' http://demo
curl -w '\n' http://demo.default.svc.cluster.local
```

Ambos deben devolver el mismo JSON, con `"version": "1.0"` y `"token_set": true`. El nombre corto funciona porque estás en el mismo namespace. En el nombre completo, `demo` es el Service, `default` es el namespace y `svc.cluster.local` es el sufijo DNS para Services en este cluster. A diferencia de `port-forward`, aquí la petición usa el DNS interno y pasa por el ClusterIP.

**3. Sal del Pod y vuelve a tu terminal.** `--rm` borra el Pod al salir.

```bash
exit
```

## Probar desde la laptop

```bash
kubectl port-forward svc/demo 8080:80
```

En otra terminal:

```bash
curl -s localhost:8080
```

```json
{"message": "hola desde el deployment", "version": "1.0", "token_set": true, "token_len": 21}
```

Antes conectabas al 8080 de un Pod elegido desde el Deployment. Ahora le indicas a `port-forward` el puerto 80 del Service y este resuelve un Pod destino. Sigue siendo un túnel a un solo Pod: no prueba el DNS interno ni el balanceo del Service, y no filtra por readiness como el tráfico normal del Service.

El nombre `demo` es para los clientes dentro del cluster; tu laptop no lo resuelve automáticamente. Si el Pod elegido termina, vuelve a abrir el port-forward.

Cierra el túnel al terminar. En la [parte 06 — De Ingress a Gateway API](06-ingress-gateway.md) vas a enrutar tráfico HTTP a este mismo Service.
