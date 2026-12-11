# MiniFTP: arquitectura y plan de implementación

## 1. Objetivo y alcance

MiniFTP será una aplicación educativa cliente-servidor para listar y descargar
archivos de ejemplo mediante sockets TCP.

El programa:

- Usará Python y únicamente su biblioteca estándar.
- Se comunicará exclusivamente por `localhost`.
- Atenderá un cliente a la vez, sin hilos ni acceso remoto.
- Servirá solo archivos de ejemplo dentro de `servidor_archivos/`.
- Permitirá descargar archivos de texto, binarios, vacíos y con espacios en el nombre.
- Guardará las descargas en `descargas/`.
- No implementará el protocolo FTP real.

El alumno aprobó esta arquitectura y sus decisiones para implementar la primera
versión.

## 2. Arquitectura propuesta

### `servidor.py`

Responsable de escuchar conexiones TCP en la interfaz local, aceptar un cliente
y procesar sus solicitudes secuencialmente. Para cada petición, delega el manejo
de mensajes al protocolo compartido y el acceso a archivos a las comprobaciones
del servidor.

Debe:

- Atender un cliente hasta que cierre la conexión o se produzca un error
  irrecuperable; después aceptar el siguiente.
- Enumerar solo archivos regulares directamente dentro de
  `servidor_archivos/`.
- Comprobar cada nombre solicitado y evitar traversal, rutas absolutas,
  subdirectorios y enlaces simbólicos.
- Anunciar el tamaño del archivo antes de enviar su contenido.
- Transmitir archivos en bloques, sin cargarlos enteros en memoria.
- Responder con errores estructurados cuando la solicitud sea inválida o el
  archivo no esté disponible.

### `cliente.py`

Responsable de la interacción con el usuario y del flujo de descarga. Se conecta
al servidor local, solicita el listado, lo muestra numerado y traduce la
selección numérica al nombre anunciado por el servidor.

Debe:

- Validar que la selección sea un número correspondiente a un elemento del listado.
- Solicitar la descarga del nombre seleccionado.
- Guardar el contenido como bytes en `descargas/`.
- Evitar reemplazos silenciosos; consultar al usuario antes de sobrescribir.
- No dejar una descarga parcial como si hubiera terminado correctamente.

### `protocolo.py`

Responsable de definir y procesar el protocolo de aplicación utilizado por
cliente y servidor. Centraliza el empaquetado y lectura de mensajes de control,
así como las funciones para leer exactamente la cantidad de bytes esperada.

Debe:

- Validar las longitudes y la estructura de los mensajes.
- Gestionar lecturas y escrituras parciales de TCP.
- Mantener separados los mensajes de control y los datos binarios.
- No decidir qué archivos puede servir el servidor; esa política corresponde a
  `servidor.py`.

## 3. Protocolo TCP propuesto

TCP ofrece un flujo ordenado de bytes, no conserva los límites de los mensajes
enviados por cada extremo. Un `recv` puede entregar una parte de un mensaje o
combinar datos enviados por separado. Por eso cada mensaje de control necesita
una delimitación explícita.

### 3.1 Formato de mensajes de control

Cada mensaje de control es un objeto JSON UTF-8 con un prefijo de longitud de
**4 bytes sin signo, en orden de red**. El prefijo indica cuántos bytes ocupa
el JSON; no incluye el propio prefijo.

Cliente y servidor deben leer primero esos 4 bytes y después repetir la lectura
hasta completar la longitud indicada. El tamaño máximo de un mensaje de control
es **64 KiB**.

Un mensaje incompleto, una longitud superior al máximo o un JSON inválido se
considera error de protocolo. El receptor no debe intentar interpretar bytes
parciales como mensajes completos.

### 3.2 Peticiones

**Listado (`LIST`):**

```json
{"version":1,"op":"LIST"}
```

**Descarga (`GET`):**

```json
{"version":1,"op":"GET","name":"archivo con espacios.txt"}
```

El cliente numerará el listado localmente y enviará en `GET` el nombre exacto de
la opción seleccionada, no una ruta. El servidor validará el nombre por su
cuenta: no debe confiar en que el cliente haya usado el listado.

**Fin de sesión (`QUIT`):**

```json
{"version":1,"op":"QUIT"}
```

El servidor responde con estado correcto y cierra la conexión.

