# 01 — Qué es Kubernetes

[Índice del curso](../README.md). En esta lección todavía no necesitas un cluster.

## Qué es k8s

Kubernetes es un orquestador de contenedores. Lo desarrolló Google y luego lo donó a la CNCF.

¿Qué significa orquestar? Un cluster es un grupo de nodos que trabajan juntos. Kubernetes decide en qué nodo corre cada Pod, dirige el tráfico y repone las copias que faltan.

## Por qué

systemd y Docker alcanzan en una sola máquina. systemd vigila un proceso: lo arranca, lo reinicia, le pone variables. Docker hace eso con un contenedor y lo empaqueta para llevarlo a otra máquina. Si el proceso se muere, vuelve en esa máquina. Si la máquina se muere, no hay otra copia. Quien llamaba se queda con una IP que ya no existe. Sacar una versión nueva es parar la vieja y levantar la nueva, o un script que escribiste tú.

Kubernetes entra cuando hay más de una copia, más de una máquina, o cuando el equipo ya dejó tu servicio en un cluster. Declaras cuántas copias, con qué variables y en qué puerto. Si un proceso muere, nace otro. Si un nodo muere, la copia que falta aparece en otro. El resto del sistema llama a un nombre, no a la IP del contenedor. Una imagen nueva entra de a poco: la vieja sigue atendiendo hasta que la nueva está lista.

## Control plane

**kube-apiserver.** La única puerta. `kubectl` habla con él por HTTP. Un Pod, un Service o un Secret no cambian si no pasan por esta API.

**etcd.** Base clave-valor con el estado del cluster: qué objetos existen y cómo quedaron. La usa el control plane. Tú no la tocas, ni con `kubectl`.

**kube-scheduler.** Mira los Pods que todavía no tienen máquina y elige un nodo. Compara lo que el Pod pide con lo que el nodo tiene libre.

**Controller manager.** Varios controllers en un solo proceso. Comparan lo que pediste con lo que hay. Si faltan réplicas, crean Pods. Si un nodo deja de latir, lo marcan como no sano.

**Cloud controller manager.** Conecta Kubernetes con el proveedor de nube. Por ejemplo, la integración con AWS puede crear un balanceador cuando pides un Service de tipo `LoadBalancer`.

## Nodo

**kubelet.** El agente de cada nodo. Lee en el API server qué Pods le tocan, le dice al runtime que los arranque y manda un latido. Si el latido no llega, el control plane marca el nodo como no sano. El controller que hace eso no es el kubelet.

**kube-proxy.** En cada nodo, encamina el tráfico que entra por un Service hacia un Pod de ese Service.

**Container runtime.** Arranca y para los contenedores. Kubernetes quitó la integración directa con Docker Engine y hoy usa la interfaz CRI con runtimes como containerd o CRI-O. En kind, Docker construye las imágenes en tu laptop y containerd corre los contenedores dentro del nodo.
