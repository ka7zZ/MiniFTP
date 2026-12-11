import io
import struct
import unittest

from protocolo import (
    MAX_CONTROL_SIZE,
    MAX_FILE_SIZE,
    IncompleteReadError,
    ProtocolError,
    encode_control,
    receive_file_data,
    recv_control,
    send_control,
    send_file_data,
)


class MemorySocket:
    def __init__(self, incoming=b"", chunk_size=3):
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


class ProtocolTests(unittest.TestCase):
    def test_control_frames_survive_fragmented_reads_and_consecutive_messages(self):
        first = {"version": 1, "op": "LIST"}
        second = {"version": 1, "op": "GET", "name": "archivo con espacios.txt"}
        sock = MemorySocket(encode_control(first) + encode_control(second), chunk_size=1)

        self.assertEqual(recv_control(sock), first)
        self.assertEqual(recv_control(sock), second)
        self.assertIsNone(recv_control(sock))

    def test_control_rejects_oversized_and_truncated_frames(self):
        oversized = MemorySocket(struct.pack("!I", MAX_CONTROL_SIZE + 1))
        with self.assertRaises(ProtocolError):
            recv_control(oversized)

        truncated = MemorySocket(struct.pack("!I", 5) + b"{}")
        with self.assertRaises(IncompleteReadError):
            recv_control(truncated)

    def test_control_rejects_non_object_json(self):
        payload = b"[]"
        sock = MemorySocket(struct.pack("!I", len(payload)) + payload)
        with self.assertRaises(ProtocolError):
            recv_control(sock)

    def test_binary_transfer_is_exact_and_handles_empty_files(self):
        payload = bytes([0, 1, 2, 65, 66, 255])
        sock = MemorySocket(payload, chunk_size=2)
        destination = io.BytesIO()
        receive_file_data(sock, destination, len(payload))
        self.assertEqual(destination.getvalue(), payload)

        empty_socket = MemorySocket()
        empty_file = io.BytesIO()
        receive_file_data(empty_socket, empty_file, 0)
        self.assertEqual(empty_file.getvalue(), b"")

    def test_incomplete_binary_transfer_is_reported(self):
        sock = MemorySocket(b"\x00\x01", chunk_size=1)
        with self.assertRaises(IncompleteReadError):
            receive_file_data(sock, io.BytesIO(), 3)

    def test_file_sender_uses_only_announced_bytes(self):
        sock = MemorySocket()
        send_file_data(sock, io.BytesIO(b"abcdef"), 3)
        self.assertEqual(bytes(sock.outgoing), b"abc")
        with self.assertRaises(ProtocolError):
            send_file_data(sock, io.BytesIO(), MAX_FILE_SIZE + 1)

    def test_send_control_uses_the_declared_frame_format(self):
        sock = MemorySocket()
        message = {"version": 1, "op": "LIST"}
        send_control(sock, message)
        self.assertEqual(bytes(sock.outgoing), encode_control(message))


if __name__ == "__main__":
    unittest.main()
