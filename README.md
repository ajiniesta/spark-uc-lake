# Lakehouse Delta en MicroK8s

Laboratorio para **un usuario y una sesión** en Ubuntu Server 24.04 x86-64, 4 vCPU, 16 GB, disco de sistema de 50 GB y un volumen de 100 GB en `/srv/lakehouse`. Zeppelin resuelve `lake.demo.prueba` mediante la API REST de Unity Catalog (UC); el driver y el ejecutor acceden a los objetos directamente por S3A con credenciales temporales. No hay un clúster Spark standalone, metastore Hive compartido ni almacenamiento de tablas en el driver.

| Namespace | Release | Qué queda instalado |
|---|---|---|
| `plataforma` | `postgres` | PostgreSQL 16.10, PVC de 8 Gi para los metadatos de UC |
| | `storage` | SeaweedFS 4.55 (master, volume, filer y S3 en un proceso), PVC de 70 Gi, bucket `lakehouse`, STS |
| | `catalogo` | UC OSS 0.7.0 con JDBC PostgreSQL; HTTP 8080 |
| | `notebook` | Zeppelin 0.12.0, HTTP 8080, RPC 12320 y PVC de 4 Gi para configuración y notas |
| `spark` | `spark-runtime` | Dos cuentas de servicio y RBAC; ningún workload permanente |

Un driver (1 CPU, heap 2 Gi + 1 Gi de margen) y un ejecutor fijo del mismo tamaño dejan memoria para Python, los servicios y el nodo. El lanzador crea un servicio DNS por intérprete; los ejecutores conectan al driver por los puertos 22321/22322. El driver crea los ejecutores con la cuenta `spark-executor` sin token de Kubernetes. Al cerrar la sesión se libera cómputo, **no** se reduce la factura de la VPS. Los servicios son internos.

```text
AGENTS.md                         instrucciones del proyecto
helmfile.yaml                     dependencias y orden de disponibilidad
charts/{postgres,storage,catalogo,notebook,spark-runtime}/
  Chart.yaml, values.yaml, templates/
charts/notebook/files/            plantilla del pod y servicio del intérprete
config/{interpreter,iam}.json     propiedades de Spark y rol STS
images/Dockerfile                 targets runtime y catalogo; JAR con SHA-256
infra/storageclass.yaml           hostpath con Retain y WaitForFirstConsumer
notebooks/lakehouse.json          nota importable con tres párrafos
scripts/{bootstrap,image,deploy,configure,check,test-sts}
scripts/{common,api.py,secret.py}  soporte de los comandos
```

## Instalación desde un clon limpio

Clona este repositorio (sustituye `URL_DEL_REPOSITORIO` por su URL) y ejecuta los comandos desde la raíz. Todos los charts son locales: no hay repositorios Helm ni subcharts que descargar. Para `check` bastan Bash, Python 3, PyYAML, Jinja2 y Helm 3; no usa kubeconfig. Para la VPS hacen falta además `sudo`, snapd, Docker con BuildKit/buildx, kubectl, Helmfile, jq y boto3. Las imágenes y los JAR se descargan durante la instalación; la sesión no necesita resolver paquetes Maven.

```bash
git clone URL_DEL_REPOSITORIO spark-uc-lake
cd spark-uc-lake
sudo apt-get update
sudo apt-get install -y ca-certificates curl git jq snapd python3-yaml python3-jinja2 python3-boto3 docker.io docker-buildx
sudo usermod -aG docker "$USER"    # volver a entrar por SSH para activar el grupo
sudo snap install kubectl --classic --channel=1.32/stable
# Herramientas probadas, linux/amd64. Verificar las descargas antes de instalar.
tools=$(mktemp -d)
(
  cd "$tools" || exit 1
  set -e
  curl -fsSLO https://get.helm.sh/helm-v3.18.4-linux-amd64.tar.gz
  curl -fsSLO https://get.helm.sh/helm-v3.18.4-linux-amd64.tar.gz.sha256sum
  sha256sum -c helm-v3.18.4-linux-amd64.tar.gz.sha256sum
  tar xzf helm-v3.18.4-linux-amd64.tar.gz
  sudo install linux-amd64/helm /usr/local/bin/helm
  url=https://github.com/helmfile/helmfile/releases/download/v1.1.7
  curl -fsSLO "$url/helmfile_1.1.7_linux_amd64.tar.gz"
  curl -fsSLO "$url/helmfile_1.1.7_checksums.txt"
  grep ' helmfile_1.1.7_linux_amd64.tar.gz$' helmfile_1.1.7_checksums.txt | sha256sum -c -
  tar xzf helmfile_1.1.7_linux_amd64.tar.gz helmfile
  sudo install helmfile /usr/local/bin/helmfile
)
./scripts/check
```

