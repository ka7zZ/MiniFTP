# Requisitos de MiniFTP

## Objetivo

Desarrollar una aplicación educativa cliente-servidor para consultar y descargar
archivos de ejemplo mediante sockets TCP. MiniFTP no implementará el protocolo
FTP real.

## Requisitos funcionales

- El servidor ofrecerá los archivos de `servidor_archivos/`.
- El cliente se conectará al servidor local y podrá solicitar el listado de
  archivos disponibles.
- El cliente podrá seleccionar un archivo del listado y descargarlo en
  `descargas/`.
- Se deben poder transferir archivos de texto, binarios y vacíos, incluyendo
  nombres de archivo con espacios.
- El cliente recibirá una respuesta clara cuando el archivo solicitado no esté
  disponible o se produzca un error de transferencia.
- El servidor atenderá un único cliente a la vez.

## Requisitos técnicos

- Implementación futura en Python usando únicamente su biblioteca estándar.
- Comunicación mediante sockets TCP sobre `localhost`; no se admite acceso
  remoto.
- Sin hilos ni concurrencia: el servidor procesa los clientes secuencialmente.
- Los datos se transferirán sin alterar los bytes del archivo.
- Las descargas del cliente se guardarán en `descargas/`.
- El servidor solo expondrá archivos de ejemplo incluidos en
  `servidor_archivos/`. Las solicitudes no podrán escapar de ese directorio ni
  seleccionar rutas arbitrarias del equipo.
- El protocolo de aplicación debe distinguir mensajes de control y contenido de
  archivos de forma que permita transferir archivos binarios y vacíos.
- El código deberá poder ejecutarse en Windows con Python instalado, sin
  servicios ni dependencias externas.

## Fuera de alcance

- Compatibilidad con comandos o clientes FTP reales.
- Conexiones desde otros equipos o redes.
- Atención concurrente de varios clientes, hilos o procesos.
- Acceso a archivos distintos de los ejemplos del proyecto.
- Autenticación, cifrado, interfaz gráfica o instalación de paquetes externos.
