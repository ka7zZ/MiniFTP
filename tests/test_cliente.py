import json
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import cliente
from cliente import DownloadDeclined, download_file, request_listing
from protocolo import IncompleteReadError, PROTOCOL_VERSION


def frame(message):
    payload = json.dumps(message, separators=(",", ":")).encode("utf-8")
    return struct.pack("!I", len(payload)) + payload


class MemorySocket:
    def __init__(self, incoming=b"", chunk_size=5):
        self.incoming = bytearray(incoming)
        self.chunk_size = chunk_size
        self.outgoing = bytearray()
        self.timeout = None

    def recv(self, size):
        if not self.incoming:
            return b""
        count = min(size, self.chunk_size, len(self.incoming))
        result = bytes(self.incoming[:count])
        del self.incoming[:count]
        return result

    def sendall(self, data):
        self.outgoing.extend(data)

    def gettimeout(self):
        return self.timeout

    def settimeout(self, value):
        self.timeout = value


class ClientTests(unittest.TestCase):
    def test_listing_validates_and_preserves_names_with_spaces(self):
        response = {
            "version": PROTOCOL_VERSION,
            "status": "ok",
            "files": [{"name": "archivo con espacios.txt", "size": 8}],
        }
        sock = MemorySocket(frame(response))
        listing = request_listing(sock)
        self.assertEqual(listing[0]["name"], "archivo con espacios.txt")

    def test_download_writes_binary_bytes_and_empty_file(self):
        payload = b"\x00\x01\xffsample"
        response = {
            "version": PROTOCOL_VERSION,
            "status": "ok",
            "name": "binary.bin",
            "size": len(payload),
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            sock = MemorySocket(frame(response) + payload, chunk_size=2)
            destination = download_file(
                sock,
                "binary.bin",
                Path(temporary_directory),
                confirm_overwrite=lambda _path: False,
            )
            self.assertEqual(destination.read_bytes(), payload)
            self.assertEqual(list(Path(temporary_directory).glob("*.part")), [])

            empty_response = {
                "version": PROTOCOL_VERSION,
                "status": "ok",
                "name": "empty.dat",
                "size": 0,
            }
            empty_socket = MemorySocket(frame(empty_response))
            empty_path = download_file(
                empty_socket,
                "empty.dat",
                Path(temporary_directory),
            )
            self.assertEqual(empty_path.read_bytes(), b"")

    def test_incomplete_download_removes_temporary_file(self):
        response = {
            "version": PROTOCOL_VERSION,
            "status": "ok",
            "name": "incomplete.bin",
            "size": 5,
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            sock = MemorySocket(frame(response) + b"\x00\x01", chunk_size=2)
            with self.assertRaises(IncompleteReadError):
                download_file(sock, "incomplete.bin", Path(temporary_directory))
            self.assertFalse((Path(temporary_directory) / "incomplete.bin").exists())
            self.assertEqual(list(Path(temporary_directory).iterdir()), [])

    def test_existing_file_is_never_overwritten_without_confirmation(self):
        response = {
            "version": PROTOCOL_VERSION,
            "status": "ok",
            "name": "existing.txt",
            "size": 4,
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            destination = Path(temporary_directory) / "existing.txt"
            destination.write_bytes(b"old")
            sock = MemorySocket(frame(response) + b"new!")
            with self.assertRaises(DownloadDeclined):
                download_file(
                    sock,
                    "existing.txt",
                    Path(temporary_directory),
                    confirm_overwrite=lambda _path: False,
                )
            self.assertEqual(destination.read_bytes(), b"old")
            self.assertEqual(sock.outgoing, b"")

    def test_existing_file_is_replaced_only_after_positive_confirmation(self):
        payload = b"new"
        response = {
            "version": PROTOCOL_VERSION,
            "status": "ok",
            "name": "existing.txt",
            "size": len(payload),
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            destination = Path(temporary_directory) / "existing.txt"
            destination.write_bytes(b"old")
            sock = MemorySocket(frame(response) + payload)
            result = download_file(
                sock,
                "existing.txt",
                Path(temporary_directory),
                confirm_overwrite=lambda _path: True,
            )
            self.assertEqual(result.read_bytes(), payload)

    def test_client_reports_server_unavailable(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with self.assertRaises(OSError):
            cliente.run_client(port)

    def test_tcp_disconnect_during_download_removes_partial_file(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]

        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            ready_file = root / "server-ready"
            download_directory = root / "downloads"
            server_script = (
                "import json,socket,struct,sys\n"
                "listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)\n"
                "listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)\n"
                "listener.bind(('127.0.0.1',int(sys.argv[1])))\n"
                "listener.listen(1)\n"
                "open(sys.argv[2],'w').close()\n"
                "connection,_=listener.accept()\n"
                "with connection:\n"
                " def read_exact(size):\n"
                "  chunks=[]\n"
                "  while size:\n"
                "   chunk=connection.recv(size)\n"
                "   if not chunk: raise EOFError()\n"
                "   chunks.append(chunk)\n"
                "   size-=len(chunk)\n"
                "  return b''.join(chunks)\n"
                " header=read_exact(4)\n"
                " read_exact(struct.unpack('!I',header)[0])\n"
                " response={'version':1,'status':'ok','name':'partial.bin','size':8}\n"
                " payload=json.dumps(response,separators=(',',':')).encode('utf-8')\n"
                " connection.sendall(struct.pack('!I',len(payload))+payload+b'abc')\n"
                " connection.shutdown(socket.SHUT_WR)\n"
                " while connection.recv(1024): pass\n"
                "listener.close()\n"
            )
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    server_script,
                    str(port),
                    str(ready_file),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                deadline = time.monotonic() + 5
                while not ready_file.exists() and time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail("The temporary TCP server exited before becoming ready.")
                    time.sleep(0.01)
                self.assertTrue(ready_file.exists(), "The temporary TCP server did not start.")

                with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
                    client.settimeout(3)
                    with self.assertRaises(IncompleteReadError):
                        download_file(
                            client,
                            "partial.bin",
                            download_directory=download_directory,
                        )

                self.assertEqual(list(download_directory.iterdir()), [])
            finally:
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