**Primera prueba sin volumen adicional.** Ejecuta `export LAKEHOUSE_USE_SYSTEM_DISK=1` antes de los comandos de instalación y en cada nueva sesión SSH en la que los repitas. `bootstrap` creará `/srv/lakehouse/pv` como directorio normal. Los datos persisten entre sesiones, pero comparten espacio con el sistema, las imágenes y el shuffle: comprueba `df -h /` antes de construir y desplegar. Montar después un volumen sobre `/srv/lakehouse` ocultaría estos datos; detén los servicios y migra los datos antes de cambiar de disco.

**Con volumen adicional (por defecto).** `lsblk -o NAME,SIZE,FSTYPE,UUID,MOUNTPOINTS` distingue el volumen adicional del disco de sistema. Si ya tiene un sistema de archivos, identifica su UUID, crea `/srv/lakehouse` y móntalo (`sudo mount UUID=UUID_VERIFICADO /srv/lakehouse`). Persiste ese montaje en `/etc/fstab` por UUID, con su tipo real, antes del primer despliegue. Verifica con `findmnt --mountpoint /srv/lakehouse` después de cada reinicio. No arranques MicroK8s sin ese volumen. Si el disco está vacío, detente: la preparación destructiva requiere autorización. Ningún script formatea discos.

```bash
hostname; lsblk -f
export KUBECONFIG="$HOME/.kube/lakehouse.kubeconfig"  # también en futuras sesiones SSH
./scripts/bootstrap
# Si bootstrap acaba de añadirte a microk8s: reconecta por SSH, exporta KUBECONFIG y repítelo.
kubectl config current-context; kubectl get nodes -o wide
docker info >/dev/null
./scripts/image
./scripts/deploy
kubectl -n plataforma get pvc,deploy,svc
kubectl -n spark get pods
```

`bootstrap` prepara un kubeconfig privado si no existe. Antes de cambiar el clúster los scripts comparan el contexto `microk8s` y el UID de `kube-system` con el MicroK8s de la VPS. `deploy` reutiliza el Secret `lakehouse`; espera los probes y el Job del bucket antes de instalar los consumidores. `configure` comprueba la emisión por STS, crea el catálogo y el esquema, actualiza solo las propiedades declaradas e importa la nota una vez. Guarda su ID en el ConfigMap `lakehouse-note`: renombrar o editar la nota no provoca una segunda importación. No actives `bash -x` ni vuelques los Secrets. Un objeto Secret de Kubernetes no es una copia cifrada.

Los PVC escriben en `/srv/lakehouse/pv`. El provisionador hostpath no impone cuotas reales. Docker usa su `DockerRootDir`; containerd de MicroK8s escribe normalmente en `/var/snap/microk8s/common/var/lib/containerd`. El shuffle, los logs y los directorios de trabajo efímeros viven en el disco del nodo (emptyDir/kubelet o capa escribible del contenedor). Vigila **ambos** discos, especialmente durante el build y la importación de imágenes grandes: `df -h / /srv/lakehouse; docker system df; microk8s ctr images ls`. No purgues imágenes ni PVC para actualizar una release.

## Acceso y prueba de aceptación

Desde el equipo del usuario (sustituye `usuario@vps`):

```bash
ssh -T -o ExitOnForwardFailure=yes -L 127.0.0.1:8080:127.0.0.1:18080 usuario@vps \
  'microk8s kubectl -n plataforma port-forward --address=127.0.0.1 svc/notebook 18080:8080'
```

