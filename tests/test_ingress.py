import errno
import http.server
import os
import socket
import threading
import time
import unittest
from unittest import mock

from cos.bin import ingress


class Trickle(http.server.BaseHTTPRequestHandler):
    """A reply a part at a time, each part 0.4 s after the last: no one socket read waits the request's 1 s."""

    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length") or 0))
        for part in (b"HTTP/1.1 200 OK\r\n", b"content-length: 2\r\n", b"\r\n", b"{}"):
            time.sleep(0.4)
            try:
                self.wfile.write(part)
                self.wfile.flush()
            except OSError:
                return

    def log_message(self, *args):
        pass


class Ok(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length") or 0))
        self.send_response(200)
        self.send_header("content-length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


class DeadlineTests(unittest.TestCase):
    def took(self, url):
        start = time.monotonic()
        with self.assertRaisesRegex(ingress.Error, "timed out"):
            ingress.request(url, {}, timeout=1)
        return time.monotonic() - start

    def test_a_reply_sent_a_part_at_a_time_ends_at_the_deadline(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Trickle)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.assertLess(self.took(f"http://127.0.0.1:{server.server_port}/"), 1.5, "1.6 s of parts")

    def test_an_address_whose_family_fails_is_skipped_for_the_next(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ok)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_port
        both = [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", port, 0, 0)),
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
        real = socket.socket

        def no_ipv6(family=socket.AF_INET, *args, **kwargs):
            if family == socket.AF_INET6:
                raise OSError(errno.EAFNOSUPPORT, os.strerror(errno.EAFNOSUPPORT))
            return real(family, *args, **kwargs)

        with mock.patch.object(socket, "getaddrinfo", return_value=both), mock.patch.object(socket, "socket", no_ipv6):
            self.assertEqual(ingress.request(f"http://both.invalid:{port}/", {}, timeout=5), {})

    def test_each_address_a_host_resolves_to_gets_only_what_is_left(self):
        class Stalled(socket.socket):
            def connect(self, address):
                time.sleep(self.gettimeout())
                raise socket.timeout("timed out")

        three = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 9))] * 3
        with mock.patch.object(socket, "getaddrinfo", return_value=three), mock.patch.object(socket, "socket", Stalled):
            self.assertLess(self.took("http://stalled.invalid/"), 1.5, "a full timeout per address is 3 s")


if __name__ == "__main__":
    unittest.main()
