# Lakehouse open source en MicroK8s

Construye un repositorio Git que pueda clonarse en una VPS de UpCloud y desplegarse desde la raíz. El usuario debe poder abrir Apache Zeppelin, escribir una tabla Delta con Scala, consultarla con Spark SQL y leerla con PySpark. Al terminar la sesión, Unity Catalog debe seguir respondiendo y los datos deben seguir disponibles.

## Punto de partida

Si ya existe un proyecto, lee primero `README.md`, `helmfile.yaml`, los charts y los scripts. Conserva sus comandos y los cambios del usuario. Si solo existe este archivo, crea los entregables descritos abajo. Escribe la documentación operativa en español y mantén los secretos fuera de Git.

El primer entorno es un laboratorio de un usuario, Ubuntu Server 24.04 x86-64, MicroK8s mononodo, 4 vCPU, 16 GB de RAM y un volumen adicional de 100 GB montado en `/srv/lakehouse`. Usa este presupuesto para dimensionar una sesión interactiva. Las pruebas de rendimiento deberán indicar datos de entrada, recursos y tiempos medidos.

## Arquitectura que debes preservar

| Namespace | Componentes | Ciclo de vida |
|---|---|---|
| `plataforma` | Zeppelin, Unity Catalog OSS, PostgreSQL y SeaweedFS con endpoint S3 | Permanentes mientras la VPS esté encendida. Usa PVC separados para notas, metadatos y objetos. |
| `spark` | Pod de intérprete con el driver y pods ejecutores creados por Spark sobre Kubernetes | Se crean al usar Spark y se liberan al terminar la sesión. El namespace puede quedarse sin pods. |

Configura Spark para resolver tablas por `catalogo.esquema.tabla` a través de Unity Catalog y leer sus objetos directamente desde S3. Mantén fuera de los pods Spark las credenciales permanentes de administración del almacén. Configura cuentas de servicio y permisos limitados al namespace para crear intérpretes y ejecutores. Expón los servicios como `ClusterIP`. Documenta el acceso al notebook por túnel SSH y el acceso puntual a las API por `port-forward`.

En esta fase el cómputo bajo demanda libera recursos de una VPS compartida. La facturación independiente y el escalado de nodos a cero pertenecen a una fase posterior. Conserva la separación entre namespaces para permitir esa evolución.

## Entregables y flujo de trabajo

- Mantén cinco releases Helm independientes: `postgres`, `storage`, `catalogo`, `spark-runtime` y `notebook`. Declara sus dependencias en `helmfile.yaml`. La release del runtime prepara permisos y configuración. Zeppelin y Spark gestionan los pods de cada sesión.
- Proporciona `./scripts/bootstrap` para preparar MicroK8s, DNS, RBAC y la StorageClass local. Antes de aprovisionar PVC, verifica que `/srv/lakehouse` es un punto de montaje. Si falta, indica cómo identificar y montar el disco. El script debe preservar los datos existentes.
- Proporciona `./scripts/image` para construir la imagen con los JAR necesarios e importarla en el containerd de MicroK8s. Fija versiones explícitas. En el proyecto existente, el punto de partida es Spark 3.5.3, Scala 2.12, Delta 3.2.1, conector UC 0.2.0, servidor UC 0.7.0 y Zeppelin 0.12.0. Trata esa combinación como pendiente de validación integral. Si cambias una versión, revisa los artefactos de Scala, Hadoop/S3 y las imágenes del driver y los ejecutores conjuntamente.
- Proporciona `./scripts/deploy` para crear o reutilizar secretos, instalar las releases, preparar el bucket y el catálogo e importar la nota de ejemplo. Repetir el despliegue debe conservar las credenciales, PVC y notas editadas. Guarda los valores configurables en el repositorio y genera los secretos en la VPS.
- Proporciona `./scripts/check` para ejecutar validaciones locales sin acceso a la VPS. Incluye en el README los comandos desde un clon limpio, los requisitos de instalación, el túnel, la actualización y el diagnóstico de fallos de imagen, permisos, S3 y STS.

## Criterios de aceptación

1. **Desde un clon limpio**, ejecuta `./scripts/check`. Deben pasar `helm lint` y `helm template` para las cinco releases, junto con las comprobaciones de sintaxis de scripts y JSON.
2. **En el MicroK8s de pruebas autorizado**, ejecuta `bootstrap`, `image` y `deploy` en ese orden. Comprueba que los PVC están vinculados, los servicios responden y el almacenamiento acepta una petición STS. Comprueba el contexto antes de aplicar cambios.
3. **Desde Zeppelin**, usa Scala para escribir los enteros del 0 al 9 en la tabla de demostración `lake.demo.prueba`. Usa SQL para obtener 10 filas y suma 45. Verifica ambos valores en PySpark. Observa el intérprete y al menos un ejecutor en `spark` y comprueba que el master usa Kubernetes.
4. **Termina el intérprete**, espera a que desaparezcan sus pods y consulta la tabla por la API de Unity Catalog mientras Spark está apagado. Abre una sesión nueva y ejecuta solo la lectura PySpark. Debe devolver los mismos valores.
5. **Al validar permisos**, prueba con credenciales temporales de solo lectura la lectura autorizada, el rechazo de una escritura y el rechazo de acceso a un prefijo ajeno. Distingue esta prueba de la autenticación de usuarios de UC. Documenta el alcance real del perfil monousuario.

Al entregar un cambio, indica qué comandos ejecutaste, qué resultados observaste y qué queda pendiente. Sin una VPS disponible, entrega los archivos y los resultados locales, y deja instrucciones concretas para las pruebas de integración. Solicita confirmación antes de formatear discos, borrar datos persistentes, publicar el repositorio o crear recursos con coste.
