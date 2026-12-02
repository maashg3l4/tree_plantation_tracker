from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import TemplateView
from django.views.decorators.cache import never_cache
from django.contrib.sitemaps.views import sitemap

from trees.seo_views import robots_txt
from trees.sitemaps import (
    PublicBatchesSitemap,
    PublicFarmsSitemap,
    PublicPagesSitemap,
    PublicProfilesSitemap,
    PublicTreesSitemap,
)


sitemaps = {
    "pages": PublicPagesSitemap,
    "trees": PublicTreesSitemap,
    "profiles": PublicProfilesSitemap,
    "farms": PublicFarmsSitemap,
    "batches": PublicBatchesSitemap,
}


urlpatterns = [
    path('admin/', admin.site.urls),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="sitemap"),
    path("ops/", include(("ops.urls", "ops"), namespace="ops")),
    path(
        "report/<str:content_type>/<int:object_id>/",
        include(("ops.report_urls", "report"), namespace="report"),
    ),
    path("service-worker.js", never_cache(TemplateView.as_view(
        template_name="service-worker.js",
        content_type="application/javascript",
        extra_context={},
    )), name="service_worker"),
    path("i18n/", include("django.conf.urls.i18n")),
    path("grove/", include(("grove.urls", "grove"), namespace="grove")),
    path("grove/", include("grove_finance.urls")),
    path("grove/", include("grove_carbon.urls")),
    path("grove/", include("grove_compliance.urls")),
    path("market/", include("grove_market.urls")),
    path('', include('trees.urls')),
]


urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
#testing commit

handler400 = "trees.views.error_400"
handler403 = "trees.views.error_403"
handler404 = "trees.views.error_404"
handler500 = "trees.views.error_500"