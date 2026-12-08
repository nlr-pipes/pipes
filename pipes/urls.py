from django.conf import settings
from django.urls import include, path
from django.contrib import admin

from drf_spectacular.views import SpectacularSwaggerView, SpectacularAPIView

from wagtail.admin import urls as wagtailadmin_urls
from wagtail import urls as wagtail_urls
from wagtail.documents import urls as wagtaildocs_urls

from pipes.health import health_check

apipatterns = [
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="api_docs"),
]

urlpatterns = [
    # Health check (must be first - no auth, no CSRF)
    path("health/", health_check, name="health_check"),
    # Built-in paths
    path("wagtailadmin/", include(wagtailadmin_urls)),
    path("djangoadmin/", admin.site.urls),
    path("documents/", include(wagtaildocs_urls)),
    # Custom paths
    ##
    path("", include("pipes.home.urls")),
    path("", include("pipes.project.urls")),
    path("", include("pipes.access.urls")),
    path("", include("pipes.accounts.urls")),
    ##
    path("", include("pipes.assistant.urls")),
    ##
    path("", include("pipes.catalog.urls")),
    ##
    path("", include("pipes.common.urls")),
    ##
    path("", include("pipes.domain.urls")),
    path("", include("pipes.config.urls")),
    path("", include("pipes.diagram.urls")),
    path("", include("pipes.family.urls")),
    ##
] + apipatterns


if settings.DEBUG:
    from django.conf.urls.static import static
    from django.contrib.staticfiles.urls import staticfiles_urlpatterns
    from debug_toolbar.toolbar import debug_toolbar_urls

    # Serve static and media files from development server
    urlpatterns += staticfiles_urlpatterns()
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

    # Debug toolbar URLs
    urlpatterns += debug_toolbar_urls()


urlpatterns = urlpatterns + [
    path("docs/", include("pipes.docs.urls")),
    # For anything not caught by a more specific rule above, hand over to
    # Wagtail's page serving mechanism. This should be the last pattern in
    # the list:
    path("docs/", include(wagtail_urls)),
    # Alternatively, if you want Wagtail pages to be served from a subpath
    # of your site, rather than the site root:
    #    path('pages/', include(wagtail_urls)),
]
