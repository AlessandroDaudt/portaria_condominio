import importlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path


class FakeSession:
    def get_inputs(self):
        return [type("Input", (), {"name": "image_tensor:0"})()]


class VisionWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.update(
            {
                "APP_ENV": "testing",
                "FLASK_SECRET_KEY": "vision-test-secret-key-with-32-characters",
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
        cls.worker = importlib.import_module("vision_worker")

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="portaria-vision-test-"))

    def tearDown(self):
        shutil.rmtree(self.directory, ignore_errors=True)

    @staticmethod
    def vehicle_outputs():
        # SSD-MobileNet returns: count, boxes(top/left/bottom/right), scores, classes.
        return [
            [[2]],
            [[[0.10, 0.10, 0.70, 0.40], [0.0, 0.0, 0.9, 0.9]]],
            [[0.91, 0.99]],
            [[3, 1]],  # car, person
        ]

    def test_extracts_only_vehicles_inside_zone(self):
        zone = [[0.0, 0.0], [0.6, 0.0], [0.6, 1.0], [0.0, 1.0]]
        detections = self.worker.extract_detections(self.vehicle_outputs(), (100, 100), zone)
        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0].label, "car")
        self.assertAlmostEqual(detections[0].confidence, 0.91)
        self.assertEqual(detections[0].bounding_box, (10.0, 10.0, 40.0, 70.0))

    def test_detector_keeps_cpu_session_and_input_name(self):
        detector = self.worker.OnnxVehicleDetector(session=FakeSession())
        self.assertEqual(detector.input_name, "image_tensor:0")

    def test_discovers_only_current_camera_images(self):
        (self.directory / "camera_1.jpg").write_bytes(b"one")
        (self.directory / "camera_17.jpg").write_bytes(b"seventeen")
        (self.directory / "camera_bad.jpg").write_bytes(b"ignore")
        (self.directory / "alerts.jpg").write_bytes(b"ignore")
        discovered = self.worker.discover_camera_images(self.directory)
        self.assertEqual([channel for channel, _ in discovered], [1, 17])

    def test_parse_zones_rejects_invalid_coordinates(self):
        with self.assertRaises(RuntimeError):
            self.worker.parse_zones('{"1":[[0,0],[2,0],[0,1]]}')


if __name__ == "__main__":
    unittest.main()
