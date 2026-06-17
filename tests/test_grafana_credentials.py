import unittest
from unittest.mock import patch

from configuration import credentials


class FakeKeyring:
    def __init__(self) -> None:
        self.passwords: dict[tuple[str, str], str] = {}

    def get_password(self, service_name: str, key: str) -> str | None:
        return self.passwords.get((service_name, key))

    def set_password(self, service_name: str, key: str, value: str) -> None:
        self.passwords[(service_name, key)] = value

    def delete_password(self, service_name: str, key: str) -> None:
        self.passwords.pop((service_name, key), None)


class GrafanaCredentialsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.keyring = FakeKeyring()
        self.keyring_patch = patch.object(credentials, "keyring", self.keyring)
        self.keyring_patch.start()

    def tearDown(self) -> None:
        self.keyring_patch.stop()

    def _stored_value(self, dashboard_key: str, field: str) -> str | None:
        return self.keyring.get_password(
            credentials.SERVICE_NAME,
            credentials._grafana_dashboard_cred_key(dashboard_key, field),
        )

    def test_empty_values_clear_fields_and_unregister_dashboard(self) -> None:
        credentials.set_grafana_dashboard_credentials(
            "main",
            token="token",
            username="user",
            password="password",
        )

        credentials.set_grafana_dashboard_credentials(
            "main",
            token="",
            username="",
            password="",
        )

        self.assertIsNone(self._stored_value("main", "API_TOKEN"))
        self.assertIsNone(self._stored_value("main", "USERNAME"))
        self.assertIsNone(self._stored_value("main", "PASSWORD"))
        self.assertIsNone(
            self.keyring.get_password(
                credentials.SERVICE_NAME,
                credentials.GRAFANA_DASHBOARD_REGISTRY,
            )
        )

    def test_empty_password_keeps_dashboard_registered_when_other_fields_remain(self) -> None:
        credentials.set_grafana_dashboard_credentials(
            "main",
            token="token",
            username="user",
            password="password",
        )

        credentials.set_grafana_dashboard_credentials(
            "main",
            token="token",
            username="user",
            password="",
        )

        self.assertEqual(self._stored_value("main", "API_TOKEN"), "token")
        self.assertEqual(self._stored_value("main", "USERNAME"), "user")
        self.assertIsNone(self._stored_value("main", "PASSWORD"))
        self.assertEqual(
            self.keyring.get_password(
                credentials.SERVICE_NAME,
                credentials.GRAFANA_DASHBOARD_REGISTRY,
            ),
            "main",
        )


if __name__ == "__main__":
    unittest.main()
