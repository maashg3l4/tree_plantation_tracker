from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sitemaps import Sitemap
from django.db.models import Max
from django.urls import reverse

from grove.models import Organization, TreeBatch

from .models import Tree


class PublicPagesSitemap(Sitemap):
    protocol = "https"
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        items = ["home", "tree_list", "discover", "daily_challenges"]
        if settings.CANOPY_FEATURE_FLAGS["leaderboard"]:
            items.append("leaderboard")
        if settings.CANOPY_FEATURE_FLAGS["grove"]:
            items.append("grove:workspace")
        if settings.CANOPY_FEATURE_FLAGS["marketplace"]:
            items.append("grove_market:listings")
        return items

    def location(self, item):
        return f"{reverse(item)}?lang=en"


class PublicTreesSitemap(Sitemap):
    protocol = "https"
    changefreq = "monthly"
    priority = 0.6

    def items(self):
        return Tree.objects.filter(
            publication_status="published",
            moderation_status="visible",
        ).order_by("pk")

    def location(self, item):
        return f"{reverse('tree_detail', args=[item.pk])}?lang=en"

    def lastmod(self, item):
        return item.updated_at


class PublicProfilesSitemap(Sitemap):
    protocol = "https"
    changefreq = "weekly"
    priority = 0.5

    def items(self):
        return (
            get_user_model()
            .objects.filter(
                trees__publication_status="published",
                trees__moderation_status="visible",
            )
            .annotate(seo_lastmod=Max("trees__updated_at"))
            .distinct()
            .order_by("pk")
        )

    def location(self, item):
        return f"{reverse('user_profile', args=[item.username])}?lang=en"

    def lastmod(self, item):
        return item.seo_lastmod


class PublicFarmsSitemap(Sitemap):
    protocol = "https"
    changefreq = "monthly"
    priority = 0.5

    def items(self):
        if not settings.CANOPY_FEATURE_FLAGS["grove"]:
            return Organization.objects.none()
        return Organization.objects.filter(is_public=True).order_by("pk")

    def location(self, item):
        return f"{reverse('grove:public_farm', args=[item.slug])}?lang=en"


class PublicBatchesSitemap(Sitemap):
    protocol = "https"
    changefreq = "monthly"
    priority = 0.4

    def items(self):
        if not settings.CANOPY_FEATURE_FLAGS["grove"]:
            return TreeBatch.objects.none()
        return TreeBatch.objects.filter(plot__org__is_public=True).order_by("pk")

    def location(self, item):
        return f"{reverse('grove:public_batch', args=[item.qr_batch_code])}?lang=en"
