import io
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

    def test_validate_rejects_svg_text(self):
        with self.assertRaises(LogoError):
            validate_logo_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"></svg>')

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
        for ip in ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "fe80::1"]:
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
