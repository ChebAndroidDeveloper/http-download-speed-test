import argparse
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import threading
import unittest

import speedtest


def start_server(handler_cls):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


class SpeedtestTests(unittest.TestCase):
    def test_http_url_validation(self):
        parsed = speedtest.http_url("https://example.com:8443/file.bin?x=1")
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.hostname, "example.com")
        self.assertEqual(parsed.port, 8443)

        for bad in ("ftp://example.com/a", "example.com/a", "http:///a", "http://example.com:0/a"):
            with self.assertRaises(argparse.ArgumentTypeError):
                speedtest.http_url(bad)

    def test_successful_series_returns_zero(self):
        payload = b"A" * 4096

        class OkHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format, *args):
                pass

        server, thread = start_server(OkHandler)
        try:
            url = f"http://127.0.0.1:{server.server_port}/blob"
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = speedtest.main(["--count", "3", "--timeout", "5", url])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual(code, 0)
        self.assertEqual(stderr.getvalue(), "")
        out = stdout.getvalue()
        self.assertIn("Успешных запросов: 3/3", out)
        self.assertIn(f"Общий объём скачанных данных: {len(payload) * 3} байт", out)

    def test_non_200_status_fails_with_exit_code_one(self):
        class ErrorHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, format, *args):
                pass

        server, thread = start_server(ErrorHandler)
        try:
            url = f"http://127.0.0.1:{server.server_port}/fail"
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = speedtest.main(["--count", "2", url])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual(code, 1)
        self.assertIn("HTTP 500", stderr.getvalue())
        self.assertIn("Успешных запросов: 0/2", stdout.getvalue())

    def test_truncated_response_is_detected(self):
        class TruncatedHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "2048")
                self.end_headers()
                self.wfile.write(b"short")
                self.wfile.flush()
                self.close_connection = True

            def log_message(self, format, *args):
                pass

        server, thread = start_server(TruncatedHandler)
        try:
            url = f"http://127.0.0.1:{server.server_port}/cut"
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = speedtest.main(["--count", "1", url])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual(code, 1)
        self.assertTrue(
            "Ответ оборвался" in stderr.getvalue() or "IncompleteRead" in stderr.getvalue(),
            stderr.getvalue(),
        )

    def test_partial_failure_completes_series_and_returns_one(self):
        attempts = {"n": 0}
        payload = b"B" * 1024

        class FlakyHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                attempts["n"] += 1
                if attempts["n"] == 1:
                    self.send_response(503)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format, *args):
                pass

        server, thread = start_server(FlakyHandler)
        try:
            url = f"http://127.0.0.1:{server.server_port}/flaky"
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = speedtest.main(["--count", "3", url])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual(code, 1)
        self.assertIn("HTTP 503", stderr.getvalue())
        out = stdout.getvalue()
        self.assertIn("Успешных запросов: 2/3", out)
        self.assertIn(f"Общий объём скачанных данных: {len(payload) * 2} байт", out)


if __name__ == "__main__":
    unittest.main()
