# 06 — De Ingress a Gateway API

[Índice del curso](../README.md). Sigue el cluster de [05b — ConfigMaps](05b-configmap.md), con Deployment `demo` en `1.0`, Secret, ConfigMap `app-config` y Service creados. En esta lección, la `1.1` de la parte 02 solo se usa en el ejercicio opcional.

Este laboratorio usa el namespace `default`. Cierra los port-forwards anteriores y confirma que estás en el cluster local, no en el del trabajo:

```bash
kubectl config current-context  # debe ser kind-backend
kubectl -n default get deploy demo
kubectl -n default get svc demo
```

Si el contexto no es `kind-backend`, no sigas.

## Un Service no describe toda la entrada HTTP

ClusterIP resuelve cómo llegar a los Pods dentro del cluster. Para una API que recibe clientes externos faltan otras decisiones: dominio, rutas, TLS y a qué versión enviar cada petición.

```text
cliente → punto de entrada HTTP → Service ClusterIP → Pods
```

Eso permite mantener `api.example.com` mientras cambias el backend. También probar una versión antes de mandar a todos los usuarios, o enviar tráfico a Services distintos según la ruta.

## Ingress: lo que ya vas a encontrar

Un **Ingress** es un objeto de Kubernetes que dice qué Service recibe una petición HTTP según su dominio y ruta. Puede configurar TLS para HTTPS. No es el programa que recibe las peticiones: eso lo hace un proxy configurado por un **Ingress controller**. Por ejemplo, este Ingress manda `demo.local/` al puerto 80 del Service `demo`:

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: demo
spec:
  ingressClassName: clase-de-tu-plataforma
  rules:
    - host: demo.local
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: demo
                port:
                  number: 80
```

`ingressClassName` selecciona la clase del controller. Este ejemplo es para leer, **no para aplicar**: no vamos a instalar un Ingress controller en kind.

## Por qué estamos pasando a Gateway API

La API de Ingress es estable, pero está congelada: sigue funcionando, pero no va a ganar funciones nuevas. Con Ingress, cosas como enrutar por un header o repartir tráfico entre versiones suelen depender de anotaciones de cada controller. **Gateway API** es su sucesora y permite expresar esas reglas con campos del YAML, sin depender de esas anotaciones para el caso básico.

El retiro del controller comunitario [`ingress-nginx`](https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/) es otra cosa: se retira esa implementación, no el objeto `Ingress` de Kubernetes. **NGINX Gateway Fabric** es otro proyecto; implementa Gateway API.

## Gateway API: separar la entrada de las rutas

La misma ruta `demo.local/ → demo:80` se expresa en tres recursos:

- **`GatewayClass`** elige la implementación: `nginx` en este laboratorio. La instala el chart del controller.
- **`Gateway`** define el punto de entrada: dónde escucha y qué rutas pueden conectarse. Nuestro [`demo-gateway`](../manifests/gateway.yaml) escucha HTTP en el puerto 80 y acepta rutas de su mismo namespace. Con HTTPS, aquí pondrías la referencia al certificado. En el trabajo, normalmente lo configura plataforma.
- **`HTTPRoute`** define la regla del backend. Nuestra [ruta `demo`](../manifests/httproute.yaml) se conecta a `demo-gateway` con `parentRefs`, acepta `demo.local` en `hostnames` y manda el prefijo `/` al Service `demo` en el puerto `80` con `backendRefs`. Este es el YAML que normalmente toca el equipo de la app.

El Deployment y el Service no cambian. Si migras un servicio real, traduce sus reglas, revisa qué hacían las anotaciones del controller anterior y prueba la entrada nueva en paralelo (incluyendo TLS y redirects, si los usas). Cambia el tráfico solo después de verificarla. No basta con cambiar `kind:`.

## Instalar Gateway API y NGINX en kind

Primero instala las **CRDs** del canal estándar: son las definiciones que le enseñan a Kubernetes qué es un `Gateway` o un `HTTPRoute`. Con eso ya puedes declarar esos objetos, pero todavía no pasa tráfico.

```bash
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
```

Después instala **NGINX Gateway Fabric** con [Helm](https://helm.sh/docs/intro/install/). Su controller lee el YAML y configura el proxy NGINX que sí recibe las peticiones. Usamos la versión `2.9.0`, que admite Gateway API `v1.7.0` según la [matriz de compatibilidad](https://docs.nginx.com/nginx-gateway-fabric/overview/technical-specifications/). Si plataforma ya tiene un Gateway, normalmente solo te toca crear tu `HTTPRoute`.

```bash
helm install ngf oci://ghcr.io/nginx/charts/nginx-gateway-fabric \
  --version 2.9.0 \
  --namespace nginx-gateway --create-namespace \
  --set nginx.service.type=ClusterIP \
  --set nginxGateway.productTelemetry.enable=false \
  --wait --timeout 5m
