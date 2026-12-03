"""Download, validate and store catalog logos (ADR 0040)."""

import http.client
import io
import ipaddress
import socket
import threading
import uuid
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.db import transaction

from PIL import Image

MAX_LOGO_BYTES = 2 * 1024 * 1024
MAX_LOGO_PIXELS = 16_000_000
MAX_REDIRECTS = 3
FETCH_TIMEOUT = 5
FETCH_DEADLINE = 15
_CHUNK = 64 * 1024

_FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "GIF": "gif"}


class LogoError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def validate_logo_bytes(data):
    """Verify the bytes are a PNG/JPEG/WebP/GIF within the pixel cap; return a re-encoded file."""
    try:
        probe = Image.open(io.BytesIO(data))
        fmt = probe.format
        if fmt not in _FORMATS:
            raise LogoError("The logo must be a PNG, JPEG, WebP or GIF image.")
        width, height = probe.size
        if width * height > MAX_LOGO_PIXELS:
            raise LogoError("The logo image is too large in pixels.")
        probe.verify()
        img = Image.open(io.BytesIO(data))
        img.load()
    except LogoError:
        raise
    except Exception:
        raise LogoError("The logo is not a valid image.")
    out = io.BytesIO()
    try:
        if fmt == "JPEG":
            img.convert("RGB").save(out, "JPEG")
        else:
            img.save(out, fmt)
    except Exception:
        raise LogoError("The logo could not be processed.")
    return ContentFile(out.getvalue(), name=f"logo.{_FORMATS[fmt]}")


def is_public_address(ip):
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return addr.is_global and not addr.is_multicast


def _check_host(host, port):
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except ValueError:
        raise LogoError("The logo URL is not valid.")
    except OSError:
        raise LogoError("The logo address could not be resolved.")
    if not infos:
        raise LogoError("The logo address could not be resolved.")
    for info in infos:
        if not is_public_address(info[4][0]):
            raise LogoError("The logo address is not a public address.")


class _Deadline:
    """Shuts down a connection's socket once `seconds` have passed.

    `FETCH_TIMEOUT` limits each socket operation only; a host that trickles bytes would
    otherwise hold the request open for as long as it likes. The blocked read then fails
    (or ends early) and `expired` tells the caller why.
    """

    def __init__(self, conn, seconds):
        self._conn = conn
        self.expired = False
        self._timer = threading.Timer(seconds, self._expire)
        self._timer.daemon = True
        self._timer.start()

    def _expire(self):
        self.expired = True
        sock = self._conn.sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def cancel(self):
        self._timer.cancel()


_TOO_SLOW = "The logo download took too long."


def _http_get(url):
    """The only network call. Checks scheme and address on every hop."""
    for _ in range(MAX_REDIRECTS + 1):
        try:
            parts = urlsplit(url)
            hostname = parts.hostname
            port = parts.port
        except ValueError:
            raise LogoError("The logo URL is not valid.")
        if parts.scheme not in ("http", "https") or not hostname:
            raise LogoError("The logo URL must start with http:// or https://.")
        port = port or (443 if parts.scheme == "https" else 80)
        _check_host(parts.hostname, port)
        cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        conn = None
        deadline = None
        try:
            conn = cls(parts.hostname, port, timeout=FETCH_TIMEOUT)
            # One total deadline per hop, on top of the per-operation timeout.
            deadline = _Deadline(conn, FETCH_DEADLINE)
            path = parts.path or "/"
            if parts.query:
                path += "?" + parts.query
            conn.request("GET", path, headers={"User-Agent": "PIPES-logo-fetch", "Accept": "image/*"})
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308):
                location = resp.getheader("Location")
                if not location:
                    raise LogoError("The logo address redirected without a target.")
                url = urljoin(url, location)
                continue
            if resp.status != 200:
                raise LogoError("The logo could not be downloaded.")
            buf = bytearray()
            while True:
                chunk = resp.read(_CHUNK)
                if deadline.expired:
                    raise LogoError(_TOO_SLOW)
                if not chunk:
                    break
                buf.extend(chunk)
                if len(buf) > MAX_LOGO_BYTES:
                    raise LogoError("The logo file is larger than 2 MB.")
            return bytes(buf)
        except LogoError:
            raise
        except http.client.InvalidURL:
            raise LogoError("The logo URL is not valid.")
        except (OSError, http.client.HTTPException):
            # Before ValueError: ssl.SSLCertVerificationError is both an OSError and a ValueError.
            if deadline is not None and deadline.expired:
                raise LogoError(_TOO_SLOW)
            raise LogoError("The logo could not be downloaded.")
        except ValueError:
            # e.g. UnicodeEncodeError from a non-ASCII path, or urljoin on a bad Location
            raise LogoError("The logo URL is not valid.")
        finally:
            if deadline is not None:
                deadline.cancel()
            if conn is not None:
                conn.close()
    raise LogoError("The logo address redirected too many times.")


def fetch_logo(url):
    data = _http_get(url)
    if len(data) > MAX_LOGO_BYTES:
        raise LogoError("The logo file is larger than 2 MB.")
    return validate_logo_bytes(data)


@dataclass
class LogoResult:
    url: str
    file: ContentFile | None = None
    error: str | None = None


def prepare_logo(url):
    url = (url or "").strip()
    if not url:
        return LogoResult("")
    try:
        return LogoResult(url, file=fetch_logo(url))
    except LogoError as exc:
        return LogoResult(url, error=exc.message)


def trimmed_logo_url(metadata):
    """The metadata's `logo_url`, trimmed; '' when absent or not a string."""
    value = (metadata or {}).get("logo_url")
    return value.strip() if isinstance(value, str) else ""


def master_logo_url(entity):
    """The trimmed `logo_url` of a master's current version ('' without one)."""
    version = entity.current_version
    return trimmed_logo_url(version.metadata if version else None)


def prepare_logo_if_changed(old_metadata, new_metadata):
    if trimmed_logo_url(old_metadata) == trimmed_logo_url(new_metadata):
        return None
    return prepare_logo(trimmed_logo_url(new_metadata))


def logo_storage():
    return storages["catalog_logos"]


def logo_upload_to(instance, filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "png"
    pk = instance.pk if getattr(instance, "pk", None) else "new"
    return f"{instance._meta.model_name}/{pk}/{uuid.uuid4().hex}.{ext}"


def delete_stored(name):
    if not name:
        return
    transaction.on_commit(lambda: logo_storage().delete(name))