Mantén abierta la conexión y visita **http://127.0.0.1:8080**. Abre `Lakehouse`. En otra terminal en la VPS: `kubectl -n spark get pods -w`. Ejecuta en orden:

1. `%spark`: exige `sc.master` con `k8s://`, crea la tabla externa Delta en `s3://lakehouse/demo/prueba` y escribe los enteros 0–9 si la tabla está vacía. La nota no trunca una tabla existente.
2. `%spark.sql`: `count(*)` y `sum(id)` deben dar **10 y 45**. Deben verse el intérprete y un pod `spark-role=executor` (`kubectl -n spark get pods -L spark-role -o wide`).
3. `%spark.pyspark`: la aserción comprueba ambos resultados mediante el nombre de tres partes.
4. En Zeppelin, **Interpreter → spark → Restart** y confirma (cierra el grupo; se crea de nuevo al ejecutar). En la VPS:

```bash
kubectl -n spark wait --for=delete pod --all --timeout=180s
kubectl -n spark get pods   # sin pods
kubectl -n plataforma port-forward --address=127.0.0.1 svc/catalogo 18081:8080
# Desde otra terminal de la VPS, sin iniciar Spark:
curl -fsS http://127.0.0.1:18081/api/2.1/unity-catalog/tables/lake.demo.prueba | jq '{table_id,catalog_name,schema_name,name,storage_location}'
```

5. Vuelve a ejecutar **solo el tercer párrafo**. La sesión nueva debe leer 10 y 45 sin reescritura. Ejecuta `./scripts/test-sts` en la VPS: pide a UC `READ` para el `table_id`, lee un commit Delta, exige **403 AccessDenied** al intentar crear un objeto nuevo en esa tabla y al leer un objeto existente fuera de su prefijo. Para distinguir denegación de objeto inexistente crea y retira su propio objeto de control con otras credenciales temporales. El test no recibe la clave de administrador. `AccessDenied` en cualquiera de las operaciones permitidas, `404` en la prueba negativa o una escritura aceptada son fallos.
6. Comprueba idempotencia: edita el título de un párrafo y guarda la nota, termina la sesión. Guarda la huella del Secret y los UID de PVC sin revelar los valores:

```bash
estado() {
  kubectl -n plataforma get secret lakehouse -o json | jq -cS .data | sha256sum
  kubectl -n plataforma get pvc -o custom-columns=PVC:.metadata.name,UID:.metadata.uid,PV:.spec.volumeName
  kubectl -n plataforma get cm lakehouse-note -o jsonpath='{.data.id}'; echo
}
antes=$(estado)
./scripts/deploy
test "$(estado)" = "$antes"
```

Reabre la nota por el mismo ID, verifica la edición y ejecuta solo la lectura. `./scripts/configure` también puede repetirse por separado.

## Actualización y diagnóstico

Desde el clon actualizado, tras cerrar el intérprete y verificar el contexto y el montaje:

```bash
./scripts/check
helmfile --kube-context microk8s -l name=notebook sync  # solo Zeppelin
./scripts/configure                                      # si cambió config/interpreter.json
```

