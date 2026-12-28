# 09 — Operaciones: eventos, logs, shell y archivos

[Índice del curso](../README.md). Sigue el cluster de la [parte 08](08-cronjobs.md), con los Jobs de prueba retirados y Deployment `demo`, Secret, ConfigMap `app-config` y Service conservados, contexto `kind-backend`.

## Cambiar de contexto y namespace con kubectx y kubens

Un contexto indica a qué cluster te conectas y con qué credenciales. El namespace por defecto indica dónde busca `kubectl` los recursos del laboratorio. Antes de seguir, confirma que el contexto es `kind-backend`:

```bash
kubectl config current-context
```

Si tienes [kubectx y kubens](https://github.com/ahmetb/kubectx#installation), puedes listar y seleccionar cada uno:

```bash
kubectx                # lista los contextos
kubectx kind-backend   # selecciona el contexto del laboratorio
kubens                 # lista los namespaces del cluster seleccionado
kubens default         # selecciona el namespace del laboratorio
```

Cambia primero el contexto: `kubens` trabaja sobre el contexto activo. Los cambios se guardan en la configuración local de Kubernetes, así que afectan a los siguientes comandos. Las herramientas son opcionales: puedes indicar ambos destinos para un solo comando sin cambiar tu configuración:

```bash
kubectl --context kind-backend -n default get pods
```

`kubectl exec deploy/demo` y `kubectl logs deploy/demo` eligen un Pod. Con 2 réplicas no controlas cuál. Para elegir uno concreto, usa su nombre. Para ver los logs de ambos, usa `kubectl logs -l app=demo`.

## Eventos: ¿por qué no arranca el Pod?

Primero mira el estado de las réplicas y los eventos recientes del namespace actual:

```bash
kubectl get pods -l app=demo
kubectl get events --sort-by=.metadata.creationTimestamp
```

`get events` ordena los eventos por fecha de creación, con los más nuevos al final. Mira el objeto, el motivo y el mensaje. Por ejemplo, `FailedScheduling` apunta a un problema para asignar el Pod a un nodo; `FailedMount`, a un problema para montar un volumen. Un evento puede repetirse sin cambiar su fecha de creación. Los eventos caducan: no son un historial permanente.

Para enfocarte en un Pod, copia su nombre de `get pods` y reemplaza `NOMBRE_DEL_POD`:

```bash
kubectl describe pod NOMBRE_DEL_POD
```

Busca **Events** al final. Si el contenedor nunca llegó a arrancar, empieza ahí. Si arrancó y luego falló, mira los logs.

## Logs

```bash
kubectl logs deploy/demo --tail=20
kubectl logs -l app=demo --prefix --tail=10
```

`--prefix` pone el nombre del Pod delante. Sin eso, las líneas de las dos copias se mezclan.

Si el contenedor muere y se reinicia, `kubectl get pods` muestra un `RESTARTS` que sube y `kubectl describe pod` un evento `Warning` `BackOff` (`Back-off restarting failed container...`). El STATUS puede decir `Error`, `OOMKilled` o `CrashLoopBackOff` según el momento y la versión de Kubernetes. `CrashLoopBackOff` es una razón que muestra kubectl, no una fase del Pod.

Mientras el contenedor espera para reiniciar, `kubectl logs <pod>` muestra la ejecución que acaba de morir. Cuando ya arrancó otra vez, `kubectl logs <pod> --previous` muestra la anterior. Si `--previous` responde `unable to retrieve container logs`, usa `logs` sin `--previous`.

## Shell

La imagen es Alpine. Trae `sh`, no `bash`.

```bash
kubectl exec -it deploy/demo -- sh
```

Dentro del contenedor, comprueba la longitud del token sin imprimirlo:

```sh
echo "$MESSAGE"
echo "${#API_TOKEN}"
ls /app
```

Salir con `exit`. El Pod sigue. `exec` no es un reinicio.

## Copiar archivos

`kubectl cp` no acepta el Deployment. Hace falta el nombre del Pod, y `tar` dentro de la imagen. Esta lo trae.

```bash
echo "nota de demo" > /tmp/nota.txt
POD=$(kubectl get pod -l app=demo -o jsonpath='{.items[0].metadata.name}')
kubectl cp /tmp/nota.txt "$POD":/tmp/nota.txt
kubectl exec "$POD" -- cat /tmp/nota.txt
```

Al revés, los mismos argumentos cambiados de orden:

```bash
kubectl cp "$POD":/tmp/nota.txt /tmp/nota-vuelta.txt
cat /tmp/nota-vuelta.txt
```

Si aparece `tar: removing leading '/'`, ignóralo. El archivo se copió.

El archivo vive en ese Pod. Si el Deployment lo recrea, desaparece. No es un volumen.

Escalar y cambiar la imagen están en la [parte 04](04-deployment.md). No se repiten.

Conserva `kind-backend` para la [parte 10](10-diseno-backend.md); al final de esa lección borrarás el cluster.
