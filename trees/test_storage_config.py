from django.test import SimpleTestCase

from trees.storage import SUPABASE_S3_CLIENT_CONFIG, UniqueUploadS3Storage


class SupabaseS3StorageConfigTests(SimpleTestCase):
    def test_storage_uses_path_addressing_without_optional_request_checksums(self):
        storage = UniqueUploadS3Storage(
            bucket_name="test-bucket",
            endpoint_url="https://project-ref.storage.supabase.co/storage/v1/s3",
            region_name="ap-northeast-1",
            access_key="test-access-key",
            secret_key="test-secret-key",
        )
        client_config = storage.connection.meta.client.meta.config

        self.assertIs(storage.client_config, SUPABASE_S3_CLIENT_CONFIG)
        self.assertEqual(client_config.s3["addressing_style"], "path")
        self.assertEqual(
            client_config.request_checksum_calculation,
            "when_required",
        )
