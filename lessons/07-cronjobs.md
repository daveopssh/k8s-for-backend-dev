# 07 — Workers, Jobs y CronJobs

[Índice del curso](../README.md). Sigue al laboratorio de [Gateway API](06-ingress-gateway.md). Usamos el mismo cluster `kind-backend`: el Gateway ya no está, pero el Deployment `demo`, el Service, el Secret y el ConfigMap `app-config` siguen.

## Cuándo usar cada uno

No todo lo que corre en Kubernetes responde HTTP. La pregunta es: **¿qué dispara el trabajo y cuándo termina?**

| Trabajo | Recurso | Ejemplo |
| --- | --- | --- |
| Un worker que espera trabajo continuamente | `Deployment` | Consumir mensajes de una cola conforme llegan |
| Una tarea que se ejecuta una vez y termina | `Job` | Rellenar un campo en datos históricos |
| Una tarea que empieza a una hora y termina | `CronJob` | Generar un resumen diario |

Un `Job` crea Pods para completar una tarea. Un `CronJob` crea un **Job nuevo** según el horario. No pongas un scheduler dentro de cada réplica de la API: con tres réplicas podrías generar el mismo resumen tres veces. API y worker pueden reutilizar la imagen, pero arrancar con comandos distintos. Si el worker solo consume de una cola y no recibe conexiones, no necesita su propio Service.

## Probar una tarea programada

El [`CronJob`](../manifests/cronjob.yaml) usa `demo-api:1.0`, ya cargada en kind. En vez de arrancar el servidor, ejecuta un comando Python que llama a `http://demo/health`, imprime el resultado y termina. Es una tarea de ejemplo sin efectos secundarios. Al estar en el mismo namespace, resuelve `demo` por el DNS del Service: no necesita Gateway ni port-forward.

Lee tres campos del YAML:

- `schedule: "* * * * *"` dispara la tarea cada minuto. Para un resumen diario a las 03:00 UTC usarías `schedule: "0 3 * * *"` con `timeZone: Etc/UTC`.
- `jobTemplate` define el Job que se crea en cada ejecución. `restartPolicy: Never` hace que el contenedor no se reinicie en el mismo Pod; `backoffLimit: 1` permite que el Job intente de nuevo si falla.
- `concurrencyPolicy: Forbid` evita solapar Jobs programados del **mismo** CronJob. No impide un Job manual ni garantiza exactamente una ejecución.

Aplica y copia la plantilla a un Job manual para probarla sin esperar al reloj:

```bash
kubectl --context kind-backend -n default apply -f manifests/cronjob.yaml
kubectl --context kind-backend -n default create job demo-check-manual --from=cronjob/demo-check
kubectl --context kind-backend -n default wait --for=condition=Complete job/demo-check-manual --timeout=90s
kubectl --context kind-backend -n default logs job/demo-check-manual
```

Debe imprimir `demo /health: HTTP 200`. Si falla, revisa `kubectl --context kind-backend -n default describe job/demo-check-manual` y los logs antes de seguir.

Ahora deja que el horario haga su trabajo:

```bash
kubectl --context kind-backend -n default get jobs --watch
```

Busca un Job `demo-check-` con un sufijo numérico. Si todavía no aparece, espera al próximo minuto. Cuando veas `1/1` en `COMPLETIONS`, sal con `Ctrl+C` y usa el nombre de ese Job con `kubectl --context kind-backend -n default logs job/<nombre>`. El resultado es el mismo, pero ahora lo creó el CronJob.

## Diseña para reintentos

Un Job puede reintentar, y un [CronJob puede omitir o duplicar una ejecución](https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/#job-creation). Si la tarea envía un resumen, usa una clave como `cuenta + fecha` para que repetirla no envíe el mismo resumen dos veces. `Forbid` no sustituye ese diseño.

## Limpieza

Elimina el CronJob. Kubernetes también borra los Jobs que dependen de él, incluido el que creaste con `--from=cronjob`:

```bash
kubectl --context kind-backend -n default delete -f manifests/cronjob.yaml --cascade=foreground
```

Conserva el Deployment, el Secret, el Service `demo` y el ConfigMap `app-config` para [08 — Operaciones](08-operaciones.md).