`values.yaml` en cada chart contiene imagen, tamaño y recursos aplicables. Para cambiar un binario usa **una etiqueta local nueva** en `scripts/image` y el chart correspondiente; reconstruye e importa antes de `sync` (`IfNotPresent`). No cambies aisladamente la imagen de los ejecutores. El launcher inyecta `spark.kubernetes.driver.pod.name`, `spark.driver.host`, puertos e imagen en la sesión. Ejecutores y driver usan el mismo target `runtime` con Spark 3.5.3, Scala 2.12.18, Java 17.0.12, Python 3.10.12, Delta 3.2.1, cliente/conector UC 0.2.0, Hadoop/S3A 3.3.4 y AWS SDK v1 1.12.262. El servidor Zeppelin usa su propia JVM 11. La receta S3 del [conector v0.2.0](https://github.com/unitycatalog/unitycatalog/blob/v0.2.0/docs/rapidstart.md) usa estas versiones de Spark, Delta y S3A. UC 0.7.0 usa AWS SDK v2 para `AssumeRole`; la imagen añade PostgreSQL JDBC 42.7.13 al classpath real. No se mezclan los SDK de cliente y servidor.

| Síntoma | Qué comprobar |
|---|---|
| `Pending`, `ImagePullBackOff` | `kubectl -n spark describe pod NOMBRE`; `microk8s ctr images ls` (la caché Docker no basta), nombre completo, tag, memoria, espacio del nodo. `kubectl -n plataforma get events --sort-by=.lastTimestamp`. |
| `Forbidden` al lanzar | `kubectl auth can-i create pods -n spark --as=system:serviceaccount:plataforma:notebook` y `kubectl auth can-i create pods -n spark --as=system:serviceaccount:spark:spark-driver` deben decir `yes`. La misma pregunta para `get secrets -n plataforma` debe decir `no`. |
| RPC o ejecutor sin driver | `kubectl -n spark get pods,svc,endpoints`; verifica el servicio por intérprete, puertos 22321/22322 y el servicio `notebook` con RPC 12320. `kubectl -n spark logs POD`. |
| UC o PostgreSQL no listos | `kubectl -n plataforma logs deploy/catalogo`; `kubectl -n plataforma exec deploy/postgres -- pg_isready -U unity -d unity`; comprueba PVC, DNS y JDBC. No regeneres el Secret para reparar una BD existente. |
| S3/STS | `kubectl -n plataforma logs deploy/storage`; si el hook falla, `kubectl -n plataforma logs job/storage-bucket`. Revisa endpoint HTTP, reloj, región `us-east-1`, acceso path-style, rol y política. `./scripts/configure` debe obtener un token y `./scripts/test-sts` probar su alcance. No imprimas la respuesta de credenciales. |
| `NoSuchMethodError` / `ClassNotFoundException` | Comprueba tags y `/opt/spark/jars` en driver y ejecutor. No cargues otro Delta/Hadoop mediante `spark.jars.packages`. |

**Alcance de seguridad.** Acceso al laboratorio por SSH y red de clúster de confianza. No hay autenticación de usuarios en Zeppelin ni en UC (`server.authorization=disable`); quien alcance UC puede pedir otras credenciales. Los controles STS limitan cada token, no autentican a la persona. No publiques los puertos ni admitas workloads no confiables en estos namespaces. Un servicio compartido requeriría identidad en notebook y catálogo, autorización UC, aislamiento de red, TLS y gestión de secretos y auditoría.

## Copia en frío y recuperación

Reserva otro sistema de archivos **fuera del volumen de datos**, accesible solo al operador. Conserva fuera de la VPS una copia cifrada del respaldo, del commit usado y de cualquier cambio de configuración. Una instantánea del volumen sin el Secret no permite recuperar el servicio. Para una copia coherente, cierra el intérprete, comprueba que `spark` está vacío y detén los escritores antes de copiar. En la VPS, con el kubeconfig del laboratorio:

```bash
set -euo pipefail
source scripts/common
mount_guard
test -z "$(kubectl -n spark get pods -o name)"
umask 077
# BACKUP debe estar en el disco de respaldo, ya montado, con espacio y permisos.
: "${BACKUP:?Exporta BACKUP con la ruta de un directorio NUEVO en el disco de respaldo}"
mkdir -m 700 "$BACKUP"
git rev-parse HEAD > "$BACKUP/revision"
# Exportar objetos recreables, sin UID, resourceVersion ni estado del clúster antiguo.
kubectl -n plataforma get secret lakehouse -o json | jq '{apiVersion,kind,metadata:{name:.metadata.name,namespace:.metadata.namespace},type,data}' > "$BACKUP/secret.json"
kubectl -n plataforma get cm lakehouse-note -o json | jq '{apiVersion,kind,metadata:{name:.metadata.name,namespace:.metadata.namespace},data}' > "$BACKUP/note.json"
for claim in postgres storage notebook; do
  kubectl -n plataforma get pvc "$claim" -o json | jq '{apiVersion,kind,metadata:{name:.metadata.name,namespace:.metadata.namespace,labels:.metadata.labels,annotations:(.metadata.annotations|with_entries(select(.key|test("helm"))))},spec}' > "$BACKUP/pvc-$claim.json"
  pv=$(jq -r .spec.volumeName "$BACKUP/pvc-$claim.json")
  kubectl get pv "$pv" -o json | jq '{apiVersion,kind,metadata:{name:.metadata.name},spec} | .spec.claimRef |= {name,namespace}' > "$BACKUP/pv-$claim.json"
done
kubectl -n plataforma scale deploy/notebook deploy/catalogo --replicas=0
kubectl -n plataforma wait --for=delete pod -l 'app in (notebook,catalogo)' --timeout=180s
kubectl -n plataforma scale deploy/storage deploy/postgres --replicas=0
kubectl -n plataforma wait --for=delete pod -l 'app in (storage,postgres)' --timeout=180s
sudo tar --numeric-owner --xattrs --acls -C /srv/lakehouse -cpf - pv > "$BACKUP/pv.tar"
(cd "$BACKUP" && sha256sum *.json pv.tar revision > SHA256SUMS)
./scripts/deploy  # vuelve a poner en servicio la instalación original
```

**Restaurar en una VPS de reemplazo**, sin PVC ni datos previos: usa el mismo commit, versiones, arquitectura y nombre de nodo (`.spec.nodeAffinity` en las copias de PV). Si cambió el nombre, ajusta únicamente ese selector al nodo que realmente monta el volumen restaurado. No extraigas el archivo sobre un volumen en uso. En la VPS nueva, desde la raíz del clon:

```bash
set -euo pipefail
export KUBECONFIG="$HOME/.kube/lakehouse.kubeconfig"
: "${BACKUP:?Directorio del respaldo verificado}"
(cd "$BACKUP" && sha256sum -c SHA256SUMS)
./scripts/bootstrap
./scripts/image
test -z "$(kubectl -n plataforma get pvc -o name)"
test -z "$(sudo find /srv/lakehouse/pv -mindepth 1 -print -quit)"
sudo tar --numeric-owner --acls --xattrs -C /srv/lakehouse -xpf "$BACKUP/pv.tar"
kubectl create -f "$BACKUP/secret.json" -f "$BACKUP/note.json"
for claim in postgres storage notebook; do
  kubectl create -f "$BACKUP/pv-$claim.json" -f "$BACKUP/pvc-$claim.json"
done
./scripts/deploy
```

Comprueba los tres `Bound`, las notas editadas, la API con Spark apagado y la lectura PySpark en sesión nueva. `Retain` conserva los ficheros ante la liberación de un PV; no sustituye a una copia. No se ha ensayado una recuperación sobre UpCloud.

## Evidencia de esta implementación

- **Validación estática:** `./scripts/check` (Helm 3.18.4): cinco lints sin fallos, cinco renders, 22 manifiestos, tres PVC en `plataforma`. Se renderizó además la plantilla de sesión con datos de ejemplo. `helmfile show-dag`, `helmfile template` y el render con selector `name=notebook` funcionaron con Helmfile 1.1.7.
- **Prueba funcional local, sin Kubernetes:** se construyeron ambos targets del Dockerfile. En una red Docker temporal, con PostgreSQL 16.10, el servidor UC y SeaweedFS de los charts, el runtime ejecutó los párrafos de datos mediante `spark-shell --master 'local[2]'` y `spark-submit` (solo se adaptó la aserción del master). Scala escribió la tabla, SQL verificó 10 y 45, UC devolvió los metadatos con Spark detenido y un proceso PySpark nuevo obtuvo `Row(filas=10, suma=45)`. La implementación de `test-sts` leyó el commit con credenciales `READ` de UC y obtuvo `403 AccessDenied` en las dos operaciones prohibidas. En otra prueba contra la API real de Zeppelin, dos configuraciones/importaciones consecutivas dejaron una nota con tres párrafos. Son pruebas funcionales, no medidas de rendimiento.
- **Pendiente en la VPS:** el host de desarrollo no tenía `/srv/lakehouse` montado y `bootstrap` se detuvo antes de aplicar cambios. No se ejecutó Helm contra ese clúster. Siguen pendientes el enlace de PVC, el segundo despliegue, el túnel, RBAC/RPC y el ciclo real intérprete–ejecutor–cero pods desde Zeppelin. Usa la secuencia de instalación y los seis pasos de aceptación anteriores.
