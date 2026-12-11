"""Interactive localhost client for MiniFTP."""

import argparse
import os
import socket
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from protocolo import (
    IO_TIMEOUT_SECONDS,
    MAX_FILE_SIZE,
    PROTOCOL_VERSION,
    ProtocolError,
    receive_file_data,
    recv_control,
    send_control,
)

HOST = "127.0.0.1"
DEFAULT_PORT = 5000
DOWNLOAD_DIRECTORY = Path(__file__).resolve().parent / "descargas"


class ServerError(Exception):
    """Raised when the server returns a structured error response."""


class DownloadDeclined(Exception):
    """Raised when the user declines to overwrite a local file."""


def _validate_filename(name: Any) -> str:
    if (
        not isinstance(name, str)
        or not name
        or name in (".", "..")
        or any(character in name for character in '<>:"/\\|?*')
        or any(ord(character) < 32 for character in name)
        or name.endswith((" ", "."))
        or Path(name).name != name
    ):
        raise ProtocolError("The server supplied an unsafe file name.")
    stem = name.split(".", 1)[0].upper()
    if stem in {"CON", "PRN", "AUX", "NUL"} or (
        len(stem) == 4
        and stem[:3] in {"COM", "LPT"}
        and stem[3] in "123456789"
    ):
        raise ProtocolError("The server supplied a reserved Windows file name.")
    return name


def request_listing(sock: socket.socket) -> List[Dict[str, Any]]:
    """Request and validate the available sample-file listing."""
    previous_timeout = sock.gettimeout()
    sock.settimeout(IO_TIMEOUT_SECONDS)
    try:
        send_control(sock, {"version": PROTOCOL_VERSION, "op": "LIST"})
        response = recv_control(sock, frame_timeout=IO_TIMEOUT_SECONDS)
    finally:
        sock.settimeout(previous_timeout)
    if response is None:
        raise ProtocolError("The server closed before returning the file list.")
    if response.get("status") == "error":
        raise ServerError(str(response.get("message", "The server rejected LIST.")))
    if (
        isinstance(response.get("version"), bool)
        or response.get("version") != PROTOCOL_VERSION
        or response.get("status") != "ok"
        or not isinstance(response.get("files"), list)
    ):
        raise ProtocolError("The server returned an invalid file list.")

    files = []
    seen_names = set()
    for entry in response["files"]:
        if not isinstance(entry, dict) or set(entry) != {"name", "size"}:
            raise ProtocolError("The server returned invalid file metadata.")
        name = _validate_filename(entry["name"])
        size = entry["size"]
        if (
            isinstance(size, bool)
            or not isinstance(size, int)
            or size < 0
            or name in seen_names
        ):
            raise ProtocolError("The server returned an invalid file size or duplicate name.")
        seen_names.add(name)
        files.append({"name": name, "size": size})
    return files


def _path_exists(path: Path) -> bool:
    return os.path.lexists(str(path))


def _response_error(response: Dict[str, Any]) -> None:
    if response.get("status") == "error":
        code = response.get("code", "SERVER_ERROR")
        message = response.get("message", "The server rejected the request.")
        raise ServerError("{}: {}".format(code, message))


