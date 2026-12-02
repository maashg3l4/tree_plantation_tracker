from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.formats import date_format
from django.utils.translation import gettext
from django.views.decorators.http import require_GET

from .models import Profile, Tree
from .social_cards import render_social_card


def _image_response(image):
    response = HttpResponse(image, content_type="image/png")
    response["Cache-Control"] = "public, max-age=3600, s-maxage=86400, stale-while-revalidate=604800"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@require_GET
def tree_share_image(request, pk):
    tree = get_object_or_404(
        Tree,
        pk=pk,
        publication_status="published",
        moderation_status="visible",
    )
    image = render_social_card(
        title=tree.name,
        detail=tree.species or gettext("A tree growing with the community"),
        date_text=gettext("Planted on %(date)s") % {
            "date": date_format(tree.date_planted, "DATE_FORMAT")
        },
        badge=gettext("Tree story"),
        footer=gettext("Planted on Canopy"),
        photo_file=tree.image if tree.image else None,
    )
    return _image_response(image)


@require_GET
def profile_share_image(request, username):
    profile_user = get_object_or_404(get_user_model(), username__iexact=username)
    profile = Profile.objects.filter(user=profile_user).first()
    display_name = profile_user.get_full_name() or profile_user.username
    image = render_social_card(
        title=display_name,
        detail=gettext("A Canopy grower sharing a greener future"),
        date_text=gettext("Growing since %(year)s") % {
            "year": profile_user.date_joined.year
        },
        badge=gettext("Garden profile"),
        footer=gettext("Growing together on Canopy"),
        photo_file=(
            (profile.cover_image or profile.profile_picture) if profile else None
        ),
    )
    return _image_response(image)


@require_GET
def robots_txt(request):
    sitemap_url = f"{settings.CANOPY_SITE_URL.rstrip('/')}/sitemap.xml"
    return HttpResponse(
        "\n".join(
            [
                "User-agent: *",
                "Allow: /",
                "Disallow: /admin/",
                "Disallow: /settings/",
                "Disallow: /add/",
                "Disallow: /market/new/",
                "Disallow: /grove/start/",
                "Disallow: /onboarding/",
                f"Sitemap: {sitemap_url}",
                "",
            ]
        ),
        content_type="text/plain; charset=utf-8",
    )
