# 08 — Logs, shell y copiar

[Índice del curso](../README.md). Sigue el cluster de la [parte 07](07-cronjobs.md), con los Jobs de prueba retirados y Deployment `demo`, Secret, ConfigMap `app-config` y Service conservados, contexto `kind-backend`.

```bash
kubectl config current-context
```

`kubectl exec deploy/demo` y `kubectl logs deploy/demo` eligen un Pod. Con 2 réplicas no controlas cuál. Para elegir uno concreto, usa su nombre. Para ver los logs de ambos, usa `kubectl logs -l app=demo`.

## Logs

```bash
kubectl logs deploy/demo --tail=20
kubectl logs -l app=demo --prefix --tail=10
```

`--prefix` pone el nombre del Pod delante. Sin eso, las líneas de las dos copias se mezclan.

Si el contenedor muere y se reinicia, `kubectl get pods` muestra un `RESTARTS` que sube y `kubectl describe pod` un evento `Warning` `BackOff` (`Back-off restarting failed container...`). El STATUS puede decir `Error`, `OOMKilled` o `CrashLoopBackOff` según el momento y la versión de Kubernetes. `CrashLoopBackOff` es una razón que muestra kubectl, no una fase del Pod.

Mientras el contenedor espera para reiniciar, `kubectl logs <pod>` muestra la ejecución que acaba de morir. Cuando ya arrancó otra vez, `kubectl logs <pod> --previous` muestra la anterior. Si `--previous` responde `unable to retrieve container logs`, usa `logs` sin `--previous`. Lo practicas en la [parte 08b](08b-troubleshooting.md).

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

## Tarea

Unos 10 minutos. No hace falta reconstruir la imagen: `RELEASE` es una env.

1. Pide solo esto, y lee el diff antes de aplicarlo:

```text
Agrega al contenedor app del Deployment demo la env RELEASE con el valor mi-nombre.
No toques el Secret, la imagen, las replicas ni el Service.
Devuélveme solo el bloque env completo y el comando kubectl para aplicarlo.
```

2. Confirma que `API_TOKEN` sigue viniendo de `secretKeyRef` y que `RELEASE` es texto plano.
3. Aplica y espera `kubectl rollout status deployment/demo`.
4. Si tienes un túnel abierto, ciérralo. Abre uno nuevo con `kubectl port-forward svc/demo 18080:80` y, en otra terminal, ejecuta `curl -s localhost:18080`. Tiene que traer `"release": "mi-nombre"` y `"token_set": true`.
5. `kubectl logs -l app=demo --tail=20` no debe contener el token.

Cierra el port-forward y conserva `kind-backend`. En la [parte 08b](08b-troubleshooting.md) rompes cosas a propósito, en un namespace aparte, para aprender a diagnosticarlas. El borrado del cluster queda para el final de la [parte 09](09-diseno-backend.md).
