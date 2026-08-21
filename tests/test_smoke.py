import importlib
import os
import unittest


class ApplicationSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._env = {
            "APP_ENV": "testing",
            "FLASK_SECRET_KEY": "test-secret-key-with-at-least-32-characters",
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
        cls._previous = {key: os.environ.get(key) for key in cls._env}
        os.environ.update(cls._env)
        cls.proxy = importlib.import_module("proxy")
        cls.client = cls.proxy.app.test_client()

    @classmethod
    def tearDownClass(cls):
        for key, value in cls._previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_liveness_endpoint_does_not_require_dependencies(self):
        response = self.client.get("/health/live")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_readiness_reports_database_and_optional_redis(self):
        response = self.client.get("/health/ready")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["checks"]["database"])
        self.assertFalse(body["checks"]["redis"])

    def test_protected_api_requires_authentication(self):
        response = self.client.get("/api/session-data")
        self.assertEqual(response.status_code, 401)

    def test_vision_alert_api_requires_authentication(self):
        response = self.client.get("/api/alerts")
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
