import hashlib
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cliente
from protocolo import PROTOCOL_VERSION, recv_control, recv_exact, send_control
from servidor import InvalidFilename, list_available_files, open_sample

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ServerFileTests(unittest.TestCase):
    def test_lists_direct_regular_files_and_opens_binary_samples(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / "plain.txt").write_text("sample", encoding="utf-8")
            (root / "binary.bin").write_bytes(b"\x00\xff")
            (root / "empty.dat").write_bytes(b"")
            (root / "file with spaces.txt").write_text("spaces", encoding="utf-8")
            (root / "folder").mkdir()
            (root / "folder" / "hidden.txt").write_text("not listed", encoding="utf-8")

            listing = list_available_files(root)
            self.assertEqual(
                [item["name"] for item in listing],
                ["binary.bin", "empty.dat", "file with spaces.txt", "plain.txt"],
            )
            binary, size = open_sample("binary.bin", root)
            with binary:
                self.assertEqual(size, 2)
                self.assertEqual(binary.read(), b"\x00\xff")

            empty, size = open_sample("empty.dat", root)
            with empty:
                self.assertEqual(size, 0)
                self.assertEqual(empty.read(), b"")

    def test_rejects_traversal_and_unlisted_files(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / "allowed.txt").write_text("allowed", encoding="utf-8")
            with self.assertRaises(InvalidFilename):
                open_sample("../outside.txt", root)
            with self.assertRaises(FileNotFoundError):
                open_sample("outside.txt", root)

    def test_excludes_symlinks_that_point_outside_the_sample_directory(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            root = base / "samples"
            root.mkdir()
            outside = base / "outside.txt"
            outside.write_text("outside", encoding="utf-8")
            link = root / "linked.txt"
            try:
                os.symlink(str(outside), str(link))
            except (OSError, NotImplementedError):
                self.skipTest("Creating symlinks is not permitted in this environment.")

            self.assertEqual(list_available_files(root), [])
            with self.assertRaises(FileNotFoundError):
                open_sample("linked.txt", root)


class ServerSocketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            cls.port = probe.getsockname()[1]

        cls.process = subprocess.Popen(
            [
                sys.executable,
                "-u",
                str(PROJECT_ROOT / "servidor.py"),
                "--port",
                str(cls.port),
            ],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 5
        while time.time() < deadline:
            if cls.process.poll() is not None:
                raise RuntimeError("The MiniFTP server exited during startup.")
            try:
                with socket.create_connection(("127.0.0.1", cls.port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        else:
            cls.process.terminate()
            cls.process.wait(timeout=3)
            raise RuntimeError("The MiniFTP server did not start in time.")

    @classmethod
    def tearDownClass(cls):
        if cls.process.poll() is None:
            cls.process.terminate()
            cls.process.wait(timeout=3)

    def test_list_get_binary_empty_and_reject_bad_filename(self):
        with socket.create_connection(("127.0.0.1", self.port), timeout=3) as client:
            client.settimeout(3)
            send_control(client, {"version": PROTOCOL_VERSION, "op": "LIST"})
            listing = recv_control(client)
            self.assertEqual(listing["status"], "ok")
            names = {entry["name"] for entry in listing["files"]}
            self.assertIn("nota.txt", names)
            self.assertIn("ejemplo.bin", names)
            self.assertIn("vacio.txt", names)
            self.assertIn("archivo con espacios.txt", names)

            send_control(
                client,
                {"version": PROTOCOL_VERSION, "op": "GET", "name": "ejemplo.bin"},
            )
            metadata = recv_control(client)
            self.assertEqual(metadata["status"], "ok")
            data = recv_exact(client, metadata["size"])
            self.assertEqual(data, (PROJECT_ROOT / "servidor_archivos" / "ejemplo.bin").read_bytes())

            send_control(
                client,
                {"version": PROTOCOL_VERSION, "op": "GET", "name": "vacio.txt"},
            )
            empty_metadata = recv_control(client)
            self.assertEqual(empty_metadata["size"], 0)
            self.assertEqual(recv_exact(client, 0), b"")

            send_control(
                client,
                {"version": PROTOCOL_VERSION, "op": "GET", "name": "../README.md"},
            )
            error = recv_control(client)
            self.assertEqual(error["status"], "error")
            self.assertEqual(error["code"], "INVALID_NAME")

    def test_interactive_client_lists_downloads_and_exits(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            download_directory = Path(temporary_directory)
            with patch.object(cliente, "DOWNLOAD_DIRECTORY", download_directory):
                with patch("builtins.input", side_effect=["2", "q"]):
                    cliente.run_client(self.port)

            downloaded = download_directory / "ejemplo.bin"
            self.assertEqual(
                downloaded.read_bytes(),
                (PROJECT_ROOT / "servidor_archivos" / "ejemplo.bin").read_bytes(),
            )

    def test_client_downloads_every_sample_with_matching_sha256(self):
        names = [
            "nota.txt",
            "ejemplo.bin",
            "vacio.txt",
            "archivo con espacios.txt",
        ]
        with tempfile.TemporaryDirectory() as temporary_directory:
            download_directory = Path(temporary_directory)
            with socket.create_connection(("127.0.0.1", self.port), timeout=3) as client:
                client.settimeout(3)
                listing = cliente.request_listing(client)
                self.assertEqual({entry["name"] for entry in listing}, set(names))

                for name in names:
                    with self.subTest(name=name):
                        destination = cliente.download_file(
                            client,
                            name,
                            download_directory=download_directory,
                        )
                        source = PROJECT_ROOT / "servidor_archivos" / name
                        expected_hash = hashlib.sha256(source.read_bytes()).hexdigest()
                        actual_hash = hashlib.sha256(destination.read_bytes()).hexdigest()
                        self.assertEqual(actual_hash, expected_hash)

    def test_missing_file_returns_not_found(self):
        with socket.create_connection(("127.0.0.1", self.port), timeout=3) as client:
            client.settimeout(3)
            send_control(
                client,
                {
                    "version": PROTOCOL_VERSION,
                    "op": "GET",
                    "name": "not-present.txt",
                },
            )
            response = recv_control(client)
            self.assertEqual(response["status"], "error")
            self.assertEqual(response["code"], "NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
