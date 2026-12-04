"""Download, validate and store catalog logos (ADR 0040)."""

import http.client
import io
import ipaddress
import os
import socket
import ssl
import re
import threading
import xml.etree.ElementTree as ET
import uuid
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.db import transaction

import defusedxml.ElementTree as defused_et
from PIL import Image

from pipes.common.helpers.storage import delete_stored, logo_storage, logo_upload_to  # noqa: F401 (re-exported)
from pipes.domain.models import EntityVersion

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


_SVG_NS = "http://www.w3.org/2000/svg"
_XLINK_NS = "http://www.w3.org/1999/xlink"
_SVG_ELEMENTS = frozenset("""
svg g defs title desc path rect circle ellipse line polyline polygon text tspan textPath
linearGradient radialGradient stop clipPath mask pattern use symbol marker style
filter feGaussianBlur feOffset feBlend feColorMatrix feFlood feComposite feMerge feMergeNode
feDropShadow feMorphology feComponentTransfer feFuncR feFuncG feFuncB feFuncA
""".split())
_MAX_SVG_NODES = 50_000
_CSS_URL = re.compile(r"url\(\s*(['\"]?)\s*([^)'\"]*)\1\s*\)", re.I)


def _safe_css(css):
    """The CSS text with `@import` removed and every url() other than a #fragment dropped;
    None when it holds something scripted."""
    low = css.lower()
    if "expression(" in low or "javascript:" in low or "behavior:" in low or "-moz-binding" in low:
        return None
    css = re.sub(r"@import[^;]*;?", "", css, flags=re.I)
    return _CSS_URL.sub(lambda m: m.group(0) if m.group(2).startswith("#") else "none", css)


def _safe_value(value):
    low = value.lower()
    if "javascript:" in low or "data:" in low or "<" in value:
        return None
    if _CSS_URL.search(value):
        return None if any(not m.group(2).startswith("#") for m in _CSS_URL.finditer(value)) else value
    return value


def sanitize_svg(data):
    """An allowlist rebuild of an SVG: only known drawing elements and attributes survive.
    Scripts, foreign objects, event handlers, external references and entities are dropped
    (defusedxml refuses DTDs and entity tricks). Raises LogoError when it is not a usable SVG."""
    try:
        root = defused_et.fromstring(data, forbid_dtd=True)
    except Exception:
        raise LogoError("The logo is not a valid image.")
    if root.tag != f"{{{_SVG_NS}}}svg":
        raise LogoError("The logo is not a valid image.")
    count = 0

    def clean(el):
        nonlocal count
        count += 1
        if count > _MAX_SVG_NODES:
            raise LogoError("The logo image is too large in pixels.")
        ns, _, local = el.tag[1:].partition("}") if el.tag.startswith("{") else ("", "", el.tag)
        out = ET.Element(f"{{{_SVG_NS}}}{local}")
        for key, value in el.attrib.items():
            kns, _, kname = key[1:].partition("}") if key.startswith("{") else ("", "", key)
            if kns not in ("", _XLINK_NS) and not (kns == "http://www.w3.org/XML/1998/namespace"):
                continue
            if kname.lower().startswith("on") or kname.lower() == "src":
                continue
            if kname == "href":
                if not value.startswith("#"):
                    continue
            elif kname == "style":
                value = _safe_css(value)
                if value is None:
                    continue
            else:
                value = _safe_value(value)
                if value is None:
                    continue
            out.set(f"{{{kns}}}{kname}" if kns else kname, value)
        if local == "style":
            css = _safe_css("".join(el.itertext()))
            out.text = css or ""
        elif local in ("title", "desc", "text", "tspan", "textPath"):
            out.text = el.text
        if local != "style":
            for child in el:
                if not isinstance(child.tag, str) or not child.tag.startswith(f"{{{_SVG_NS}}}"):
                    continue
                if child.tag[len(_SVG_NS) + 2:] in _SVG_ELEMENTS:
                    sub_el = clean(child)
                    sub_el.tail = child.tail if local in ("text", "tspan", "textPath") else None
                    out.append(sub_el)
        return out

    ET.register_namespace("", _SVG_NS)
    ET.register_namespace("xlink", _XLINK_NS)
    cleaned = clean(root)
    body = ET.tostring(cleaned, encoding="unicode")
    return ContentFile(body.encode("utf-8"), name="logo.svg")