### 3.3 Respuestas

**Listado correcto:**

```json
{"version":1,"status":"ok","files":[{"name":"nota.txt","size":41},{"name":"ejemplo.bin","size":6}]}
```

El listado contiene nombres y tamaños. El cliente muestra las entradas
numeradas para seleccionar una.

**Descarga correcta:**

```json
{"version":1,"status":"ok","name":"ejemplo.bin","size":6}
```

Después de este mensaje se envían exactamente `size` bytes de contenido binario.
El cliente debe leer esa cantidad exacta antes de considerar completa la
descarga. Si el tamaño es `0`, no hay bytes de contenido y el resultado es un
archivo vacío válido.

**Error:**

```json
{"version":1,"status":"error","code":"NOT_FOUND","message":"El archivo solicitado no está disponible."}
```

Los errores previos al envío de contenido se comunican como mensajes de control.
Códigos propuestos:

- `BAD_REQUEST`: estructura o campos inválidos.
- `UNSUPPORTED_VERSION`: versión no soportada.
- `UNKNOWN_OPERATION`: operación desconocida.
- `INVALID_NAME`: nombre no permitido.
- `NOT_FOUND`: archivo ausente o ya no disponible.
- `FILE_TOO_LARGE`: tamaño superior al límite acordado.
- `SERVER_ERROR`: fallo de lectura u otro error del servidor.

Los mensajes no deben exponer rutas internas ni detalles sensibles.

### 3.4 Transferencia por bloques y desconexiones

El contenido se transmite en bloques de **64 KiB**, llamando a la operación de
envío completa del socket para cada bloque. El cliente repetirá
lecturas hasta completar el tamaño anunciado; no debe asumir que una lectura
equivale a un bloque enviado.

Si se corta la conexión antes de recibir todos los bytes anunciados:

- El cliente informa que la descarga quedó incompleta.
- El archivo temporal se elimina.
- No se presenta el archivo como una descarga correcta.
- El servidor cierra la sesión afectada y vuelve a aceptar clientes.

El tamaño máximo de archivo es **64 MiB**. El servidor comprueba el
límite antes de transmitir el encabezado de éxito. La transferencia no almacena
todo el contenido en memoria.

Si un archivo se trunca durante su lectura, el servidor cierra la conexión y el
cliente detecta el tamaño incompleto. Se asume que las muestras no cambian
mientras se sirven; una verificación criptográfica de contenido no está incluida
en esta propuesta.

## 4. Seguridad de las rutas y descargas

### Archivos servidos

El servidor solo debe exponer archivos regulares que sean hijos directos del
directorio autorizado. Debe rechazar nombres vacíos, separadores de ruta, rutas
absolutas, `.`/`..`, subdirectorios y enlaces simbólicos. También debe comprobar
que la ruta resuelta permanece dentro del directorio autorizado.

Los nombres se cotejan con los archivos disponibles, pero el servidor vuelve a
validar cada solicitud `GET`, incluso si el cliente ya recibió un listado.

### Descargas locales y sobrescritura

El cliente solo guarda en `descargas/` y usa el nombre base enviado por el
servidor, nunca una ruta recibida del usuario o una ruta remota.

Flujo recomendado:

1. Recibir la descarga en un archivo temporal dentro de `descargas/`.
2. Validar que se recibieron todos los bytes anunciados.
3. Si ya existe el archivo de destino, pedir autorización explícita al usuario.
4. Si el usuario autoriza, reemplazar el destino solo después de completar la
   descarga.
5. Si no autoriza o la transferencia falla, conservar el archivo existente y
   eliminar el temporal.

No se sobrescribe ningún archivo sin confirmación explícita.

## 5. Gestión de errores

### Errores del cliente

- Servidor no disponible o conexión rechazada.
- Desconexión o timeout durante una petición o transferencia.
- Mensaje malformado o respuesta incompatible.
- Selección vacía, inválida o fuera del listado.
- Error de escritura, falta de espacio o permisos insuficientes.
- Archivo de destino existente sin autorización para reemplazarlo.
- Transferencia de longitud distinta a la anunciada.

El cliente muestra un mensaje comprensible y no afirma que la descarga tuvo
éxito si no se completó.

### Errores del servidor

