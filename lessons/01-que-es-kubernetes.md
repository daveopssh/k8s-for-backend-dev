# 01 — Qué es Kubernetes

[Índice del curso](../README.md). En esta lección todavía no necesitas un cluster.

## Qué es k8s

Kubernetes no corre tu código. Orquesta contenedores en varias máquinas.

Docker empaqueta y arranca un proceso. Cuando hay varias copias, en varias máquinas, que tienen que encontrarse y volver si una se muere, eso ya no es Docker. Es un orquestador. Kubernetes es ese orquestador.

No es un script que se ejecuta una vez. Declaras el estado que quieres. Un controller mira lo que hay y lo corrige.

El mapa de esta parte sale de [How Kubernetes works](https://www.cncf.io/blog/2019/08/19/how-kubernetes-works/). El [diagrama](https://www.cncf.io/wp-content/uploads/2020/09/Kubernetes-architecture-diagram-1-1-1024x698.png) sirve en pantalla: `etcd` está bien, en el control plane. El texto del post lo lista en el nodo. El dibujo dice Docker en el nodo; en kind el runtime es containerd.

## Por qué

systemd y Docker alcanzan en una sola máquina. systemd vigila un proceso: lo arranca, lo reinicia, le pone variables. Docker hace eso con un contenedor y lo empaqueta para llevarlo a otra máquina. Si el proceso se muere, vuelve en esa máquina. Si la máquina se muere, no hay otra copia. Quien llamaba se queda con una IP que ya no existe. Sacar una versión nueva es parar la vieja y levantar la nueva, o un script que escribiste tú.

Kubernetes entra cuando hay más de una copia, más de una máquina, o cuando el equipo ya dejó tu servicio en un cluster. Declaras cuántas copias, con qué variables y en qué puerto. Si un proceso muere, nace otro. Si un nodo muere, la copia que falta aparece en otro. El resto del sistema llama a un nombre, no a la IP del contenedor. Una imagen nueva entra de a poco: la vieja sigue atendiendo hasta que la nueva está lista.

Eso no es un script de deploy que corre una vez. Un controller lo compara y lo corrige mientras el servicio existe.

No hace falta crear el cluster ni operar el control plane. Si tu backend ya corre ahí, cada semana tocas alguna de estas: cuántas copias, las variables, el secreto, el nombre al que llaman los demás, los logs cuando no arranca, el cambio de imagen. La IA escribe ese YAML más rápido que tú. El CrashLoop a las 2am es tuyo. Hay que saber leerlo.

## Control plane

**API server.** La única puerta. `kubectl` habla con él por HTTP. Un Pod, un Service o un Secret no cambian si no pasan por esta API.

**etcd.** Base clave-valor con el estado del cluster: qué objetos existen y cómo quedaron. La usa el control plane. Tú no la tocas, ni con `kubectl`.

**Scheduler.** Mira los Pods que todavía no tienen máquina y elige un nodo. Compara lo que el Pod pide con lo que el nodo tiene libre.

**Controller manager.** Varios controllers en un solo proceso. Cada uno vigila un tipo de cosa. Faltan réplicas, crea Pods. Un nodo deja de latir, lo marca mal. El YAML que escribiste lo cumple uno de estos, no un script tuyo.

## Nodo

**kubelet.** El agente de cada nodo. Lee en el API server qué Pods le tocan, le dice al runtime que los arranque y manda un latido. Si el latido no llega, el control plane marca el nodo como no sano. El controller que hace eso no es el kubelet.

**kube-proxy.** En cada nodo, encamina el tráfico que entra por un Service hacia un Pod de ese Service.

El proceso del contenedor lo arranca el runtime del nodo. En kind es containerd. El Docker de tu laptop construye la imagen. No es el que corre el Pod dentro del cluster.
