import re

from django.http import FileResponse, Http404
from django.views import View

from pipes.common.helpers.storage import logo_storage

# Only names the app itself generates (`logo_upload_to`): <model>/<pk or new>/<32 hex>.<ext>.
NAME_PATTERN = re.compile(
    r'^(catalog|cataloggroup|catalogitem|entityversion)/(\d+|new)/[0-9a-f]{32}\.(png|jpg|webp|gif|svg)$')

CONTENT_TYPES = {
    'png': 'image/png',
    'jpg': 'image/jpeg',
    'webp': 'image/webp',
    'gif': 'image/gif',
    'svg': 'image/svg+xml',
}


class LogoFileView(View):
    """Serves a stored logo from the `catalog_logos` storage (a private S3 bucket in production).

    No login: an anonymous visitor of a public catalog sees logos. The unguessable file name is the
    only access check, as with a public bucket; names outside the generated pattern are a 404.
    Each upload has its own name, so a file never changes and browsers may cache it for good."""

    http_method_names = ['get', 'head']

    def get(self, request, name, *args, **kwargs):
        if not NAME_PATTERN.match(name):
            raise Http404
        try:
            handle = logo_storage().open(name, 'rb')
        except FileNotFoundError:
            raise Http404
        extension = name.rsplit('.', 1)[1]
        response = FileResponse(handle, content_type=CONTENT_TYPES[extension])
        response['Cache-Control'] = 'public, max-age=31536000, immutable'
        response['X-Content-Type-Options'] = 'nosniff'
        if extension == 'svg':
            # An SVG opened on its own address must never run script.
            response['Content-Security-Policy'] = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
        return response
