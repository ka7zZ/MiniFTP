"""Sequential localhost server for the MiniFTP sample files."""

import argparse
import os
import socket
import stat
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from protocolo import (
    IO_TIMEOUT_SECONDS,
    MAX_FILE_SIZE,
    PROTOCOL_VERSION,
    ProtocolError,
    recv_control,
    send_control,
    send_file_data,
)

HOST = "127.0.0.1"
DEFAULT_PORT = 5000
SERVER_DIRECTORY = Path(__file__).resolve().parent / "servidor_archivos"


class InvalidFilename(Exception):
    """Raised when a request does not name an allowed sample file."""


def list_available_files(directory: Path = SERVER_DIRECTORY) -> List[Dict[str, Any]]:
    """Return metadata for direct regular-file children, excluding symlinks."""
    directory = Path(directory)
    if directory.is_symlink():
        raise OSError("The sample directory cannot be a symbolic link.")
    root = directory.resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError("The sample directory is unavailable.")

    files = []
    for candidate in sorted(root.iterdir(), key=lambda item: item.name.casefold()):
        if candidate.is_symlink():
            continue
        try:
            resolved = candidate.resolve(strict=True)
            if resolved.parent != root or resolved.is_symlink():
                continue
            metadata = resolved.stat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(metadata.st_mode):
            files.append({"name": candidate.name, "size": metadata.st_size})
    return files


def open_sample(name: str, directory: Path = SERVER_DIRECTORY) -> Tuple[Any, int]:
    """Open one listed sample and return its binary stream and verified size."""
    if (
        not isinstance(name, str)
        or not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or "\x00" in name
    ):
        raise InvalidFilename("The requested name is not allowed.")

    directory = Path(directory)
    if directory.is_symlink():
        raise OSError("The sample directory cannot be a symbolic link.")
    root = directory.resolve(strict=True)
    allowed_names = {item["name"] for item in list_available_files(root)}
    if name not in allowed_names:
        raise FileNotFoundError("The requested sample is not available.")

    candidate = root / name
    if candidate.is_symlink():
        raise InvalidFilename("Symbolic links are not served.")
    resolved = candidate.resolve(strict=True)
    if resolved.parent != root or resolved.is_symlink():
        raise InvalidFilename("The requested path is outside the sample directory.")

    source = resolved.open("rb")
    try:
        metadata = os.fstat(source.fileno())
        if not stat.S_ISREG(metadata.st_mode):
            raise InvalidFilename("Only regular sample files are served.")
        return source, metadata.st_size
    except (OSError, InvalidFilename):
        source.close()
        raise


def _error(code: str, message: str) -> Dict[str, Any]:
    return {
        "version": PROTOCOL_VERSION,
        "status": "error",
        "code": code,
        "message": message,
    }


def _handle_request(
    connection: socket.socket, request: Dict[str, Any], directory: Path
) -> None:
    version = request.get("version")
    if isinstance(version, bool) or version != PROTOCOL_VERSION:
        send_control(connection, _error("UNSUPPORTED_VERSION", "Unsupported protocol version."))
        return

    operation = request.get("op")
    if operation == "LIST":
        if set(request) != {"version", "op"}:
            send_control(connection, _error("BAD_REQUEST", "LIST has unexpected fields."))
            return
        try:
            files = list_available_files(directory)
        except OSError:
            send_control(connection, _error("SERVER_ERROR", "Could not list sample files."))
            return
        try:
            send_control(
                connection,
                {"version": PROTOCOL_VERSION, "status": "ok", "files": files},
            )
        except ProtocolError:
            send_control(
                connection,
                _error("SERVER_ERROR", "The file list exceeds the control-message limit."),
            )
        return

    if operation == "GET":
        if set(request) != {"version", "op", "name"}:
            send_control(connection, _error("BAD_REQUEST", "GET requires only a file name."))
            return
        name = request["name"]
        if not isinstance(name, str):
            send_control(connection, _error("INVALID_NAME", "The requested name is invalid."))
            return
        try:
            source, size = open_sample(name, directory)
        except InvalidFilename:
            send_control(connection, _error("INVALID_NAME", "The requested name is invalid."))
            return
        except FileNotFoundError:
            send_control(connection, _error("NOT_FOUND", "The requested file is unavailable."))
            return
        except OSError:
            send_control(connection, _error("SERVER_ERROR", "Could not open the sample file."))
            return

        with source:
            if size > MAX_FILE_SIZE:
                send_control(connection, _error("FILE_TOO_LARGE", "The file exceeds the size limit."))
                return
            send_control(
                connection,
                {
                    "version": PROTOCOL_VERSION,
                    "status": "ok",
                    "name": name,
                    "size": size,
                },
            )
            previous_timeout = connection.gettimeout()
            try:
                connection.settimeout(IO_TIMEOUT_SECONDS)
                send_file_data(connection, source, size)
            finally:
                connection.settimeout(previous_timeout)
        return

    if operation == "QUIT" and set(request) == {"version", "op"}:
        send_control(connection, {"version": PROTOCOL_VERSION, "status": "ok"})
        return

    send_control(connection, _error("UNKNOWN_OPERATION", "The requested operation is unknown."))


def handle_client(connection: socket.socket, directory: Path = SERVER_DIRECTORY) -> None:
    """Handle sequential requests from one client until it disconnects."""
    with connection:
        while True:
            try:
                request = recv_control(connection, frame_timeout=IO_TIMEOUT_SECONDS)
            except ProtocolError:
                try:
                    send_control(
                        connection,
                        _error("BAD_REQUEST", "The control message is invalid."),
                    )
                except OSError:
                    pass
                return
            except OSError:
                return
            if request is None:
                return
            try:
                _handle_request(connection, request, directory)
            except (OSError, ProtocolError):
                return
            if request.get("op") == "QUIT":
                return


def _parse_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("port must be an integer") from error
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def serve_forever(port: int = DEFAULT_PORT) -> None:
    """Listen only on loopback and serve one client at a time."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((HOST, port))
        listener.listen(1)
        print("MiniFTP server listening on {}:{}".format(HOST, port), flush=True)
        while True:
            connection, _address = listener.accept()
            handle_client(connection)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="MiniFTP sample-file server")
    parser.add_argument("--port", type=_parse_port, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    try:
        serve_forever(args.port)
    except KeyboardInterrupt:
        print("\nMiniFTP server stopped.")
    except OSError as error:
        print("Server error: {}".format(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
