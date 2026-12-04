from importlib import import_module
import hashlib
import json
import re
import tempfile
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import User
from django import forms
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from botocore.exceptions import BotoCoreError, ClientError

from .ai_services import AIServiceError, identify_species
from .appearance import (
    ACCENT_PALETTES,
    validate_appearance_preferences,
)
from .daily_jobs import publish_scheduled_posts
from .forms import TreeForm
from .gamification import record_activity, update_achievement_progress
from .impact import refresh_user_impact_score
from .form_styling import StyledFormMixin
from .forms_profile import ProfileForm
from .image_optimization import optimize_image_upload
from .models import (
    Achievement,
    ChallengeParticipation,
    Comment,
    DailyChallenge,
    HelpOffer,
    Notification,
    NewsletterSubscription,
    Pledge,
    Profile,
    Reaction,
    Tree,
    TreeHashtag,
    TreeMedia,
    TreeHealthAnalysis,
    UserAchievement,
    UserFollow,
    UserImpactScore,
    UserStreak,
)
from .storage import (
    UniqueUploadS3Storage,
    use_supabase_direct_storage_endpoint,
)


class StyledWidgetFixture(StyledFormMixin, forms.Form):
    name = forms.CharField()
    details = forms.CharField(widget=forms.Textarea)
    category = forms.ChoiceField(choices=[('tree', 'Tree')])
    enabled = forms.BooleanField(required=False)
    photo = forms.FileField(required=False)
    hidden = forms.CharField(widget=forms.HiddenInput)


class ImageOptimizationTests(TestCase):
    def make_upload(self, name="photo.png"):
        buffer = BytesIO()
        Image.new("RGB", (2400, 1200), "forestgreen").save(buffer, format="PNG")
        return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")

    def assert_webp_bounded(self, upload, max_edge):
        self.assertTrue(upload.name.endswith(".webp"))
        with Image.open(upload) as optimized:
            self.assertEqual(optimized.format, "WEBP")
            self.assertLessEqual(max(optimized.size), max_edge)

    def test_profile_and_tree_form_cleaners_optimize_uploaded_images(self):
        profile_form = ProfileForm()
        profile_form.cleaned_data = {"profile_picture": self.make_upload()}
        self.assert_webp_bounded(profile_form.clean_profile_picture(), 512)

        cover_form = ProfileForm()
        cover_form.cleaned_data = {"cover_image": self.make_upload("cover.png")}
        self.assert_webp_bounded(cover_form.clean_cover_image(), 1920)

        tree_form = TreeForm()
        tree_form.cleaned_data = {"image": self.make_upload("tree.png")}
        self.assert_webp_bounded(tree_form.clean_image(), 1600)

        extra_form = TreeForm()
        extra_form.cleaned_data = {"extra_images": [self.make_upload("extra.png")]}
        self.assert_webp_bounded(extra_form.clean_extra_images()[0], 1600)

    def test_animated_uploads_keep_their_original_format(self):
        frames = [Image.new("RGB", (16, 16), color) for color in ("red", "green")]
        buffer = BytesIO()
        frames[0].save(
            buffer,
            format="GIF",
            save_all=True,
            append_images=frames[1:],
            duration=100,
            loop=0,
        )
        upload = SimpleUploadedFile(
            "animated.gif", buffer.getvalue(), content_type="image/gif"
        )

        result = optimize_image_upload(upload, max_edge=512)

        self.assertEqual(result.name, "animated.gif")
        with Image.open(result) as image:
            self.assertTrue(image.is_animated)

    def test_existing_file_values_are_not_reprocessed(self):
        existing_file = ContentFile(b"stored image", name="existing.webp")

        self.assertIs(optimize_image_upload(existing_file, max_edge=512), existing_file)


class ProfileSettingsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='settings-user',
            email='settings@example.com',
            password='test-password',
        )
        self.client.force_login(self.user)

    def test_settings_sections_render_existing_account_and_notification_pages(self):
        for path in (
            '/settings/',
            '/settings/profile/',
            '/settings/account/',
            '/settings/language/',
            '/settings/privacy/',
            '/settings/security/',
            '/settings/appearance/',
            '/settings/impact/',
            '/settings/actions/',
            '/settings/notifications/',
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_settings_sections_show_only_the_selected_working_controls(self):
        profile = self.client.get('/settings/profile/')
        self.assertContains(profile, 'data-image-preview="id_profile_picture"')
        self.assertNotContains(profile, 'id="settings-security-title"')

        account = self.client.get('/settings/account/')
        self.assertContains(account, 'id="settings-account-title"')
        self.assertContains(account, 'name="language"')

        appearance = self.client.get('/settings/appearance/')
        self.assertContains(appearance, 'data-mode-choice="system"')
        self.assertContains(appearance, 'data-reduce-motion-control')

    def test_profile_settings_loads_client_image_upload_preparation(self):
        response = self.client.get('/settings/profile/')

        self.assertContains(response, 'trees/image-upload.js?v=1')
        self.assertContains(response, 'data-image-upload-preparing=')
        self.assertContains(response, 'data-image-upload-error=')
        self.assertContains(response, 'trees/motion.css?v=4')
        self.assertContains(response, 'trees/motion.js?v=2')
        self.assertContains(response, 'id="canopy-share-sheet"')
    def test_guest_appearance_settings_are_public_and_bootstrap_defaults(self):
        self.client.logout()
        response = self.client.get(reverse("appearance_settings"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-mode-choice="seasonal"')
        self.assertContains(response, 'data-accent-choice="midnight-teal"')
        self.assertContains(response, '"authenticated": false')
        self.assertContains(response, '"saved": false')

    def test_authenticated_preferences_are_validated_and_persisted(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("save_appearance_preferences"),
            data=json.dumps({
                "mode": "amoled",
                "accent": "lotus-pink",
                "font_size": 115,
                "dyslexia_font": True,
                "density": "compact",
                "reduce_motion": True,
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.appearance_preferences["accent"], "lotus-pink")
        self.assertEqual(self.user.profile.appearance_preferences["font_size"], 115)
        self.assertTrue(self.user.profile.appearance_preferences["reduce_motion"])

    def test_invalid_appearance_preferences_are_rejected_without_overwriting(self):
        profile = self.user.profile
        profile.appearance_preferences = {"accent": "moss"}
        profile.save(update_fields=["appearance_preferences"])
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("save_appearance_preferences"),
            data=json.dumps({"mode": "neon"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        profile.refresh_from_db()
        self.assertEqual(profile.appearance_preferences, {"accent": "moss"})
        with self.assertRaises(ValueError):
            validate_appearance_preferences({"font_size": True})
        with self.assertRaises(ValueError):
            validate_appearance_preferences({"mode": []})

    def test_tree_color_tags_are_editable_only_by_the_owner(self):
        tree = Tree.objects.create(
            user=self.user,
            name="Mango",
            species="Mango",
            date_planted=date(2025, 1, 1),
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("tree_detail", args=[tree.pk]),
            {"form_type": "color_tag", "color_tag": "moss"},
        )

        self.assertEqual(response.status_code, 302)
        tree.refresh_from_db()
        self.assertEqual(tree.color_tag, "moss")

        other_user = User.objects.create_user(
            username="another-grower",
            email="another@example.com",
            password="test-password",
        )
        self.client.force_login(other_user)
        denied = self.client.post(
            reverse("tree_detail", args=[tree.pk]),
            {"form_type": "color_tag", "color_tag": "mint"},
        )
        self.assertEqual(denied.status_code, 403)
        tree.refresh_from_db()
        self.assertEqual(tree.color_tag, "moss")

    def test_semantic_colors_meet_wcag_aa_in_every_palette_and_theme(self):
        stylesheet = (
            Path(settings.BASE_DIR) / "trees" / "static" / "trees" / "appearance.css"
        ).read_text(encoding="utf-8")

        def declarations(selector):
            match = re.search(
                re.escape(selector) + r"\s*\{([^}]*)\}",
                stylesheet,
                re.DOTALL,
            )
            self.assertIsNotNone(match, f"Missing CSS selector: {selector}")
            return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", match.group(1)))

        def luminance(color):
            channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
            linear = [
                channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
                for channel in channels
            ]
            return sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

        def contrast(first, second):
            lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
            return (lighter + 0.05) / (darker + 0.05)

        palettes = declarations(":root")
        light_semantics = {
            key: value for key, value in palettes.items()
            if key.startswith("--color-") and value.startswith("#")
        }
        dark_semantics = declarations(':root[data-color-scheme="dark"]')
        amoled_semantics = declarations(":root.amoled")
        for accent_id, _label, _description in ACCENT_PALETTES:
            accent_tokens = declarations(f':root[data-accent="{accent_id}"]')
            for theme_name, semantic_tokens, accent_name, on_accent_name in (
                ("light", light_semantics, "--palette-accent-light", "--palette-on-accent-light"),
                ("dark", {**light_semantics, **dark_semantics}, "--palette-accent-dark", "--palette-on-accent-dark"),
                ("AMOLED", {**light_semantics, **dark_semantics, **amoled_semantics}, "--palette-accent-dark", "--palette-on-accent-dark"),
            ):
                accent = accent_tokens[accent_name]
                on_accent = accent_tokens[on_accent_name]
                backgrounds = [
                    semantic_tokens[name]
                    for name in (
                        "--color-page",
                        "--color-surface",
                        "--color-surface-raised",
                        "--color-surface-muted",
                    )
                ]
                text_colors = [
                    semantic_tokens[name]
                    for name in (
                        "--color-text",
                        "--color-muted",
                        "--color-success",
                        "--color-warning",
                        "--color-danger",
                        "--color-info",
                        "--color-insight",
                    )
                ]
                border = semantic_tokens["--color-border"]
                with self.subTest(palette=accent_id, theme=theme_name):
                    for foreground in [*text_colors, accent]:
                        for background in backgrounds:
                            self.assertGreaterEqual(
                                contrast(foreground, background),
                                4.5,
                                f"{foreground} lacks AA contrast on {background}",
                            )
                    for background in backgrounds:
                        self.assertGreaterEqual(
                            contrast(border, background),
                            3,
                            f"Border lacks non-text contrast on {background}",
                        )
                    self.assertGreaterEqual(contrast(on_accent, accent), 4.5)
                    for foreground, background in (
                        ("--color-success", "--color-success-soft"),
                        ("--color-warning", "--color-warning-soft"),
                        ("--color-danger", "--color-danger-soft"),
                        ("--color-info", "--color-info-soft"),
                        ("--color-insight", "--color-insight-soft"),
                    ):
                        self.assertGreaterEqual(
                            contrast(semantic_tokens[foreground], semantic_tokens[background]),
                            4.5,
                            f"{foreground} lacks AA contrast on its semantic surface",
                        )

    def test_discover_renders_filter_sheet_and_species_carousel(self):
        from .models import Tree

        Tree.objects.create(
            user=self.user,
            name="Mango",
            species="Mango",
            date_planted="2025-01-01",
        )
        response = self.client.get('/discover/')

        self.assertContains(response, 'id="discover-filter-sheet"')
        self.assertContains(response, 'data-motion-sheet-open="discover-filter-sheet"')
        self.assertContains(response, 'class="species-carousel"')

    def test_account_form_saves_only_account_and_language_fields(self):
        response = self.client.post(
            '/settings/account/',
            {
                'first_name': 'Updated',
                'last_name': 'Grower',
                'username': self.user.username,
                'email': 'updated@example.com',
                'language': 'bn',
                'update_account': 'Save changes',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Updated')
        self.assertEqual(self.user.last_name, 'Grower')
        self.assertEqual(self.user.email, 'updated@example.com')
        self.assertEqual(self.user.profile.language, 'bn')
        self.assertContains(response, 'Account details updated successfully.')
        public_profile = self.client.get(reverse('user_profile', args=[self.user.username]))
        self.assertContains(public_profile, 'Updated Grower')

    def test_profile_form_saves_bio_and_public_profile_displays_it(self):
        response = self.client.post(
            '/settings/profile/',
            {
                'bio': 'Growing native trees with my family.',
                'location': 'Dhaka',
                'website': 'https://example.com',
                'account_type': 'personal',
                'update_profile': 'Save changes',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.bio, 'Growing native trees with my family.')
        self.assertEqual(self.user.profile.location, 'Dhaka')
        public_profile = self.client.get(reverse('user_profile', args=[self.user.username]))
        self.assertContains(public_profile, 'Growing native trees with my family.')

    def test_profile_form_saves_fields_and_images_without_submit_button_name(self):
        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), color='green').save(image_buffer, format='PNG')
        image_content = image_buffer.getvalue()

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    '/settings/profile/',
                    {
                        'bio': 'Growing a greener neighborhood.',
                        'location': 'Dhaka',
                        'website': 'https://example.com',
                        'account_type': 'personal',
                        'profile_picture': SimpleUploadedFile(
                            'profile.png', image_content, content_type='image/png'
                        ),
                        'cover_image': SimpleUploadedFile(
                            'cover.png', image_content, content_type='image/png'
                        ),
                    },
                )

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'Profile updated successfully.')
                self.user.profile.refresh_from_db()
                self.assertEqual(
                    self.user.profile.bio,
                    'Growing a greener neighborhood.',
                )
                self.assertTrue(self.user.profile.profile_picture.name)
                self.assertTrue(self.user.profile.cover_image.name)

    def test_s3_upload_storage_generates_unique_names_without_head_checks(self):
        storage = UniqueUploadS3Storage(
            bucket_name='test-bucket',
            file_overwrite=True,
            default_acl=None,
        )

        first_name = storage.get_available_name('profile_pics/avatar.png')
        second_name = storage.get_available_name('profile_pics/avatar.png')
        write_parameters = storage._get_write_parameters('profile_pics/avatar.png')

        self.assertNotEqual(first_name, second_name)
        self.assertRegex(first_name, r'^profile_pics/[0-9a-f]{32}\.png$')
        self.assertRegex(second_name, r'^profile_pics/[0-9a-f]{32}\.png$')
        self.assertNotIn('ACL', write_parameters)

    def test_supabase_endpoint_uses_direct_storage_hostname(self):
        self.assertEqual(
            use_supabase_direct_storage_endpoint(
                'https://project-ref.supabase.co/storage/v1/s3'
            ),
            'https://project-ref.storage.supabase.co/storage/v1/s3',
        )
        direct_endpoint = 'https://project-ref.storage.supabase.co/storage/v1/s3'
        self.assertEqual(
            use_supabase_direct_storage_endpoint(direct_endpoint),
            direct_endpoint,
        )

    @override_settings(
        STORAGES={
            "default": {
                "OPTIONS": {
                    "endpoint_url": (
                        "https://project-ref.storage.supabase.co/storage/v1/s3"
                    ),
                    "region_name": "ap-northeast-1",
                    "bucket_name": "test-bucket",
                }
            },
            "staticfiles": {
                "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
            },
        }
    )
    @patch(
        'django.db.models.fields.files.FieldFile.save',
        side_effect=ClientError(
            {
                "Error": {
                    "Code": "540",
                    "Message": "Storage rejected the upload.",
                },
                "ResponseMetadata": {
                    "HTTPStatusCode": 540,
                    "RequestId": "test-request-id",
                },
            },
            "PutObject",
        ),
    )
    def test_profile_storage_failure_renders_actionable_error_instead_of_500(self, _save):
        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), color='green').save(image_buffer, format='PNG')
        with self.assertLogs('trees.views', level='ERROR') as captured_logs:
            response = self.client.post(
                '/settings/profile/',
                {
                    'bio': 'This should not be reported as saved.',
                    'location': 'Dhaka',
                    'website': 'https://example.com',
                    'account_type': 'personal',
                    'profile_picture': SimpleUploadedFile(
                        'profile.png',
                        image_buffer.getvalue(),
                        content_type='image/png',
                    ),
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Supabase rejected the image upload")
        self.assertIn('http_status=540', captured_logs.output[0])
        self.assertIn('test-request-id', captured_logs.output[0])
        self.assertIn('Storage rejected the upload.', captured_logs.output[0])
        self.assertIn(
            'endpoint_host=project-ref.storage.supabase.co',
            captured_logs.output[0],
        )
        self.user.profile.refresh_from_db()
        self.assertEqual(
            self.user.profile.bio,
            'This should not be reported as saved.',
        )

    def test_settings_password_link_get_redirects_to_profile_settings(self):
        response = self.client.get('/settings/password/')
        self.assertRedirects(response, '/profile/')

    def test_settings_forms_render_canopy_field_classes(self):
        response = self.client.get('/settings/')
        self.assertContains(response, 'settings-field canopy-input')
        self.assertContains(response, 'id="settings-profile-title"')

    def test_styled_form_mixin_applies_consistent_widget_types(self):
        form = StyledWidgetFixture()

        self.assertIn('canopy-input', form.fields['name'].widget.attrs['class'])
        self.assertIn('canopy-textarea', form.fields['details'].widget.attrs['class'])
        self.assertIn('canopy-select', form.fields['category'].widget.attrs['class'])
        self.assertIn('canopy-check', form.fields['enabled'].widget.attrs['class'])
        self.assertIn('canopy-file', form.fields['photo'].widget.attrs['class'])
        self.assertNotIn('class', form.fields['hidden'].widget.attrs)

    def test_tree_feed_is_paginated_with_stable_page_size(self):
        for number in range(13):
            Tree.objects.create(
                user=self.user,
                name=f'Tree {number}',
                date_planted=date(2025, 1, 1),
            )

        response = self.client.get('/community/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['page_obj'].paginator.per_page, 12)
        self.assertEqual(len(response.context['trees']), 12)
        self.assertContains(response, 'Older stories')

        next_page = self.client.get('/community/?page=2')
        self.assertEqual(next_page.status_code, 200)
        self.assertEqual(len(next_page.context['trees']), 1)
        self.assertContains(next_page, 'Newer stories')

    def test_public_profile_uses_a_stable_illustrated_cover_pattern(self):
        first = self.client.get('/u/settings-user/')
        second = self.client.get('/u/settings-user/')

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.context['cover_pattern'], second.context['cover_pattern'])
        self.assertContains(first, f"profile-cover-art--{first.context['cover_pattern']}")

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_not_found_page_uses_branded_error_template(self):
        response = self.client.get('/page-that-does-not-exist/')
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'Looks like this page wandered off.', status_code=404)


class AppearanceSchemaRepairMigrationTests(TransactionTestCase):
    def test_repairs_missing_appearance_columns_idempotently(self):
        migration = import_module("trees.migrations.0018_repair_appearance_columns")
        fields = (
            (Profile, "appearance_preferences"),
            (Tree, "color_tag"),
        )

        with connection.schema_editor() as schema_editor:
            for model, field_name in fields:
                schema_editor.remove_field(model, model._meta.get_field(field_name))

        with connection.schema_editor() as schema_editor:
            migration.repair_appearance_columns(apps, schema_editor)
            migration.repair_appearance_columns(apps, schema_editor)

        for model, field_name in fields:
            with connection.cursor() as cursor:
                columns = {
                    column.name
                    for column in connection.introspection.get_table_description(
                        cursor, model._meta.db_table
                    )
                }
            self.assertIn(model._meta.get_field(field_name).column, columns)


class TreeComposerTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(username="tree-composer", password="test-password")
        self.client.force_login(user)

    def test_tree_composer_renders_responsive_sections_and_coordinate_inputs(self):
        response = self.client.get(reverse("add_tree"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="tree-compose-card"')
        self.assertContains(response, 'id="tree-location-title"')
        self.assertContains(response, 'id="id_latitude"')
        self.assertContains(response, 'id="id_longitude"')
        self.assertContains(response, "tree-compose.js")
        self.assertContains(response, "tree-divisions-data")
        self.assertNotContains(response, "esri-leaflet-geocoder")

    def test_tree_form_coordinates_are_visible_number_inputs(self):
        from .forms import TreeForm

        form = TreeForm()

        self.assertEqual(form.fields["latitude"].widget.input_type, "number")
        self.assertEqual(form.fields["longitude"].widget.input_type, "number")
        self.assertEqual(form.fields["latitude"].widget.attrs["max"], "90")
        self.assertEqual(form.fields["longitude"].widget.attrs["max"], "180")

    def test_published_tree_submission_appears_in_community_and_detail(self):
        response = self.client.post(
            reverse("add_tree"),
            {
                "name": "First community sapling",
                "species": "Mango",
                "date_planted": "2025-01-01",
                "caption": "A tree planted for shade.",
            },
        )

        self.assertRedirects(response, reverse("tree_list"))
        tree = Tree.objects.get(name="First community sapling")
        self.assertEqual(tree.publication_status, "published")
        community = self.client.get(reverse("tree_list"))
        self.assertContains(community, "First community sapling")
        detail = self.client.get(reverse("tree_detail", args=[tree.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "A tree planted for shade.")

    def test_cover_and_extra_images_are_saved_and_rendered(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            cover_buffer = BytesIO()
            Image.new("RGB", (640, 480), "forestgreen").save(cover_buffer, format="PNG")
            cover = SimpleUploadedFile(
                "cover.png", cover_buffer.getvalue(), content_type="image/png"
            )

            extra_buffer = BytesIO()
            Image.new("RGB", (480, 320), "darkgreen").save(extra_buffer, format="PNG")
            extra = SimpleUploadedFile(
                "extra.png", extra_buffer.getvalue(), content_type="image/png"
            )

            response = self.client.post(
                reverse("add_tree"),
                {
                    "name": "Image upload verification",
                    "species": "Mango",
                    "date_planted": "2025-01-01",
                    "caption": "Checking the cover and gallery uploads.",
                    "image": cover,
                    "extra_images": [extra],
                },
            )

            self.assertRedirects(response, reverse("tree_list"))
            tree = Tree.objects.get(name="Image upload verification")
            self.assertTrue(tree.image.name)
            self.assertTrue(tree.image.storage.exists(tree.image.name))
            self.assertEqual(tree.media.count(), 1)
            media = tree.media.get()
            self.assertEqual(media.media_type, "image")
            self.assertTrue(media.file.storage.exists(media.file.name))

            feed = self.client.get(reverse("tree_list"))
            self.assertEqual(feed.status_code, 200)
            self.assertContains(feed, tree.image.url)
            self.assertContains(feed, media.file.url)


class TreeOwnerActionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="tree-owner-actions", password="test-password")
        self.member = User.objects.create_user(username="tree-member-actions", password="test-password")
        self.tree = Tree.objects.create(
            user=self.owner,
            name="Owner-managed tree",
            date_planted=date(2025, 1, 1),
        )
        self.client.force_login(self.owner)

    def test_tree_owner_can_add_health_log_and_task(self):
        health_form = self.client.get(reverse("add_health_log", args=[self.tree.pk]))
        task_form = self.client.get(reverse("add_task", args=[self.tree.pk]))
        self.assertContains(
            health_form,
            f'href="{reverse("tree_detail", args=[self.tree.pk])}"',
        )
        self.assertContains(
            task_form,
            f'href="{reverse("tree_detail", args=[self.tree.pk])}"',
        )

        health_response = self.client.post(
            reverse("add_health_log", args=[self.tree.pk]),
            {
                "date": "2025-02-01",
                "health_status": "Healthy",
                "notes": "New leaves are growing.",
            },
        )
        task_response = self.client.post(
            reverse("add_task", args=[self.tree.pk]),
            {
                "task_type": "Watering",
                "scheduled_date": "2025-02-02",
            },
        )

        self.assertRedirects(health_response, reverse("tree_detail", args=[self.tree.pk]))
        self.assertRedirects(task_response, reverse("tree_detail", args=[self.tree.pk]))
        self.assertEqual(self.tree.health_logs.count(), 1)
        self.assertEqual(self.tree.tasks.count(), 1)

    def test_non_owner_cannot_manage_tree_health_tasks_or_death_status(self):
        task = self.tree.tasks.create(task_type="Watering", scheduled_date=date(2025, 2, 2))
        self.client.force_login(self.member)

        self.assertEqual(
            self.client.post(reverse("add_health_log", args=[self.tree.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("add_task", args=[self.tree.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("mark_task_completed", args=[task.pk])).status_code,
            404,
        )
        death_response = self.client.post(
            reverse("tree_detail", args=[self.tree.pk]),
            {"form_type": "mark_dead", "death_reason": "Still alive"},
        )
        self.assertEqual(death_response.status_code, 403)
        self.tree.refresh_from_db()
        self.assertFalse(self.tree.is_dead)
        task.refresh_from_db()
        self.assertFalse(task.completed)

    def test_manage_controls_are_only_shown_to_the_tree_owner(self):
        self.tree.tasks.create(task_type="Watering", scheduled_date=date(2025, 2, 2))
        owner_page = self.client.get(reverse("tree_detail", args=[self.tree.pk]))
        self.assertContains(owner_page, "Add health update")
        self.assertContains(owner_page, "Add scheduled task")
        self.assertContains(owner_page, "Mark as dead")
        self.assertContains(owner_page, "Mark done")

        self.client.force_login(self.member)
        public_page = self.client.get(reverse("tree_detail", args=[self.tree.pk]))
        self.assertEqual(public_page.status_code, 200)
        self.assertNotContains(public_page, "Add health update")
        self.assertNotContains(public_page, "Add scheduled task")
        self.assertNotContains(public_page, "Mark as dead")
        self.assertNotContains(public_page, "Mark done")

    def test_owner_task_completion_requires_post_and_persists(self):
        task = self.tree.tasks.create(task_type="Watering", scheduled_date=date(2025, 2, 2))
        url = reverse("mark_task_completed", args=[task.pk])

        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["completed"])
        task.refresh_from_db()
        self.assertTrue(task.completed)

    def test_owner_cannot_mark_tree_dead_without_reason(self):
        response = self.client.post(
            reverse("tree_detail", args=[self.tree.pk]),
            {"form_type": "mark_dead", "death_reason": "   "},
        )

        self.assertEqual(response.status_code, 400)
        self.tree.refresh_from_db()
        self.assertFalse(self.tree.is_dead)


class ImpactReactionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='tree-owner', password='test-password')
        self.actor = User.objects.create_user(username='community-member', password='test-password')
        self.tree = Tree.objects.create(
            user=self.owner,
            name='Mango tree',
            species='Mango',
            date_planted=date(2025, 1, 1),
        )
        self.client.force_login(self.actor)
        self.url = reverse('react_or_comment')

    def react(self, **values):
        payload = {
            'form_type': 'react',
            'tree_id': self.tree.pk,
            **values,
        }
        return self.client.post(self.url, payload)

    def test_planting_reaction_creates_pledge_notification_and_weighted_score(self):
        response = self.react(reaction_type='planted', intensity='3', note='Planting this season')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['counts']['planted'], 1)
        reaction = Reaction.objects.get(user=self.actor, tree=self.tree)
        self.assertEqual(reaction.intensity, 3)
        self.assertEqual(reaction.note, 'Planting this season')
        self.assertEqual(Pledge.objects.get(user=self.actor).species, 'Mango')
        notification = Notification.objects.get(user=self.owner)
        self.assertEqual(notification.actor, self.actor)
        self.assertEqual(notification.tree, self.tree)
        self.assertEqual(UserImpactScore.objects.get(user=self.actor).total_score, 30)

        self.react(reaction_type='planted', intensity='2')
        self.assertEqual(Pledge.objects.filter(user=self.actor).count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.owner).count(), 1)
        self.assertEqual(UserImpactScore.objects.get(user=self.actor).total_score, 20)

    def test_help_reaction_requires_valid_type_and_records_offer(self):
        invalid = self.react(reaction_type='help', help_type='teleport')
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(Reaction.objects.exists())

        response = self.react(
            reaction_type='help',
            intensity='2',
            help_type='water',
            help_message='I can water it this weekend.',
        )
        self.assertEqual(response.status_code, 200)
        offer = HelpOffer.objects.get(user=self.actor, post=self.tree)
        self.assertEqual(offer.help_type, 'water')
        self.assertEqual(offer.message, 'I can water it this weekend.')
        self.assertEqual(UserImpactScore.objects.get(user=self.actor).total_score, 16)
        self.assertEqual(UserImpactScore.objects.get(user=self.actor).help_offered, 1)

    def test_unknown_reaction_and_invalid_intensity_are_rejected(self):
        self.assertEqual(self.react(reaction_type='like').status_code, 400)
        self.assertEqual(
            self.react(reaction_type='care', intensity='4').status_code,
            400,
        )
        self.assertFalse(Reaction.objects.exists())

    def test_comment_uses_htmx_partial_response(self):
        response = self.client.post(
            self.url,
            {'form_type': 'comment', 'tree_id': self.tree.pk, 'comment_text': 'A healthy start.'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'A healthy start.')
        self.assertContains(response, 'community-member')

    def test_reaction_endpoint_enforces_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.actor)

        response = csrf_client.post(
            self.url,
            {'form_type': 'react', 'tree_id': self.tree.pk, 'reaction_type': 'care'},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Reaction.objects.exists())

    def test_feed_renders_impact_reactions_and_tree_context(self):
        response = self.client.get(reverse('tree_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'I Planted Too')
        self.assertContains(response, 'Sending Care')
        self.assertContains(response, 'data-tree-status="unknown"')
        self.assertNotContains(response, '👍 Like')

    def test_feed_bounds_prefetched_activity_but_keeps_total_counts(self):
        for number in range(6):
            user = User.objects.create_user(
                username=f"reaction-member-{number}",
                password="test-password",
            )
            for reaction_type in ("care", "inspiring", "insight"):
                Reaction.objects.create(
                    tree=self.tree,
                    user=user,
                    reaction=reaction_type,
                )
        for number in range(8):
            Comment.objects.create(
                tree=self.tree,
                user=self.owner,
                text=f"Community note {number}",
            )

        response = self.client.get(reverse("tree_list"))

        self.assertEqual(response.status_code, 200)
        tree = next(item for item in response.context["trees"] if item.pk == self.tree.pk)
        self.assertEqual(tree.reaction_counts["care"], 6)
        self.assertEqual(tree.reaction_counts["inspiring"], 6)
        self.assertEqual(tree.comment_count, 8)
        self.assertEqual(len(tree.latest_reactions), 5)
        self.assertEqual(len(tree.feed_comments), 3)
        self.assertContains(
            response,
            "<h3>Community notes <span>(8)</span></h3>",
            html=True,
        )
        self.assertContains(response, "Community note 7")
        self.assertNotContains(response, "Community note 0")

    def test_inspiring_reactions_boost_posts_in_feed_order(self):
        another_tree = Tree.objects.create(
            user=self.owner,
            name='Oak tree',
            species='Oak',
            date_planted=date(2025, 2, 1),
        )
        Reaction.objects.create(
            tree=self.tree,
            user=self.actor,
            reaction='inspiring',
            intensity=2,
        )

        response = self.client.get(reverse('tree_list'))

        self.assertEqual(
            [tree.pk for tree in response.context['trees']],
            [self.tree.pk, another_tree.pk],
        )

    def test_pledge_status_updates_user_impact_score(self):
        Pledge.objects.create(user=self.actor, source_post=self.tree, species='Mango')
        response = self.client.post(
            reverse('update_pledge_status', args=[Pledge.objects.get(user=self.actor).pk]),
            {'status': 'planted'},
        )

        self.assertRedirects(response, reverse('profile'))
        self.assertEqual(UserImpactScore.objects.get(user=self.actor).trees_planted, 1)
        self.assertContains(self.client.get(reverse('impact_settings')), 'Planting pledges')

    def test_deleting_tree_recalculates_reactors_impact_scores(self):
        reaction = Reaction.objects.create(user=self.actor, tree=self.tree, reaction='help')
        HelpOffer.objects.create(
            user=self.actor,
            post=self.tree,
            reaction=reaction,
            help_type='water',
        )
        refresh_user_impact_score(self.actor)
        self.client.force_login(self.owner)

        response = self.client.post(reverse('delete_tree', args=[self.tree.pk]))

        self.assertEqual(response.status_code, 200)
        score = UserImpactScore.objects.get(user=self.actor)
        self.assertEqual(score.total_score, 0)
        self.assertEqual(score.help_offered, 0)


class AIAnalysisTests(TestCase):
    def setUp(self):
        self.media_directory = tempfile.TemporaryDirectory()
        self.media_settings = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.media_settings.enable()
        self.addCleanup(self.media_settings.disable)
        self.addCleanup(self.media_directory.cleanup)
        self.owner = User.objects.create_user(username='ai-tree-owner', password='test-password')
        self.other_user = User.objects.create_user(username='other-member', password='test-password')
        self.tree = Tree.objects.create(
            user=self.owner,
            name='Test tree',
            date_planted=date(2025, 1, 1),
            image=self.png_upload(),
        )
        self.addCleanup(self.tree.image.close)

    @staticmethod
    def png_upload():
        content = BytesIO()
        Image.new('RGB', (2, 2), 'green').save(content, format='PNG')
        return SimpleUploadedFile('tree.png', content.getvalue(), content_type='image/png')

    def test_species_api_falls_back_from_plantnet_to_inaturalist(self):
        with override_settings(PLANTNET_API_KEY='plantnet-test-key'), patch(
            'trees.ai_services._post_image',
            side_effect=[
                AIServiceError('PlantNet unavailable'),
                {'results': [{
                    'score': 0.87,
                    'taxon': {'name': 'Quercus robur', 'preferred_common_name': 'English oak'},
                }]},
            ],
        ) as post_image:
            result = identify_species(self.png_upload())

        self.assertEqual(result['provider'], 'inaturalist')
        self.assertEqual(result['predictions'][0]['name'], 'English oak')
        self.assertEqual(result['predictions'][0]['confidence'], 0.87)
        self.assertEqual(post_image.call_count, 2)
        self.assertTrue(post_image.call_args_list[1].kwargs['file_field'] == 'image')

    def test_species_identification_tracks_user_correction_on_tree(self):
        image_bytes = self.png_upload().read()
        prediction = {
            'provider': 'plantnet',
            'predictions': [
                {'name': 'Quercus robur', 'confidence': 0.45},
                {'name': 'Quercus petraea', 'confidence': 0.31},
            ],
            'image_hash': hashlib.sha256(image_bytes).hexdigest(),
        }
        self.client.force_login(self.owner)
        with patch('trees.views.identify_species', return_value=prediction):
            identify_response = self.client.post(
                reverse('identify_tree_species'),
                {'image': self.png_upload()},
            )
        self.assertEqual(identify_response.status_code, 200)
        self.assertEqual(identify_response.json()['predictions'][1]['name'], 'Quercus petraea')

        create_response = self.client.post(reverse('add_tree'), {
            'name': 'Oak sapling',
            'species': 'Quercus petraea',
            'date_planted': '2026-10-11',
            'image': self.png_upload(),
        })

        self.assertEqual(create_response.status_code, 302)
        tree = Tree.objects.get(name='Oak sapling')
        self.assertEqual(tree.ai_species_guess, 'Quercus robur')
        self.assertEqual(tree.ai_confidence, 0.45)
        self.assertTrue(tree.ai_species_corrected)

    def test_health_analysis_is_cached_for_the_same_tree_image(self):
        self.client.force_login(self.owner)
        analysis = {
            'score': 92,
            'issues': ['A few dry leaves'],
            'recommendations': ['Water during dry weather'],
            'confidence': 0.84,
            'model_used': 'gemini-2.5-flash',
            'image_hash': hashlib.sha256(self.tree.image.read()).hexdigest(),
        }
        self.tree.image.seek(0)
        endpoint = reverse('analyze_tree', args=[self.tree.pk])
        with patch('trees.views.analyze_tree_health', return_value=analysis) as analyze:
            first = self.client.post(endpoint)
            second = self.client.post(endpoint)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()['analysis']['score'], 92)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(analyze.call_count, 1)
        self.assertEqual(TreeHealthAnalysis.objects.filter(post=self.tree).count(), 1)

    def test_only_tree_owner_can_run_health_analysis(self):
        self.client.force_login(self.other_user)

        response = self.client.post(reverse('analyze_tree', args=[self.tree.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertFalse(TreeHealthAnalysis.objects.exists())

    def test_feed_health_chip_renders_existing_json_analysis_data(self):
        TreeHealthAnalysis.objects.create(
            post=self.tree,
            score=92,
            issues=['Dry leaves', 'Low contrast'],
            recommendations=['Water regularly'],
            confidence=0.84,
            model_used='gemini-2.5-flash',
            image_hash='0' * 64,
        )

        response = self.client.get(reverse('tree_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Health 92/100')
        self.assertContains(response, 'data-issues="[&quot;Dry leaves&quot;, &quot;Low contrast&quot;]"')


class FooterFeatureTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()

    def test_footer_renders_navigation_newsletter_language_and_status(self):
        response = self.client.get(reverse("tree_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "canopy-footer")
        self.assertContains(response, reverse("newsletter_subscribe"))
        self.assertContains(response, reverse("system_status"))
        self.assertContains(response, reverse("set_language"))
        self.assertContains(response, 'aria-label="Language"')
        self.assertNotContains(response, "Language*")
        self.assertContains(response, 'data-install-app disabled hidden')

    def test_newsletter_subscription_is_validated_and_idempotent(self):
        invalid = self.client.post(
            reverse("newsletter_subscribe"), {"email": "not-an-email"}
        )
        self.assertEqual(invalid.status_code, 400)

        first = self.client.post(
            reverse("newsletter_subscribe"), {"email": "Garden@example.com"}
        )
        second = self.client.post(
            reverse("newsletter_subscribe"), {"email": "garden@example.com"}
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(NewsletterSubscription.objects.count(), 1)
        self.assertEqual(
            NewsletterSubscription.objects.get().email, "garden@example.com"
        )
        self.assertIn("newsletter/unsubscribe/", first.json()["unsubscribe_url"])

    def test_newsletter_unsubscribe_requires_confirmation_and_can_be_reversed(self):
        subscription = NewsletterSubscription.objects.create(email="garden@example.com")
        unsubscribe_url = reverse(
            "newsletter_unsubscribe", args=[subscription.unsubscribe_token]
        )

        self.assertEqual(self.client.get(unsubscribe_url).status_code, 200)
        response = self.client.post(unsubscribe_url)
        self.assertEqual(response.status_code, 200)
        subscription.refresh_from_db()
        self.assertFalse(subscription.is_active)
        self.assertIsNotNone(subscription.unsubscribed_at)

        resubscribed = self.client.post(
            reverse("newsletter_subscribe"), {"email": subscription.email}
        )
        self.assertEqual(resubscribed.status_code, 200)
        subscription.refresh_from_db()
        self.assertTrue(subscription.is_active)
        self.assertIsNone(subscription.unsubscribed_at)

    def test_status_endpoint_reports_database_health(self):
        response = self.client.get(reverse("system_status"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "operational")
class CommunityCoreTests(TestCase):
    def make_user(self, username, email=None):
        return User.objects.create_user(
            username=username,
            email=email or f"{username}@example.com",
            password="A-strong-garden-password-42!",
        )

    def test_signup_creates_account_and_starts_onboarding(self):
        response = self.client.post(
            reverse("signup_step2"),
            {
                "email": "newgardener@example.com",
                "password1": "A-strong-garden-password-42!",
                "password2": "A-strong-garden-password-42!",
                "accept_terms": "on",
            },
        )

        self.assertRedirects(response, reverse("onboarding"))
        user = User.objects.get(email="newgardener@example.com")
        self.assertTrue(user.check_password("A-strong-garden-password-42!"))
        self.assertTrue(Profile.objects.filter(user=user).exists())
        self.assertTrue(self.client.session["onboarding_incomplete"])

    def test_legacy_register_route_redirects_to_new_signup_experience(self):
        response = self.client.get(reverse("register"))

        self.assertRedirects(response, reverse("signup_step1"))

    def test_onboarding_accepts_underscores_and_sets_profile(self):
        user = self.make_user("temporary-account")
        self.client.force_login(user)

        response = self.client.post(
            reverse("onboarding"),
            {
                "first_name": "Garden",
                "last_name": "Friend",
                "username": "green_friend",
                "bio": "Growing native trees.",
                "location": "Dhaka",
                "interests": ["trees", "flowers"],
            },
        )

        self.assertRedirects(response, reverse("user_profile", args=["green_friend"]))
        user.refresh_from_db()
        user.profile.refresh_from_db()
        self.assertEqual(user.username, "green_friend")
        self.assertEqual(user.profile.interests, ["trees", "flowers"])
        self.assertEqual(user.profile.bio, "Growing native trees.")

    def test_username_availability_is_case_insensitive_and_allows_current_user(self):
        user = self.make_user("GreenFriend")
        self.make_user("OtherGardener")
        self.client.force_login(user)

        same_user = self.client.get(
            reverse("username_available"), {"username": user.username}
        )
        another_user = self.client.get(
            reverse("username_available"), {"username": "OTHERGARDENER"}
        )
        invalid_handle = self.client.get(
            reverse("username_available"), {"username": "two words"}
        )

        self.assertTrue(same_user.json()["available"])
        self.assertFalse(another_user.json()["available"])
        self.assertFalse(invalid_handle.json()["available"])

    def test_follow_creates_notification_and_can_be_removed(self):
        follower = self.make_user("first-gardener")
        target = self.make_user("second-gardener")
        self.client.force_login(follower)
        url = reverse("toggle_follow", args=[target.username])

        created = self.client.post(url)
        removed = self.client.post(url)

        self.assertEqual(created.status_code, 200)
        self.assertTrue(created.json()["following"])
        self.assertEqual(created.json()["follower_count"], 1)
        self.assertEqual(removed.status_code, 200)
        self.assertFalse(removed.json()["following"])
        self.assertFalse(UserFollow.objects.exists())
        self.assertEqual(
            Notification.objects.filter(user=target, notification_type="follow").count(), 1
        )

    def test_follow_desired_state_is_idempotent_and_returns_both_counts(self):
        follower = self.make_user("idempotent-follower")
        target = self.make_user("idempotent-target")
        self.client.force_login(follower)
        url = reverse("toggle_follow", args=[target.username])

        first_follow = self.client.post(url, {"following": "true"})
        repeated_follow = self.client.post(url, {"following": "true"})
        followed_relationship_count = UserFollow.objects.count()
        first_unfollow = self.client.post(url, {"following": "false"})
        repeated_unfollow = self.client.post(url, {"following": "false"})

        self.assertEqual(first_follow.status_code, 200)
        self.assertEqual(first_follow.json()["follower_count"], 1)
        self.assertEqual(first_follow.json()["following_count"], 1)
        self.assertTrue(repeated_follow.json()["following"])
        self.assertEqual(repeated_follow.json()["follower_count"], 1)
        self.assertEqual(followed_relationship_count, 1)
        self.assertEqual(UserFollow.objects.count(), 0)
        self.assertFalse(first_unfollow.json()["following"])
        self.assertFalse(repeated_unfollow.json()["following"])
        self.assertEqual(
            Notification.objects.filter(
                user=target, notification_type="follow"
            ).count(),
            1,
        )

    def test_follow_rejects_self_follow(self):
        user = self.make_user("solo-gardener")
        self.client.force_login(user)

        response = self.client.post(reverse("toggle_follow", args=[user.username]))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(UserFollow.objects.exists())

    def test_logged_out_follow_returns_json_401_and_profile_login_sheet(self):
        target = self.make_user("public-follow-target")
        url = reverse("toggle_follow", args=[target.username])

        response = self.client.post(url, HTTP_ACCEPT="application/json")
        profile = self.client.get(reverse("user_profile", args=[target.username]))

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["login_required"], True)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertContains(profile, "follow-login-sheet")
        self.assertContains(profile, "Log in to follow this grower")
        self.assertContains(profile, "next=")

        self.client.cookies["django_language"] = "bn"
        bangla_profile = self.client.get(
            reverse("user_profile", args=[target.username])
        )
        self.assertContains(bangla_profile, "এই বাগানপ্রেমীকে অনুসরণ করতে লগ ইন করুন")

    def test_follow_button_has_csrf_token_for_ajax_request(self):
        follower = self.make_user("csrf-follower")
        target = self.make_user("csrf-target")
        client = Client(enforce_csrf_checks=True)
        client.force_login(follower)
        client.get(reverse("user_profile", args=[target.username]))
        csrf_token = client.cookies["csrftoken"].value

        response = client.post(
            reverse("toggle_follow", args=[target.username]),
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["following"])

    def test_password_reset_flow_has_named_routes(self):
        self.make_user("password-gardener")

        response = self.client.post(
            reverse("password_reset"), {"email": "password-gardener@example.com"}
        )

        self.assertRedirects(response, reverse("password_reset_done"))

    def test_email_login_is_case_insensitive_and_rejects_external_next_url(self):
        user = self.make_user("email-login-gardener", "gardener@example.com")

        response = self.client.post(
            reverse("login"),
            {
                "email": "GARDENER@example.com",
                "password": "A-strong-garden-password-42!",
                "remember_me": "on",
                "next": "https://attacker.example/",
            },
        )

        self.assertRedirects(response, reverse("tree_list"))
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertEqual(response.wsgi_request.user.pk, user.pk)

    def test_service_worker_is_served_from_root_scope(self):
        response = self.client.get(reverse("service_worker"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/javascript")
        self.assertTrue(response["Cache-Control"].startswith("max-age=0"))
        self.assertContains(response, 'const CACHE_NAME = "tree-garden-v17"')
        self.assertContains(response, '"/static/trees/bootstrap.min.css?v=2"')
        self.assertContains(response, '"/static/trees/footer.css?v=8"')
        self.assertContains(response, '"/static/trees/custom-overrides.css?v=10"')
        self.assertContains(response, '"/static/trees/page-navigation.js?v=2"')
        self.assertContains(response, '"/static/trees/image-upload.js?v=1"')
        self.assertContains(response, '"/static/trees/navigation.css?v=3"')
        self.assertContains(response, '"/static/trees/motion.css?v=4"')
        self.assertContains(response, '"/static/trees/appearance.css?v=2"')
        self.assertContains(response, '"/static/trees/motion.js?v=2"')

    def test_offline_page_cache_opt_in_is_limited_to_anonymous_requests(self):
        anonymous = self.client.get(reverse("tree_list"))
        user = self.make_user("signed-in-gardener")
        self.client.force_login(user)
        authenticated = self.client.get(reverse("tree_list"))

        self.assertEqual(anonymous["X-Public-Offline-Cacheable"], "true")
        self.assertNotIn("X-Public-Offline-Cacheable", authenticated)


class SectionPerformanceTests(TestCase):
    def test_recent_challenge_counts_are_annotated(self):
        challenge = DailyChallenge.objects.create(
            date=timezone.localdate() - timedelta(days=1),
            title="Counted challenge",
            description="A recent challenge",
            challenge_type="daily",
        )
        for username in ("challenge-grower-a", "challenge-grower-b"):
            user = User.objects.create_user(username=username)
            ChallengeParticipation.objects.create(challenge=challenge, user=user)

        response = self.client.get(reverse("daily_challenges"))

        recent = next(
            item for item in response.context["recent_challenges"] if item.pk == challenge.pk
        )
        self.assertEqual(recent.participant_count, 2)


class EngagementEngineTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="engagement-user", password="test-password"
        )

    def make_achievement(self, slug, metric):
        return Achievement.objects.create(
            slug=slug,
            name=slug.replace("-", " ").title(),
            description="Test achievement",
            criteria={"metric": metric, "threshold": 1},
            points=1,
        )

    def test_streak_advances_and_uses_one_monthly_freeze(self):
        first_day = date(2025, 1, 31)
        second_day = date(2025, 2, 2)

        record_activity(self.user, "post", day=first_day)
        streak = record_activity(self.user, "post", day=second_day)

        self.assertEqual(streak.current_post, 2)
        self.assertEqual(streak.longest_post, 2)
        self.assertEqual(streak.freeze_available, 0)
        self.assertEqual(streak.freeze_month, date(2025, 2, 1))

        repeated = record_activity(self.user, "post", day=second_day)
        self.assertEqual(repeated.current_post, 2)

    def test_login_signal_records_daily_login_streak(self):
        self.assertTrue(self.client.login(username="engagement-user", password="test-password"))

        streak = UserStreak.objects.get(user=self.user)
        self.assertEqual(streak.current_login, 1)
        self.assertEqual(streak.last_login_date, timezone.localdate())

    def test_owner_achievements_update_after_comments_reactions_and_planted_pledges(self):
        owner = self.user
        actor = User.objects.create_user(
            username="engagement-actor", password="test-password"
        )
        tree = Tree.objects.create(
            user=owner,
            name="Oak",
            species="Oak",
            date_planted=date(2025, 1, 1),
        )
        comment_badge = self.make_achievement("test-comments", "post_comments")
        reaction_badge = self.make_achievement(
            "test-reactions", "max_post_reactions"
        )
        pledge_badge = self.make_achievement("test-pledges", "post_pledges")
        self.client.force_login(actor)

        self.client.post(
            reverse("react_or_comment"),
            {
                "form_type": "comment",
                "tree_id": tree.pk,
                "comment_text": "Growing well!",
            },
        )
        self.assertIsNotNone(
            UserAchievement.objects.get(
                user=owner, achievement=comment_badge
            ).unlocked_at
        )

        self.client.post(
            reverse("react_or_comment"),
            {
                "form_type": "react",
                "tree_id": tree.pk,
                "reaction_type": "care",
                "intensity": "1",
            },
        )
        self.assertIsNotNone(
            UserAchievement.objects.get(
                user=owner, achievement=reaction_badge
            ).unlocked_at
        )

        pledge = Pledge.objects.create(
            user=actor, source_post=tree, species="Oak"
        )
        self.client.post(
            reverse("update_pledge_status", args=[pledge.pk]),
            {"status": "planted"},
        )
        self.assertIsNotNone(
            UserAchievement.objects.get(
                user=owner, achievement=pledge_badge
            ).unlocked_at
        )

    def test_weekly_challenge_does_not_count_toward_daily_challenge_badge(self):
        badge = self.make_achievement("test-daily-challenges", "challenges")
        weekly = DailyChallenge.objects.create(
            date=date(2025, 1, 6),
            title="Weekly",
            description="A weekly challenge",
            challenge_type="weekly",
        )
        ChallengeParticipation.objects.create(challenge=weekly, user=self.user)

        update_achievement_progress(self.user)
        record = UserAchievement.objects.get(user=self.user, achievement=badge)
        self.assertEqual(record.progress, 0)
        self.assertIsNone(record.unlocked_at)

    def test_scheduled_posts_publish_and_start_post_streak(self):
        publish_at = timezone.now() - timedelta(minutes=1)
        tree = Tree.objects.create(
            user=self.user,
            name="Scheduled tree",
            date_planted=date(2025, 1, 1),
            publication_status="scheduled",
            scheduled_publish_at=publish_at,
        )

        self.assertEqual(publish_scheduled_posts(), 1)

        tree.refresh_from_db()
        self.assertEqual(tree.publication_status, "published")
        self.assertIsNotNone(tree.published_at)
        self.assertEqual(UserStreak.objects.get(user=self.user).current_post, 1)

    def test_draft_is_visible_only_on_its_owner_profile(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("add_tree"),
            {
                "name": "Private sapling",
                "species": "Oak",
                "date_planted": "2025-01-01",
                "caption": "Still growing",
                "save_as_draft": "on",
            },
        )
        tree = Tree.objects.get(name="Private sapling")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(tree.publication_status, "draft")
        owner_profile = self.client.get(
            reverse("user_profile", args=[self.user.username])
        )
        self.assertIn(tree, owner_profile.context["posts"])
        self.assertContains(owner_profile, "Draft")
        self.assertEqual(self.client.get(reverse("tree_detail", args=[tree.pk])).status_code, 200)

        self.client.logout()
        public_profile = self.client.get(
            reverse("user_profile", args=[self.user.username])
        )
        self.assertNotIn(tree, public_profile.context["posts"])
        other_user = User.objects.create_user(
            username="other-profile-viewer", password="test-password"
        )
        self.client.force_login(other_user)
        self.assertEqual(
            self.client.get(reverse("tree_detail", args=[tree.pk])).status_code, 404
        )

    def test_post_media_and_hashtags_are_saved_and_searchable(self):
        media_directory = tempfile.TemporaryDirectory()
        self.addCleanup(media_directory.cleanup)
        image_buffer = BytesIO()
        Image.new("RGB", (16, 16), "green").save(image_buffer, format="JPEG")
        with override_settings(MEDIA_ROOT=media_directory.name):
            self.client.force_login(self.user)
            response = self.client.post(
                reverse("add_tree"),
                {
                    "name": "Community oak",
                    "species": "Oak",
                    "date_planted": "2025-01-01",
                    "caption": "Growing together #NativeTrees",
                    "extra_images": [
                        SimpleUploadedFile(
                            "leaf.jpg",
                            image_buffer.getvalue(),
                            content_type="image/jpeg",
                        )
                    ],
                },
            )
            tree = Tree.objects.get(name="Community oak")
            self.assertEqual(response.status_code, 302)
            self.assertEqual(
                TreeMedia.objects.filter(tree=tree, media_type="image").count(), 1
            )
            self.assertTrue(
                TreeHashtag.objects.filter(tree=tree, tag="nativetrees").exists()
            )

        self.client.logout()
        search_response = self.client.get(reverse("search"), {"q": "#NativeTrees"})
        self.assertEqual(search_response.status_code, 200)
        self.assertContains(search_response, "Oak")

    @override_settings(CRON_SECRET="cron-test-secret")
    def test_daily_engagement_cron_requires_bearer_secret(self):
        url = reverse("daily_engagement_cron")
        unauthorized = self.client.get(url)
        self.assertEqual(unauthorized.status_code, 401)

        with patch(
            "trees.daily_jobs.run_daily_engagement",
            return_value={"published_posts": 0, "challenge_id": 1, "reminders": 0},
        ) as run_job:
            authorized = self.client.get(
                url, HTTP_AUTHORIZATION="Bearer cron-test-secret"
            )

        self.assertEqual(authorized.status_code, 200)
        self.assertTrue(authorized.json()["success"])
        run_job.assert_called_once_with()


class SEOAndShareMetadataTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="seo-grower", password="test-password")
        self.tree = Tree.objects.create(
            user=self.owner,
            name="Rain tree",
            species="Samanea saman",
            caption="A shade tree planted beside the school.",
            location="Dhaka",
            date_planted=date(2025, 6, 1),
            publication_status="published",
            moderation_status="visible",
        )

    def test_home_has_localized_metadata_and_organization_json_ld(self):
        response = self.client.get(reverse("home"), {"lang": "en"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<meta name="description"')
        self.assertContains(response, '<meta property="og:type" content="website">')
        self.assertContains(response, '<meta name="twitter:card" content="summary_large_image">')
        self.assertContains(response, '<link rel="canonical"')
        self.assertContains(response, 'hreflang="en"')
        self.assertContains(response, 'hreflang="bn"')
        self.assertContains(response, '"@type": "Organization"')
        self.assertGreaterEqual(len(response.context["seo"]["description"]), 120)
        self.assertLessEqual(len(response.context["seo"]["description"]), 155)

        bangla = self.client.get(reverse("home"), {"lang": "bn"})
        self.assertEqual(bangla.context["seo"]["locale"], "bn_BD")
        self.assertIn("গাছ লাগান", bangla.context["seo"]["description"])
        self.assertGreaterEqual(len(bangla.context["seo"]["description"]), 120)
        self.assertLessEqual(len(bangla.context["seo"]["description"]), 155)

    def test_published_tree_story_is_public_but_private_care_data_is_not(self):
        source = BytesIO()
        Image.new("RGB", (48, 48), "#dc2626").save(source, format="PNG")
        self.tree.image.save(
            "seo-share.png",
            ContentFile(source.getvalue()),
            save=True,
        )
        self.addCleanup(self.tree.image.delete, save=False)
        self.tree.health_logs.create(
            date=date(2025, 6, 2),
            health_status="Healthy",
            notes="Private watering notes",
        )
        self.tree.tasks.create(
            task_type="Watering",
            scheduled_date=date(2025, 6, 3),
        )
        response = self.client.get(reverse("tree_detail", args=[self.tree.pk]), {"lang": "en"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A shade tree planted beside the school.")
        self.assertNotContains(response, "Private watering notes")
        self.assertNotContains(response, "Watering")
        self.assertNotContains(response, 'name="comment_text"')
        self.assertContains(response, '<meta property="og:type" content="article">')
        self.assertContains(response, '"@type": "Article"')
        self.assertIn("share/tree/", response.context["seo"]["image"])
        comment_response = self.client.post(
            reverse("tree_detail", args=[self.tree.pk]),
            {"form_type": "comment", "comment_text": "A public comment"},
        )
        self.assertEqual(comment_response.status_code, 302)
        self.assertTrue(comment_response["Location"].startswith(reverse("login")))
        self.assertEqual(self.tree.comments.count(), 0)

        image_url = urlsplit(response.context["seo"]["image"])
        image_response = self.client.get(f"{image_url.path}?{image_url.query}")
        self.assertEqual(image_response.status_code, 200)
        self.assertEqual(image_response["Content-Type"], "image/png")
        self.assertEqual(image_response["X-Robots-Tag"], "noindex, nofollow")
        with Image.open(BytesIO(image_response.content)) as card:
            self.assertEqual(card.size, (1200, 630))
            self.assertEqual(card.getpixel((20, 20)), (220, 38, 38))
        bangla_image = self.client.get(
            f"{image_url.path}?{image_url.query}&lang=bn"
        )
        self.assertNotEqual(image_response.content, bangla_image.content)

        self.tree.moderation_status = "hidden"
        self.tree.save(update_fields=["moderation_status"])
        self.assertEqual(
            self.client.get(reverse("tree_detail", args=[self.tree.pk])).status_code,
            404,
        )

    def test_profile_share_card_and_public_sitemap(self):
        profile_response = self.client.get(
            reverse("user_profile", args=[self.owner.username]),
            {"lang": "en"},
        )
        self.assertEqual(profile_response.status_code, 200)
        self.assertIn("share/profile/", profile_response.context["seo"]["image"])
        profile_image_url = urlsplit(profile_response.context["seo"]["image"])
        image_response = self.client.get(
            f"{profile_image_url.path}?{profile_image_url.query}"
        )
        self.assertEqual(image_response.status_code, 200)
        with Image.open(BytesIO(image_response.content)) as card:
            self.assertEqual(card.size, (1200, 630))

        sitemap = self.client.get(reverse("sitemap"))
        self.assertEqual(sitemap.status_code, 200)
        self.assertContains(sitemap, f"/{self.tree.pk}/?lang=en")
        self.assertContains(sitemap, f"/u/{self.owner.username}/?lang=en")
        self.assertNotContains(sitemap, "/settings/")

        robots = self.client.get(reverse("robots_txt"))
        self.assertEqual(robots.status_code, 200)
        self.assertContains(robots, f"Sitemap: {settings.CANOPY_SITE_URL}/sitemap.xml")
        self.assertContains(robots, "Disallow: /settings/")

    def test_favicon_and_manifest_reference_real_png_icons(self):
        icon_directory = Path(settings.BASE_DIR) / "trees" / "static" / "trees" / "icons"
        for filename, dimensions in (
            ("icon-32.png", (32, 32)),
            ("apple-touch-icon.png", (180, 180)),
            ("icon-192.png", (192, 192)),
            ("icon-512.png", (512, 512)),
            ("canopy-social.png", (1200, 630)),
        ):
            with Image.open(icon_directory / filename) as icon:
                self.assertEqual(icon.size, dimensions)
        from .social_cards import _font

        self.assertIsNotNone(_font(24).getmask("বাংলা").getbbox())
        manifest = (icon_directory.parent / "manifest.webmanifest").read_text(encoding="utf-8")
        self.assertIn("icon-192.png", manifest)
        self.assertIn("icon-512.png", manifest)

    def test_authentication_and_logged_in_pages_are_not_indexable(self):
        login_page = self.client.get(reverse("login"))
        self.assertContains(login_page, '<meta name="robots" content="noindex,nofollow">')

        self.client.force_login(self.owner)
        settings_page = self.client.get(reverse("settings"))
        self.assertEqual(settings_page.status_code, 200)
        self.assertContains(settings_page, '<meta name="robots" content="noindex,nofollow">')


@override_settings(
    CANOPY_FEATURE_FLAGS={"marketplace": False, "grove": True, "leaderboard": True}
)
class PublicPreviewNavigationTests(TestCase):
    def test_guest_previews_are_public_and_keep_the_requested_login_destination(self):
        for route_name in ("discover", "daily_challenges", "leaderboard", "grove:workspace"):
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertNotEqual(response.status_code, 302)

        leaderboard = self.client.get(reverse("leaderboard"))
        self.assertContains(leaderboard, "Log in to join")
        self.assertContains(leaderboard, "next=/leaderboard/")
        self.assertTrue(leaderboard.context["seo"]["indexable"])

        discover = self.client.get(reverse("discover"))
        self.assertContains(discover, "next=/discover/")

        challenges = self.client.get(reverse("daily_challenges"))
        self.assertContains(challenges, "next=/challenges/")

        grove = self.client.get(reverse("grove:workspace"))
        self.assertContains(grove, "Illustrative screen")
        self.assertContains(grove, "next=/grove/")
        self.assertTrue(grove.context["seo"]["indexable"])

    def test_guest_and_member_bottom_navigation_have_their_own_actions(self):
        guest_response = self.client.get(reverse("home"))
        guest_html = guest_response.content.decode()
        guest_nav = guest_html.split('canopy-bottom-nav--logged-out', 1)[1].split("</nav>", 1)[0]
        for label in ("Explore", "Discover", "Challenges", "Log in"):
            self.assertIn(label, guest_nav)
        for label in ("Alerts", "Profile", "Create"):
            self.assertNotIn(label, guest_nav)
        self.assertNotIn("canopy-post-backdrop", guest_html)
        self.assertNotIn(reverse("grove_market:listings"), guest_html)

        member = User.objects.create_user(username="nav-member", password="test-password")
        self.client.force_login(member)
        member_response = self.client.get(reverse("tree_list"))
        member_html = member_response.content.decode()
        member_nav = member_html.split('<nav class="canopy-bottom-nav"', 1)[1].split("</nav>", 1)[0]
        for label in ("Home", "Discover", "Create", "Alerts", "Profile"):
            self.assertIn(label, member_nav)
        self.assertIn('data-post-open', member_html)
        self.assertContains(member_response, reverse("log_care"))
        self.assertNotIn("Community</a>", member_nav)

    def test_preview_navigation_and_language_control_render_in_bangla(self):
        response = self.client.get(reverse("discover"), {"lang": "bn"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "অন্বেষণ")
        self.assertContains(response, "চ্যালেঞ্জ")
        self.assertContains(response, 'aria-label="ভাষা"')
        self.assertContains(response, "একসঙ্গে বেড়ে ওঠে সুন্দর ভবিষ্যৎ।")

    def test_command_suggestions_cover_public_records_and_guest_actions(self):
        gardener = User.objects.create_user(
            username="mango-grower",
            first_name="Mango",
            password="test-password",
        )
        Tree.objects.create(
            user=gardener,
            name="Schoolyard Mango",
            species="Mango",
            date_planted=date(2025, 6, 1),
            publication_status="published",
            moderation_status="visible",
        )

        response = self.client.get(
            reverse("command_suggestions"),
            {"q": "Mango"},
        )
        self.assertEqual(response.status_code, 200)
        groups = {group["label"]: group["items"] for group in response.json()["groups"]}
        self.assertEqual(groups["Trees"][0]["title"], "Schoolyard Mango")
        self.assertEqual(groups["People"][0]["title"], "Mango")
        self.assertEqual(groups["Species"][0]["title"], "Mango")

        actions = self.client.get(reverse("command_suggestions")).json()["groups"]
        action_items = {
            item["title"]: item
            for group in actions
            for item in group["items"]
        }
        self.assertEqual(
            parse_qs(urlsplit(action_items["Log watering"]["url"]).query)["next"],
            [reverse("log_care")],
        )
        self.assertEqual(
            parse_qs(urlsplit(action_items["Add a tree"]["url"]).query)["next"],
            [reverse("add_tree")],
        )
        self.assertEqual(action_items["Switch theme"]["action"], "theme")

    @override_settings(
        CANOPY_FEATURE_FLAGS={
            "marketplace": False,
            "grove": False,
            "leaderboard": False,
        }
    )
    def test_feature_flags_hide_navigation_and_return_404_for_direct_routes(self):
        for route_name in ("leaderboard", "grove:workspace", "grove_market:listings"):
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 404)

        home = self.client.get(reverse("home"))
        self.assertNotContains(home, reverse("leaderboard"))
        self.assertNotContains(home, reverse("grove:workspace"))
        self.assertNotContains(home, reverse("grove_market:listings"))

    @override_settings(
        CANOPY_FEATURE_FLAGS={
            "marketplace": True,
            "grove": True,
            "leaderboard": True,
        }
    )
    def test_feature_flags_can_enable_marketplace_and_include_public_pages_in_sitemap(self):
        home = self.client.get(reverse("home"))
        self.assertContains(home, reverse("grove_market:listings"))

        sitemap = self.client.get(reverse("sitemap"))
        self.assertContains(sitemap, "/market/?lang=en")
        self.assertContains(sitemap, "/leaderboard/?lang=en")
        self.assertContains(sitemap, "/grove/?lang=en")

    def test_login_returns_to_preview_after_authentication(self):
        gardener = User.objects.create_user(
            username="returning-grower",
            email="returning@example.com",
            password="test-password",
        )
        response = self.client.post(
            reverse("login"),
            {
                "email": gardener.email,
                "password": "test-password",
                "next": reverse("daily_challenges"),
            },
        )
        self.assertRedirects(response, reverse("daily_challenges"))

    def test_log_care_selector_requires_login_and_lists_only_the_current_users_trees(self):
        response = self.client.get(reverse("log_care"))
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('log_care')}",
        )

        owner = User.objects.create_user(username="care-owner", password="test-password")
        other = User.objects.create_user(username="care-other", password="test-password")
        owned_tree = Tree.objects.create(
            user=owner,
            name="My mango",
            date_planted=date(2025, 6, 1),
        )
        Tree.objects.create(
            user=other,
            name="Someone else’s tree",
            date_planted=date(2025, 6, 1),
        )
        self.client.force_login(owner)
        response = self.client.get(reverse("log_care"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "My mango")
        self.assertNotContains(response, "Someone else’s tree")
        self.assertContains(response, reverse("add_health_log", args=[owned_tree.pk]))