- Solicitud malformada, demasiado grande o con versión no soportada.
- Operación desconocida.
- Nombre inválido, archivo ausente o elemento que no sea un archivo regular.
- Archivo superior al límite.
- Error de lectura o desconexión del cliente.

Cuando el error ocurre antes del inicio del contenido, el servidor responde con
un mensaje de error del protocolo. Si falla durante la transmisión, cierra la
conexión: no intercala un mensaje JSON dentro del contenido binario.

## 6. Archivos previstos

```text
servidor.py
cliente.py
protocolo.py
tests/
    test_protocolo.py
    test_servidor.py
    test_cliente.py
```

No se propone crear módulos adicionales de configuración mientras no sean
necesarios. Los datos de muestra existentes permanecen en `servidor_archivos/`;
las descargas se guardan en `descargas/`.

## 7. Plan de implementación

### Tarea 1: aprobar protocolo y límites (completada)

El alumno aprobó el encuadre de mensajes, operaciones, códigos de error,
límites, tamaño de bloque, política de sobrescritura y duración de la sesión
descritos en este documento antes de comenzar la implementación.

### Tarea 2: implementar el protocolo

Crear `protocolo.py` y `tests/test_protocolo.py`.

**Criterios y pruebas:**

- Mensajes de control se leen completos aunque lleguen fragmentados.
- Mensajes sucesivos se procesan sin confundir sus límites.
- Se rechazan longitudes inválidas o superiores al máximo.
- La lectura exacta detecta cierre anticipado.
- La transferencia funciona con contenido binario y tamaño cero.

### Tarea 3: implementar el servidor

Crear `servidor.py` y `tests/test_servidor.py`.

**Criterios y pruebas:**

- Escucha únicamente en loopback y procesa un cliente cada vez.
- `LIST` devuelve solo las muestras permitidas.
- `GET` transmite los bytes y tamaño correctos.
- Se rechazan traversal, rutas absolutas, subdirectorios, enlaces y archivos
  inexistentes.
- Se gestiona el tamaño máximo y la desconexión durante una transferencia.

### Tarea 4: implementar el cliente

Crear `cliente.py` y `tests/test_cliente.py`.

**Criterios y pruebas:**

- Se conecta al servidor local, muestra el listado numerado y valida selecciones.
- Descarga archivos de texto, binarios, vacíos y con espacios en el nombre.
- Guarda el contenido íntegro en `descargas/`.
- Conserva archivos temporales o finales de forma segura ante fallos.
- No reemplaza un destino existente sin confirmación explícita.
- Informa errores de conexión, protocolo, transferencia y escritura.

### Tarea 5: pruebas integradas y documentación

Ejecutar pruebas del protocolo, cliente y servidor; actualizar el README con
instrucciones verificadas de ejecución.

**Criterios de aceptación:**

- Una sesión completa permite listar, elegir y descargar una muestra.
- Los hashes o bytes del origen y la descarga coinciden en pruebas de integridad.
- Una descarga vacía se crea correctamente.
- Errores y desconexiones no dejan una descarga parcial presentada como válida.
- No se usan dependencias externas, FTP real, hilos ni acceso remoto.

Las pruebas automatizadas utilizarán únicamente la biblioteca estándar. Para
integración TCP, se propone ejecutar el servidor de prueba en un proceso
separado para no añadir concurrencia a la aplicación.

## 8. Decisiones aprobadas para la implementación

Se aprobó implementar los siguientes valores y comportamientos:

1. **Dirección y puerto:** `127.0.0.1:5000` por defecto. Ambos programas permiten
   especificar otro puerto local con `--port`.
2. **Límite de control:** `64 KiB`.
3. **Límite de archivo:** `64 MiB`.
4. **Tamaño de bloque:** `64 KiB`.
5. **Sobrescritura:** pedir confirmación explícita y reemplazar solo después de
   completar la transferencia; si se rechaza o falla la descarga, conservar el
   archivo previo.
6. **Versión del protocolo:** `1`.
7. **Duración de conexión:** mantener la sesión para LIST/GET y cerrarla al
   salir del cliente.
8. **Timeout de red:** `15` segundos durante la recepción de una trama parcial
   y cada operación de transferencia. No se aplica mientras la sesión espera
   una selección del usuario, para que el menú interactivo no cierre la
   conexión. Un cliente conectado e inactivo conserva el único puesto del
   servidor hasta que cierre su conexión.