kubectl wait gatewayclass/nginx --for=condition=Accepted --timeout=90s
```

El chart crea el controller y la `GatewayClass` `nginx`. Cuando crees el `Gateway`, el controller levantará otro Deployment, el del proxy, en `default`. En este kind no tenemos un balanceador externo: el Service del proxy es `ClusterIP` y entramos desde la laptop por `port-forward`. No hay DNS público ni TLS en esta prueba.

## Crear la entrada y probar la primera ruta

```bash
kubectl -n default apply -f manifests/gateway.yaml
kubectl -n default apply -f manifests/httproute.yaml
kubectl -n default wait gateway/demo-gateway --for=condition=Programmed --timeout=2m
kubectl -n default rollout status deployment/demo-gateway-nginx --timeout=5m
kubectl -n default describe httproute demo
```

En la ruta, bajo `Parents`, busca `Accepted: True` y `ResolvedRefs: True`: el Gateway aceptó la ruta y el controller encontró su Service. El estado puede tardar unos segundos en aparecer. Si sigue sin aparecer o alguna condición está en `False`, revisa el `describe` antes de hacer el curl.

```bash
kubectl -n default port-forward svc/demo-gateway-nginx 18080:80
```

En otra terminal:

```bash
curl -fsS -H 'Host: demo.local' http://127.0.0.1:18080/
```

Debe devolver `"version": "1.0"` y `"token_set": true`. `Host` hace coincidir el hostname sin tener que editar `/etc/hosts`. A diferencia de la parte 05, el túnel no va directo al backend: va al **proxy NGINX**, que aplica la ruta de Gateway API.

## Opcional: probar green sin cambiar el tráfico normal

Blue es el Deployment `demo` con la `1.0`, detrás del Service `demo`. Green es otro Deployment, `demo-green`, con la `1.1` y su propio Service. Los selectores usan labels distintos (`app: demo` y `app: demo-green`) para no mezclar versiones.

```bash
kubectl -n default apply -f manifests/deployment-green.yaml -f manifests/service-green.yaml
kubectl -n default rollout status deployment/demo-green
kubectl -n default apply -f manifests/httproute-preview.yaml
kubectl -n default describe httproute demo-preview
```

La [ruta de preview](../manifests/httproute-preview.yaml) comparte el Gateway, el host y el path con la ruta normal. Su condición `X-Preview: green` es más específica, así que gana cuando llega ese header. Cuando esté aceptada y sus referencias estén resueltas, prueba las dos rutas por el mismo túnel:

```bash
curl -fsS -H 'Host: demo.local' http://127.0.0.1:18080/
curl -fsS -H 'Host: demo.local' -H 'X-Preview: green' http://127.0.0.1:18080/
```

La primera respuesta debe traer `"version": "1.0"`. La segunda, `"version": "1.1"`. Las dos deben mantener `"token_set": true`.

El header de preview no es autenticación. Cualquier cliente que pueda enviarlo podría acceder a green.

### Cambiar a green y volver a blue

Una vez verificado green, cambia el destino de la única regla de la ruta normal (`rules[0]`):

```bash
kubectl -n default patch httproute demo --type=json \
  -p='[{"op":"replace","path":"/spec/rules/0/backendRefs/0/name","value":"demo-green"}]'
kubectl -n default describe httproute demo
curl -fsS -H 'Host: demo.local' http://127.0.0.1:18080/
```

Después de que NGINX reciba el cambio, el curl normal debe traer `"version": "1.1"`. La propagación es asíncrona: `Accepted` no significa que el proxy ya sirve la revisión nueva. Repite el curl hasta comprobarlo.

Rollback del tráfico: vuelve a aplicar la ruta guardada, que mantiene blue como destino general.

```bash
kubectl -n default apply -f manifests/httproute.yaml
curl -fsS -H 'Host: demo.local' http://127.0.0.1:18080/
```

Tras propagarse, vuelve `"version": "1.0"`. No borres blue antes de terminar la validación y el periodo de observación.

Esto es **blue/green**: dos entornos/versiones y cambio del destino del tráfico nuevo. No es un cambio atómico global ni mueve peticiones o conexiones que ya estaban en curso. Un **canary** sería enviar solo una fracción del tráfico a green usando pesos en `backendRefs`, observar errores/latencia y aumentar gradualmente. Los pesos distribuyen tráfico; no garantizan un porcentaje exacto en una muestra pequeña ni sesiones fijas por usuario.

Un cambio de ruta no deshace escrituras en la base de datos. Ambas versiones deben poder convivir con el esquema y los mensajes actuales. Autenticación, efectos secundarios y migraciones compatibles siguen siendo responsabilidad del backend. Las traces y métricas ayudan a decidir si mantener green o volver.

En el trabajo guarda la promoción y el rollback en Git según el flujo de despliegue del equipo. Aquí usamos un patch para ver el cambio y un apply para restaurar la fuente del curso.

## Limpieza antes de la siguiente lección

Si hiciste el ejercicio opcional, confirma primero que el curl normal volvió a `1.0`. Cierra el port-forward. Si creaste green, borra sus recursos:

```bash
kubectl -n default delete -f manifests/httproute-preview.yaml
kubectl -n default delete -f manifests/service-green.yaml -f manifests/deployment-green.yaml
```

Borra la entrada del laboratorio y desinstala el controller:

```bash
kubectl -n default delete -f manifests/httproute.yaml
kubectl -n default delete -f manifests/gateway.yaml
helm uninstall ngf --namespace nginx-gateway
```

No borres `demo`, su Secret, su Service ni el ConfigMap `app-config`: seguimos con el mismo backend en [07 — Workers, Jobs y CronJobs](07-cronjobs.md). Las CRDs de Gateway API se quedan hasta el borrado final del cluster local. No borres CRDs manualmente en un cluster compartido: eliminarías también sus recursos.

## Referencias

- [Ingress: API estable y congelada; recomendación de Gateway API](https://kubernetes.io/docs/concepts/services-networking/ingress/)
- [Gateway API: migrar desde Ingress](https://gateway-api.sigs.k8s.io/guides/getting-started/migrating-from-ingress/)
- [NGINX Gateway Fabric: instalar con Helm](https://docs.nginx.com/nginx-gateway-fabric/install/helm/)
- [Gateway API: repartir tráfico con HTTPRoute](https://gateway-api.sigs.k8s.io/guides/user-guides/traffic-splitting/)
