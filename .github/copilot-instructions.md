# Contexto del proyecto

MiniFTP es un proyecto educativo cliente-servidor para consultar y descargar
archivos mediante sockets TCP en Python. No implementa el protocolo FTP real.

## Alcance y restricciones

- Utiliza exclusivamente Python y su biblioteca estándar.
- La aplicación debe comunicarse únicamente mediante `localhost`.
- Atiende a un solo cliente a la vez; no uses hilos ni acceso remoto.
- El servidor solo debe ofrecer archivos de ejemplo del directorio
  `servidor_archivos/`.
- Los ejemplos incluyen texto, datos binarios, un archivo vacío y un nombre con
  espacios.
- No generes código Python hasta que se solicite explícitamente.

## Reglas generales

- Trabaja a partir de archivos locales y evidencia verificable.
- Respeta la estructura, las convenciones y el formato existentes.
- No inventes dependencias, APIs ni comportamientos no acordados.
- No añadas secretos, claves ni datos personales.
- Explica brevemente las decisiones técnicas que no sean evidentes.
- Haz cambios pequeños, completos y limitados a la solicitud.
- Antes de finalizar, ejecuta la validación más pequeña que cubra el cambio.
- Si no hay pruebas automatizadas aplicables, indica la validación manual.
- No arregles problemas ajenos a la tarea.

## Seguridad y calidad

- Trata las entradas del cliente como datos no confiables y valida tipo, formato
  y límites.
- Limita las rutas servidas al directorio `servidor_archivos/`; no permitas
  seleccionar archivos arbitrarios mediante rutas proporcionadas por el cliente.
- Maneja errores explícitamente y no registres información sensible.
- Mantén la transferencia de datos binarios íntegra, incluidos archivos vacíos.

## Cambios y publicación

- Ningún agente, salvo GitHub, puede preparar commits ni publicar cambios.
- GitHub necesita autorización explícita del alumno antes de preparar un commit
  o publicar; confirma el repositorio remoto y la rama indicados antes de actuar.
- No incluyas secretos ni datos personales en cambios, commits o publicaciones.
- No sobrescribas ni reescribas el historial del repositorio.

## Entorno

- El entorno de desarrollo usa Windows.
- En las respuestas, presenta las rutas internas con separadores de Windows.
