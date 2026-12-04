import http.client
import io
import socket
import ssl
import threading
import time
from unittest import mock

from django.test import SimpleTestCase

from PIL import Image

from pipes.catalog.helpers import logo
from pipes.catalog.helpers.logo import (
    LogoError,
    LogoResult,
    is_public_address,
    prepare_logo,
    prepare_logo_if_changed,
    validate_logo_bytes,
)


def _img(fmt="PNG", size=(10, 10)):
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 10, 10)).save(buf, fmt)
    return buf.getvalue()


class ValidateTests(SimpleTestCase):
    def test_validate_png_returns_png_file(self):
        self.assertTrue(validate_logo_bytes(_img()).name.endswith(".png"))

    def test_validate_accepts_svg_and_stores_it_as_svg(self):
        f = validate_logo_bytes(b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 4"><rect width="4" height="4"/></svg>')
        self.assertEqual(f.name, 'logo.svg')
        self.assertIn(b'<rect', f.read())

    def test_svg_with_xml_prolog_and_comment_is_accepted(self):
        f = validate_logo_bytes(b'<?xml version="1.0"?><!-- c --><svg xmlns="http://www.w3.org/2000/svg"><circle r="1"/></svg>')
        self.assertIn(b'<circle', f.read())

    def test_svg_is_sanitised(self):
        evil = (b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" onload="a()">'
                b'<script>alert(1)</script><foreignObject><div>x</div></foreignObject>'
                b'<a xlink:href="javascript:alert(1)"><rect id="gone" onclick="x()"/></a>'
                b'<use xlink:href="http://evil/a.svg#x"/>'
                b'<rect id="kept" fill="url(http://evil/x)" style="fill:url(http://e/a)"/>'
                b'<image href="http://evil/p.png"/>'
                b'<style>@import url(http://e/x.css); .a{fill:url(#g)}</style></svg>')
        out = validate_logo_bytes(evil).read().decode()
        for bad in ('script', 'foreignObject', 'onload', 'onclick', 'javascript', 'evil', '@import',
                    'http://e', '<image', '<a '):
            self.assertNotIn(bad, out)
        self.assertIn('url(#g)', out)

    def test_svg_with_doctype_or_entities_is_refused(self):
        with self.assertRaises(LogoError):
            validate_logo_bytes(b'<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>')

    def test_broken_or_non_svg_xml_is_refused(self):
        for bad in (b'<svg xmlns="http://www.w3.org/2000/svg"', b'<html><svg></svg></html>',
                    b'<svg><rect/></svg>'):
            with self.assertRaises(LogoError):
                validate_logo_bytes(bad)

    def test_validate_rejects_html(self):
        with self.assertRaises(LogoError):
            validate_logo_bytes(b"<html><body>hi</body></html>")

    def test_validate_rejects_over_pixel_cap(self):
        with mock.patch.object(logo, "MAX_LOGO_PIXELS", 50):
            with self.assertRaises(LogoError):
                validate_logo_bytes(_img())

    def test_gif_is_reencoded(self):
        data = _img("GIF") + b"<script>alert(1)</script>"
        out = validate_logo_bytes(data)
        self.assertTrue(out.name.endswith(".gif"))
        content = out.read()
        self.assertNotEqual(content, data)
        Image.open(io.BytesIO(content)).verify()


class AddressTests(SimpleTestCase):
    def test_is_public_address(self):
        for ip in [
            "127.0.0.1",
            "10.0.0.5",
            "192.168.1.1",
            "169.254.169.254",
            "::1",
            "fe80::1",
            "::ffff:127.0.0.1",
            "0.0.0.0",
            "224.0.0.1",
        ]:
            self.assertFalse(is_public_address(ip), ip)
        self.assertTrue(is_public_address("8.8.8.8"))


def _gai(ip):
    return lambda *a, **k: [(2, 1, 6, "", (ip, 80))]


class FetchTests(SimpleTestCase):
    def test_fetch_refuses_file_and_ftp_scheme(self):
        for u in ["file:///etc/passwd", "ftp://example.com/a.png"]:
            with self.assertRaises(LogoError):
                logo.fetch_logo(u)

    def test_http_get_refuses_private_resolved_address(self):
        with mock.patch("socket.getaddrinfo", _gai("10.0.0.5")), mock.patch(
            "socket.create_connection"
        ) as conn, mock.patch("http.client.HTTPConnection.connect") as c2:
            with self.assertRaises(LogoError):
                logo._http_get("http://example.com/a.png")
            conn.assert_not_called()
            c2.assert_not_called()

    def test_http_get_refuses_redirect_to_private(self):
        def gai(host, *a, **k):
            return [(2, 1, 6, "", ("8.8.8.8" if host == "good.example" else "169.254.169.254", 80))]

        redirect = mock.Mock()
        redirect.status = 302
        redirect.getheader = lambda name, default=None: (
            "http://evil.example/x" if name.lower() == "location" else default
        )
        redirect.headers = {"Location": "http://evil.example/x"}
        redirect.read = lambda *a: b""
        with mock.patch("socket.getaddrinfo", gai), mock.patch(
            "http.client.HTTPConnection.connect"
        ), mock.patch("http.client.HTTPConnection.request"), mock.patch(
            "http.client.HTTPConnection.getresponse", return_value=redirect
        ):
            with self.assertRaises(LogoError):
                logo._http_get("http://good.example/a.png")

    def test_fetch_refuses_over_size(self):
        with mock.patch.object(logo, "_http_get", return_value=b"x" * (logo.MAX_LOGO_BYTES + 1)):
            with self.assertRaises(LogoError):
                logo.fetch_logo("http://example.com/a.png")

    def test_http_get_reads_in_chunks_and_caps(self):
        resp = mock.Mock()
        resp.status = 200
        resp.headers = {}
        resp.getheader = lambda name, default=None: default
        reads = []

        def read(n=-1):
            reads.append(n)
            return b"x" * n

        resp.read = read
        with mock.patch("socket.getaddrinfo", _gai("8.8.8.8")), mock.patch(
            "http.client.HTTPConnection.connect"
        ), mock.patch("http.client.HTTPConnection.request"), mock.patch(
            "http.client.HTTPConnection.getresponse", return_value=resp
        ):
            with self.assertRaises(LogoError):
                logo._http_get("http://example.com/a.png")
        self.assertTrue(all(n > 0 for n in reads))
        self.assertLessEqual(sum(reads), logo.MAX_LOGO_BYTES + 65536)


    def test_http_get_refuses_mixed_public_and_private_resolution(self):
        def gai(*a, **k):
            return [(2, 1, 6, "", ("8.8.8.8", 80)), (2, 1, 6, "", ("10.0.0.5", 80))]

        with mock.patch("socket.getaddrinfo", gai), mock.patch(
            "http.client.HTTPConnection.connect"
        ) as connect:
            with self.assertRaises(LogoError) as cm:
                logo._http_get("http://example.com/a.png")
        self.assertEqual(cm.exception.message, "The logo address is not a public address.")
        connect.assert_not_called()

    def test_http_get_refuses_too_many_redirects(self):
        redirect = mock.Mock()
        redirect.status = 302
        redirect.getheader = lambda name, default=None: (
            "http://good.example/next" if name.lower() == "location" else default
        )
        with mock.patch("socket.getaddrinfo", _gai("8.8.8.8")), mock.patch(
            "http.client.HTTPConnection.connect"
        ), mock.patch("http.client.HTTPConnection.request") as request, mock.patch(
            "http.client.HTTPConnection.getresponse", return_value=redirect
        ):
            with self.assertRaises(LogoError) as cm:
                logo._http_get("http://good.example/a.png")
        self.assertEqual(cm.exception.message, "The logo address redirected too many times.")
        self.assertEqual(request.call_count, logo.MAX_REDIRECTS + 1)

    def test_ssl_certificate_error_is_a_download_failure(self):
        with mock.patch("socket.getaddrinfo", _gai("8.8.8.8")), mock.patch(
            "http.client.HTTPSConnection.connect",
            side_effect=ssl.SSLCertVerificationError(1, "certificate verify failed"),
        ):
            with self.assertRaises(LogoError) as cm:
                logo._http_get("https://example.com/a.png")
        self.assertEqual(cm.exception.message, "The logo site's security certificate could not be verified.")

    def test_invalid_url_from_connection_is_not_valid(self):
        with mock.patch("socket.getaddrinfo", _gai("8.8.8.8")), mock.patch(
            "http.client.HTTPConnection.__init__", side_effect=http.client.InvalidURL("bad")
        ):
            with self.assertRaises(LogoError) as cm:
                logo._http_get("http://example.com/a.png")
        self.assertEqual(cm.exception.message, "The logo URL is not valid.")


def _live_timers():
    for t in threading.enumerate():
        if isinstance(t, threading.Timer):
            t.join(1)
    return [t for t in threading.enumerate() if isinstance(t, threading.Timer) and t.is_alive()]


class DeadlineTests(SimpleTestCase):
    """A local socket pair stands in for the remote host; no real network."""

    def setUp(self):
        self.client_sock, self.server_sock = socket.socketpair()
        self.stop = threading.Event()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        self.stop.set()
        for s in (self.client_sock, self.server_sock):
            try:
                s.close()
            except OSError:
                pass

    def _connect(self):
        client_sock = self.client_sock

        def connect(conn):
            client_sock.settimeout(conn.timeout)
            conn.sock = client_sock

        return mock.patch.object(http.client.HTTPConnection, "connect", connect)

    def _serve(self, body_interval=None, body=b""):
        server = self.server_sock

        def run():
            try:
                server.recv(65536)  # the request
                if body_interval is None:
                    server.sendall(
                        b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body
                    )
                    return
                server.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2000000\r\n\r\n")
                while not self.stop.wait(body_interval):
                    server.sendall(b"x")
            except OSError:
                pass

        t = threading.Thread(target=run, daemon=True)
        t.start()
        self.addCleanup(t.join, 2)

    def test_trickling_host_is_cut_off_at_the_deadline(self):
        self._serve(body_interval=0.05)
        started = time.monotonic()
        with mock.patch("socket.getaddrinfo", _gai("8.8.8.8")), self._connect(), mock.patch.object(
            logo, "FETCH_DEADLINE", 0.3
        ):
            with self.assertRaises(LogoError) as cm:
                logo._http_get("http://example.com/a.png")
        elapsed = time.monotonic() - started
        self.assertEqual(cm.exception.message, "The logo download took too long.")
        self.assertLess(elapsed, 3)
        self.assertEqual(_live_timers(), [])

    def test_silent_host_is_cut_off_at_the_deadline(self):
        self._serve(body_interval=60)
        started = time.monotonic()
        with mock.patch("socket.getaddrinfo", _gai("8.8.8.8")), self._connect(), mock.patch.object(
            logo, "FETCH_DEADLINE", 0.3
        ):
            with self.assertRaises(LogoError) as cm:
                logo._http_get("http://example.com/a.png")
        self.assertEqual(cm.exception.message, "The logo download took too long.")
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual(_live_timers(), [])

    def test_fast_download_cancels_the_timer(self):
        self._serve(body=b"hello")
        with mock.patch("socket.getaddrinfo", _gai("8.8.8.8")), self._connect():
            self.assertEqual(logo._http_get("http://example.com/a.png"), b"hello")
        self.assertEqual(_live_timers(), [])


class MalformedUrlTests(SimpleTestCase):
    URLS = [
        "http://x.com:abc/",
        "http://x.com:99999/",
        "http://" + "a" * 64 + ".com/",
        "http://a..b/",
        "http://[::1/",
    ]

    def test_fetch_logo_raises_logo_error(self):
        for u in self.URLS:
            with self.subTest(u=u), self.assertRaises(LogoError):
                logo.fetch_logo(u)

    def test_prepare_logo_captures_error(self):
        for u in self.URLS:
            with self.subTest(u=u):
                r = prepare_logo(u)
                self.assertTrue(r.error)
                self.assertIsNone(r.file)


class ValueErrorMappingTests(SimpleTestCase):
    def _patched(self, getresponse=None):
        stack = [
            mock.patch("socket.getaddrinfo", _gai("8.8.8.8")),
            mock.patch("socket.create_connection", side_effect=AssertionError("no network")),
            mock.patch("http.client.HTTPConnection.connect"),
        ]
        if getresponse is not None:
            stack.append(mock.patch("http.client.HTTPConnection.request"))
            stack.append(mock.patch("http.client.HTTPConnection.getresponse", return_value=getresponse))
        return stack

    def _run(self, stack, fn):
        from contextlib import ExitStack

        with ExitStack() as es:
            for p in stack:
                es.enter_context(p)
            return fn()

    def test_non_ascii_path_fetch_logo_raises_logo_error(self):
        with self.assertRaises(LogoError) as cm:
            self._run(self._patched(), lambda: logo.fetch_logo("http://example.com/logo_\u00e9.png"))
        self.assertEqual(cm.exception.message, "The logo URL is not valid.")

    def test_non_ascii_path_prepare_logo_captures_error(self):
        r = self._run(self._patched(), lambda: prepare_logo("http://example.com/logo_\u00e9.png"))
        self.assertEqual(r.error, "The logo URL is not valid.")
        self.assertIsNone(r.file)

    def test_malformed_redirect_location_raises_logo_error(self):
        redirect = mock.Mock()
        redirect.status = 302
        redirect.getheader = lambda name, default=None: "http://[::1/x" if name.lower() == "location" else default
        with self.assertRaises(LogoError) as cm:
            self._run(self._patched(redirect), lambda: logo._http_get("http://good.example/a.png"))
        self.assertEqual(cm.exception.message, "The logo URL is not valid.")


class PrepareTests(SimpleTestCase):
    def test_prepare_logo_blank_is_cleared(self):
        self.assertEqual(prepare_logo(""), LogoResult("", None, None))
        self.assertEqual(prepare_logo(None), LogoResult("", None, None))

    def test_prepare_logo_error_is_captured(self):
        with mock.patch.object(logo, "fetch_logo", side_effect=LogoError("bad")):
            r = prepare_logo("http://example.com/a.png")
        self.assertEqual(r.error, "bad")
        self.assertIsNone(r.file)

    def test_prepare_if_changed_none_when_equal(self):
        self.assertIsNone(
            prepare_logo_if_changed({"logo_url": " http://a/b.png "}, {"logo_url": "http://a/b.png"})
        )
        self.assertIsNone(prepare_logo_if_changed(None, {}))

    def test_prepare_if_changed_fetches_when_different(self):
        f = validate_logo_bytes(_img())
        with mock.patch.object(logo, "fetch_logo", return_value=f):
            r = prepare_logo_if_changed({"logo_url": "http://a/1.png"}, {"logo_url": "http://a/2.png"})
        self.assertEqual(r.url, "http://a/2.png")
        self.assertIs(r.file, f)