def download_file(
    sock: socket.socket,
    name: str,
    download_directory: Optional[Path] = None,
    confirm_overwrite: Optional[Callable[[Path], bool]] = None,
) -> Path:
    """Download one file to a temporary file, then publish it when complete."""
    safe_name = _validate_filename(name)
    if download_directory is None:
        download_directory = DOWNLOAD_DIRECTORY
    download_directory = Path(download_directory)
    if download_directory.is_symlink():
        raise OSError("The download directory cannot be a symbolic link.")
    download_root = download_directory.resolve()
    download_root.mkdir(parents=True, exist_ok=True)
    destination = download_root / safe_name
    if destination.parent != download_root:
        raise ProtocolError("The download path escapes the download directory.")
    if destination.is_dir():
        raise IsADirectoryError("The download destination is a directory.")

    overwrite_allowed = False
    if _path_exists(destination):
        overwrite_allowed = bool(confirm_overwrite and confirm_overwrite(destination))
        if not overwrite_allowed:
            raise DownloadDeclined("Existing local file was left unchanged.")

    sock.settimeout(IO_TIMEOUT_SECONDS)
    send_control(
        sock,
        {"version": PROTOCOL_VERSION, "op": "GET", "name": safe_name},
    )
    response = recv_control(sock, frame_timeout=IO_TIMEOUT_SECONDS)
    if response is None:
        raise ProtocolError("The server closed before returning download metadata.")
    _response_error(response)
    size = response.get("size")
    if (
        isinstance(response.get("version"), bool)
        or response.get("version") != PROTOCOL_VERSION
        or response.get("status") != "ok"
        or response.get("name") != safe_name
        or isinstance(size, bool)
        or not isinstance(size, int)
        or size < 0
        or size > MAX_FILE_SIZE
    ):
        raise ProtocolError("The server returned invalid download metadata.")

    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix=".miniftp-",
        suffix=".part",
        dir=str(download_root),
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(file_descriptor, "wb") as temporary_file:
            receive_file_data(sock, temporary_file, size)
            temporary_file.flush()

        if _path_exists(destination) and not overwrite_allowed:
            overwrite_allowed = bool(confirm_overwrite and confirm_overwrite(destination))
            if not overwrite_allowed:
                raise DownloadDeclined("Existing local file was left unchanged.")
        os.replace(str(temporary_path), str(destination))
        return destination
    except (OSError, ProtocolError, DownloadDeclined):
        try:
            temporary_path.unlink()
        except FileNotFoundError:
            pass
        raise


def _confirm_overwrite(path: Path) -> bool:
    answer = input("Ya existe '{}'. ¿Sobrescribir? [s/N]: ".format(path.name))
    return answer.strip().lower() in {"s", "si", "sí", "y", "yes"}


def _show_listing(files: List[Dict[str, Any]]) -> None:
    if not files:
        print("No hay archivos disponibles.")
        return
    print("\nArchivos disponibles:")
    for index, entry in enumerate(files, start=1):
        print("{}. {} ({} bytes)".format(index, entry["name"], entry["size"]))


def _parse_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("port must be an integer") from error
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def run_client(port: int = DEFAULT_PORT) -> None:
    """Connect, show a numbered menu, and allow repeated downloads."""
    with socket.create_connection((HOST, port), timeout=IO_TIMEOUT_SECONDS) as connection:
        while True:
            connection.settimeout(IO_TIMEOUT_SECONDS)
            files = request_listing(connection)
            _show_listing(files)
            connection.settimeout(None)
            choice = input("\nNúmero para descargar o 'q' para salir: ").strip()
            if choice.lower() == "q":
                connection.settimeout(IO_TIMEOUT_SECONDS)
                send_control(connection, {"version": PROTOCOL_VERSION, "op": "QUIT"})
                recv_control(connection, frame_timeout=IO_TIMEOUT_SECONDS)
                return
            try:
                selected_index = int(choice)
            except ValueError:
                print("Introduce un número del listado o 'q'.")
                continue
            if selected_index < 1 or selected_index > len(files):
                print("La selección no corresponde a un archivo del listado.")
                continue
            selected = files[selected_index - 1]
            try:
                destination = download_file(
                    connection,
                    selected["name"],
                    confirm_overwrite=_confirm_overwrite,
                )
            except DownloadDeclined as error:
                print(error)
                continue
            print("Descarga completada: {}".format(destination))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="MiniFTP localhost client")
    parser.add_argument("--port", type=_parse_port, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    try:
        run_client(args.port)
    except (OSError, ProtocolError, ServerError) as error:
        print("Client error: {}".format(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nMiniFTP client stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
