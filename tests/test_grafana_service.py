import unittest
from unittest.mock import patch

from configuration.app_config import GrafanaConfig
from services.grafana_service import Dashboard, GrafanaService


class GrafanaServiceAuthTest(unittest.TestCase):
    def setUp(self) -> None:
        config = GrafanaConfig(
            width="800",
            height="600",
            timeout="30",
            timezone="UTC",
            org_id="1",
            tmp_dir="tmp",
            dashboards_path="data/dashboards.json",
            async_enabled=False,
            max_workers="4",
            dark_chart_theme=False,
        )
        self.service = GrafanaService(config)
        self.dashboard = Dashboard(
            name="main",
            grafana_url="https://grafana.example.com",
            dashboard_uid="abc",
            dashboard_slug="main",
            panels=[],
        )

    def test_empty_token_falls_back_to_complete_basic_auth(self) -> None:
        with (
            patch(
                "services.grafana_service.get_grafana_token_for_dashboard",
                return_value="",
            ),
            patch(
                "services.grafana_service.get_grafana_username_for_dashboard",
                return_value="user",
            ),
            patch(
                "services.grafana_service.get_grafana_password_for_dashboard",
                return_value="password",
            ),
            patch("services.grafana_service.requests.get") as get,
        ):
            self.service._download_panel_image("https://grafana.example.com/render", self.dashboard)

        get.assert_called_once()
        call_kwargs = get.call_args.kwargs
        self.assertNotIn("headers", call_kwargs)
        self.assertEqual(call_kwargs["auth"].username, "user")
        self.assertEqual(call_kwargs["auth"].password, "password")

    def test_incomplete_basic_auth_is_not_sent(self) -> None:
        with (
            patch(
                "services.grafana_service.get_grafana_token_for_dashboard",
                return_value=None,
            ),
            patch(
                "services.grafana_service.get_grafana_username_for_dashboard",
                return_value="user",
            ),
            patch(
                "services.grafana_service.get_grafana_password_for_dashboard",
                return_value=None,
            ),
            patch("services.grafana_service.requests.get") as get,
        ):
            self.service._download_panel_image("https://grafana.example.com/render", self.dashboard)

        get.assert_called_once()
        self.assertIsNone(get.call_args.kwargs["auth"])

    def test_non_empty_token_uses_bearer_auth(self) -> None:
        with (
            patch(
                "services.grafana_service.get_grafana_token_for_dashboard",
                return_value="token",
            ),
            patch("services.grafana_service.requests.get") as get,
        ):
            self.service._download_panel_image("https://grafana.example.com/render", self.dashboard)

        get.assert_called_once_with(
            url="https://grafana.example.com/render",
            timeout=30.0,
            stream=True,
            headers={"Authorization": "Bearer token"},
        )


if __name__ == "__main__":
    unittest.main()
