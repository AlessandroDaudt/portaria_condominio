import importlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path


class FakeResponse:
    def __init__(self, content=b"new-image"):
        self.content = content

    def raise_for_status(self):
        return None


class CameraSnapshotServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.update(
            {
                "APP_ENV": "testing",
                "FLASK_SECRET_KEY": "camera-test-secret-key-with-32-characters",
                "TRUSTED_HOSTS": "localhost",
                "DATABASE_URL": "sqlite:///:memory:",
                "REDIS_URL": "redis://127.0.0.1:63999/0?socket_connect_timeout=0.2",
                "REQUIRE_REDIS": "false",
                "ASYNC_GATE_OPERATIONS": "false",
                "DVR_SCHEME": "http",
                "DVR_IP": "127.0.0.1",
                "DVR_PORT": "80",
                "DVR_USER": "test-device-user",
                "DVR_PASS": "test-device-password",
                "USE_SELENIUM_LOGIN": "false",
            }
        )
        cls.service = importlib.import_module("camera_snapshot_service")

    def setUp(self):
        self.output_dir = Path(tempfile.mkdtemp(prefix="portaria-share-test-"))

    def tearDown(self):
        shutil.rmtree(self.output_dir, ignore_errors=True)

    def test_replaces_existing_image_atomically(self):
        destination = self.output_dir / "camera_7.jpg"
        destination.write_bytes(b"old-image")

        result = self.service.fetch_and_store_camera_snapshot(
            7,
            self.output_dir,
            request_get=lambda *args, **kwargs: FakeResponse(),
        )

        self.assertEqual(result, destination)
        self.assertEqual(destination.read_bytes(), b"new-image")
        self.assertEqual(list(self.output_dir.glob("*.tmp")), [])

    def test_keeps_previous_image_when_capture_fails(self):
        destination = self.output_dir / "camera_7.jpg"
        destination.write_bytes(b"old-image")

        def failed_request(*args, **kwargs):
            raise OSError("camera unavailable")

        with self.assertRaises(OSError):
            self.service.fetch_and_store_camera_snapshot(
                7,
                self.output_dir,
                request_get=failed_request,
            )

        self.assertEqual(destination.read_bytes(), b"old-image")
        self.assertEqual(list(self.output_dir.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
