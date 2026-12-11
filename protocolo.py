"""Framing and bounded binary-transfer helpers for MiniFTP."""

import json
import socket
import struct
from typing import Any, BinaryIO, Dict, Optional

CONTROL_HEADER_SIZE = 4
MAX_CONTROL_SIZE = 64 * 1024
MAX_FILE_SIZE = 64 * 1024 * 1024
TRANSFER_BLOCK_SIZE = 64 * 1024
PROTOCOL_VERSION = 1
IO_TIMEOUT_SECONDS = 15


class ProtocolError(Exception):
    """Raised when a peer sends an invalid or incomplete protocol message."""


class IncompleteReadError(ProtocolError):
    """Raised when a connection closes before the expected bytes arrive."""


def encode_control(message: Dict[str, Any]) -> bytes:
    """Encode a JSON control message with a four-byte network-order length."""
    if not isinstance(message, dict):
        raise ProtocolError("Control message must be a JSON object.")
    payload = json.dumps(
        message,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    if not payload or len(payload) > MAX_CONTROL_SIZE:
        raise ProtocolError("Control message exceeds the permitted size.")
    return struct.pack("!I", len(payload)) + payload


def send_control(sock: socket.socket, message: Dict[str, Any]) -> None:
    """Send one complete framed control message."""
    sock.sendall(encode_control(message))


def recv_exact(sock: socket.socket, size: int) -> bytes:
    """Receive exactly size bytes, raising if the peer closes early."""
    if size < 0:
        raise ValueError("size cannot be negative")
    chunks = []
    remaining = size
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise IncompleteReadError("Connection closed before the message was complete.")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def recv_control(
    sock: socket.socket, frame_timeout: Optional[float] = None
) -> Optional[Dict[str, Any]]:
    """Receive one control frame; return None only on a clean end between frames.

    The server can wait without a timeout for a user to choose a menu item, then
    apply a timeout to the rest of a frame once its first byte arrives.
    """
    previous_timeout = sock.gettimeout()
    first_byte = sock.recv(1)
    if not first_byte:
        return None

    try:
        if frame_timeout is not None:
            sock.settimeout(frame_timeout)
        header = first_byte + recv_exact(sock, CONTROL_HEADER_SIZE - 1)
        (payload_size,) = struct.unpack("!I", header)
        if payload_size == 0 or payload_size > MAX_CONTROL_SIZE:
            raise ProtocolError("Invalid control-message size.")

        payload = recv_exact(sock, payload_size)
        try:
            message = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ProtocolError("Invalid JSON control message.") from error
        if not isinstance(message, dict):
            raise ProtocolError("Control message must be a JSON object.")
        return message
    finally:
        sock.settimeout(previous_timeout)


def send_file_data(sock: socket.socket, source: BinaryIO, size: int) -> None:
    """Send exactly size bytes from a binary file in bounded blocks."""
    _validate_file_size(size)
    remaining = size
    while remaining:
        block = source.read(min(TRANSFER_BLOCK_SIZE, remaining))
        if not block:
            raise IncompleteReadError("Source file ended before its announced size.")
        if len(block) > remaining:
            raise ProtocolError("Source returned more bytes than requested.")
        sock.sendall(block)
        remaining -= len(block)


def receive_file_data(sock: socket.socket, destination: BinaryIO, size: int) -> None:
    """Receive exactly size bytes into a binary file in bounded blocks."""
    _validate_file_size(size)
    remaining = size
    while remaining:
        block = sock.recv(min(TRANSFER_BLOCK_SIZE, remaining))
        if not block:
            raise IncompleteReadError("Connection closed during file transfer.")
        written = destination.write(block)
        if written != len(block):
            raise OSError("Could not write the complete file block.")
        remaining -= len(block)


def _validate_file_size(size: int) -> None:
    if isinstance(size, bool) or not isinstance(size, int):
        raise ProtocolError("File size must be an integer.")
    if size < 0 or size > MAX_FILE_SIZE:
        raise ProtocolError("File size exceeds the permitted limit.")
