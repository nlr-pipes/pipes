from django.conf import settings
from django.urls import include, path
from django.contrib import admin

from drf_spectacular.views import SpectacularRedocView, SpectacularAPIView

from wagtail.admin import urls as wagtailadmin_urls
from wagtail import urls as wagtail_urls
from wagtail.documents import urls as wagtaildocs_urls

apipatterns = [
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularRedocView.as_view(url_name="schema"), name="api_docs"),
]

urlpatterns = [
    # Built-in paths
    path("wagtailadmin/", include(wagtailadmin_urls)),
    path("djangoadmin/", admin.site.urls),
    path("documents/", include(wagtaildocs_urls)),
    # Custom paths
    ##
    path("", include("pipes.home.urls")),
    path("", include("pipes.workspace.urls")),
    path("", include("pipes.access.urls")),
    path("", include("pipes.account.urls")),
    ##
    path("", include("pipes.catalog.urls")),
    path("", include("pipes.catalogdataset.urls")),
    path("", include("pipes.catalogmodel.urls")),
    path("", include("pipes.catalogproject.urls")),
    ##
    path("", include("pipes.configloader.urls")),
    path("", include("pipes.diagrambuilder.urls")),
    ##
    path("", include("pipes.cosimulation.urls")),
    path("", include("pipes.cosimulationrun.urls")),
    ##
    path("", include("pipes.project.urls")),
    path("", include("pipes.phase.urls")),
    path("", include("pipes.model.urls")),
    path("", include("pipes.modelrun.urls")),
    path("", include("pipes.handoff.urls")),
    path("", include("pipes.dataset.urls")),
    path("", include("pipes.task.urls")),
    path("", include("pipes.team.urls")),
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
    # For anything not caught by a more specific rule above, hand over to
    # Wagtail's page serving mechanism. This should be the last pattern in
    # the list:
    path("documentation/", include(wagtail_urls)),
    # Alternatively, if you want Wagtail pages to be served from a subpath
    # of your site, rather than the site root:
    #    path('pages/', include(wagtail_urls)),
]
