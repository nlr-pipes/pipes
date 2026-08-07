from drf_spectacular.extensions import OpenApiAuthenticationExtension


# Only catalog API endpoints are designed, tested, and ready for external use.
# To re-enable other endpoint groups, add their prefix to this tuple:
_VISIBLE_PREFIXES = (
    '/api/catalog',   # /api/catalog/items/ and /api/catalog/items/<pk>/
    '/api/catalogs',  # /api/catalogs/, /api/catalogs/<pk>/, /api/catalogs/<pk>/items/
)


def exclude_admin_paths(endpoints, **kwargs):
    return [
        (path, path_regex, method, callback)
        for path, path_regex, method, callback in endpoints
        if path.startswith(_VISIBLE_PREFIXES)
    ]


class APIKeyAuthenticationExtension(OpenApiAuthenticationExtension):
    target_class = 'pipes.accounts.auth.APIKeyAuthentication'
    name = 'ApiKeyAuth'

    def get_security_definition(self, auto_schema):
        return {
            'type': 'http',
            'scheme': 'bearer',
            'bearerFormat': 'psk-...',
            'description': 'Paste your API key (psk-...). The Bearer prefix is added automatically.',
        }


def remove_cookie_auth(result, generator, request, public, **kwargs):
    result.get('components', {}).get('securitySchemes', {}).pop('cookieAuth', None)
    for path_data in result.get('paths', {}).values():
        for op in path_data.values():
            if isinstance(op, dict) and 'security' in op:
                op['security'] = [s for s in op['security'] if 'cookieAuth' not in s]
    return result
