# MiniFTP

MiniFTP es un proyecto educativo cliente-servidor para aprender sockets TCP en
Python. El cliente consulta y descarga ejemplos servidos localmente; no es una
implementación del protocolo FTP.

La aplicación usa exclusivamente la biblioteca estándar, se limita a
`127.0.0.1` y atiende un cliente a la vez. No utiliza hilos ni acceso remoto.

## Requisitos

- Python 3.
- No requiere paquetes externos.

## Ejecución

Abre dos terminales en el directorio del proyecto.

En la primera, inicia el servidor:

```powershell
python servidor.py
```

En la segunda, inicia el cliente:

```powershell
python cliente.py
```

El cliente muestra el listado numerado. Introduce el número para descargar el
archivo seleccionado o `q` para salir. Las descargas se guardan en `descargas/`;
si el nombre ya existe, el cliente pide confirmación antes de reemplazarlo.

Por defecto, ambos programas usan `127.0.0.1:5000`. Para seleccionar otro puerto,
usa el mismo valor en ambas terminales, por ejemplo:

```powershell
python servidor.py --port 5001
python cliente.py --port 5001
```

Detén el servidor con `Ctrl+C`.

## Pruebas

Desde la raíz del proyecto:

```powershell
python -m unittest discover -s tests -v
```

Las pruebas usan sockets locales, procesos temporales y directorios de prueba;
no requieren servicios ni dependencias externas.

## Estructura

- `servidor.py`: servidor secuencial de muestras.
- `cliente.py`: menú de listado y descarga.
- `protocolo.py`: encuadre TCP y transferencia por bloques.
- `servidor_archivos/`: archivos de ejemplo ofrecidos por el servidor.
- `descargas/`: destino de las descargas locales.
- `docs/requisitos.md`: requisitos funcionales y técnicos.
- `docs/arquitectura.md`: arquitectura, protocolo y plan de implementación.
- `tests/`: pruebas automatizadas.