def _looks_like_svg(data):
    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith((b"<?xml", b"<svg", b"<!--", b"<!doctype svg")) and b"<svg" in data[:65536].lower()


def validate_logo_bytes(data):
    """Verify the bytes are an SVG (sanitised) or a PNG/JPEG/WebP/GIF within the pixel cap;
    return the file to store (rasters are re-encoded)."""
    if _looks_like_svg(data):
        return sanitize_svg(data)
    try:
        probe = Image.open(io.BytesIO(data))
        fmt = probe.format
        if fmt not in _FORMATS:
            raise LogoError("The logo must be an SVG, PNG, JPEG, WebP or GIF image.")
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
        except ssl.SSLCertVerificationError:
            raise LogoError("The logo site's security certificate could not be verified.")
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


def new_logo_file(post, files):
    """The validated image file from a logo form: an uploaded `logo_file`, else the
    downloaded `logo_url`. Raises LogoError. Never writes anything."""
    upload = files.get('logo_file')
    if upload is not None:
        if upload.size > MAX_LOGO_BYTES:
            raise LogoError('The logo file is larger than 2 MB.')
        return validate_logo_bytes(upload.read())
    url = (post.get('logo_url') or '').strip()
    if not url:
        raise LogoError('Choose an image file or enter a logo URL.')
    result = prepare_logo(url)
    if result.error:
        raise LogoError(f"{result.error} Download the image and use Upload file instead.")
    return result.file


# --- The logo of a catalog master (ADR 0040 §1, §5) ---
# `EntityVersion.metadata["logo_url"]` names the logo and `EntityVersion.logo` holds the image made
# from it; the view that sets a logo writes both together and removing it clears both.


def current_master_logo(entity):
    """The master's stored image (an ImageFieldFile), or None."""
    version = entity.current_version
    return version.logo if version is not None and version.logo else None


def prepare_master_logo(entity):
    """The LogoResult a catalog copy takes from the master: its stored image when it has one,
    else a download of `logo_url` (ADR 0040 §4). Runs before any lock."""
    url = master_logo_url(entity)
    stored = current_master_logo(entity)
    if stored is not None:
        try:
            with stored.open('rb') as handle:
                return LogoResult(url, file=ContentFile(handle.read(), name=os.path.basename(stored.name)))
        except OSError:
            pass  # the file is gone: fall back to the URL
    return prepare_logo(url)


def set_master_logo(entity, user, file, url=None, build_url=None):
    """Store `file` on the current version and write its address into `logo_url`.

    `url` is the address the image was downloaded from; for an upload it is None and `build_url`
    maps the stored file's `.url` to its absolute hosted address. The version is edited in place:
    no new `EntityVersion`."""
    with transaction.atomic():
        version = (EntityVersion.objects.select_for_update()
                   .filter(entity=entity, is_current=True).first())
        old_name = version.logo.name if version.logo else ''
        version.logo.save(file.name or 'logo.png', file, save=False)
        address = url if url is not None else build_url(version.logo.url)
        version.metadata = {**(version.metadata or {}), 'logo_url': address}
        version.updated_by = user
        version.save()
        if old_name and old_name != version.logo.name:
            delete_stored(old_name)
    return version


def remove_master_logo(entity, user):
    """Delete the stored image and clear `logo_url`. False when it had neither."""
    with transaction.atomic():
        version = (EntityVersion.objects.select_for_update()
                   .filter(entity=entity, is_current=True).first())
        had_url = bool((version.metadata or {}).get('logo_url'))
        if not version.logo and not had_url:
            return False
        name = version.logo.name if version.logo else ''
        version.logo = None
        version.metadata = {k: v for k, v in (version.metadata or {}).items() if k != 'logo_url'}
        version.updated_by = user
        version.save()
        delete_stored(name)
    return True
