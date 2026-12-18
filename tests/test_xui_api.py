
import unittest
from unittest.mock import MagicMock, patch

from core.xui_api import (
    XUIClient,
    XUIError,
    XUISecurityError,
)


class XUIClientTests(unittest.TestCase):

    def setUp(self):
        self.validation_result = {
            "url": "https://panel.example.com:2053",
            "hostname": "panel.example.com",
            "port": 2053,
            "resolved_ips": ["93.184.216.34"],
        }

        self.validation_patch = patch(
            "core.xui_api.validate_panel_url",
            return_value=self.validation_result,
        )

        self.validation_patch.start()
        self.addCleanup(self.validation_patch.stop)

        self.client = XUIClient(
            base_url="https://panel.example.com:2053",
            username="test-user",
            password="test-password",
        )

        self.client._check_dns = MagicMock()

    def tearDown(self):
        self.client.close()

    def make_response(
        self,
        status_code=200,
        content=b'{"success":true}',
        content_type="application/json",
    ):
        response = MagicMock()

        response.status_code = status_code
        response.headers = {
            "Content-Type": content_type,
            "Content-Length": str(len(content)),
        }

        response.iter_content.return_value = [content]

        return response

    def test_successful_https_request(self):
        response = self.make_response()

        self.client.session.request = MagicMock(
            return_value=response
        )

        result = self.client.request(
            "GET",
            "panel/api/inbounds/list",
        )

        self.assertEqual(result["status_code"], 200)
        self.assertEqual(
            result["body"],
            b'{"success":true}',
        )

        self.client.session.request.assert_called_once()

        kwargs = self.client.session.request.call_args.kwargs

        self.assertTrue(kwargs["verify"])
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(
            kwargs["url"],
            "https://panel.example.com:2053/panel/api/inbounds/list",
        )

    def test_external_url_is_blocked(self):
        with self.assertRaises(XUISecurityError):
            self.client.request(
                "GET",
                "https://attacker.example/api",
            )

    def test_path_traversal_is_blocked(self):
        with self.assertRaises(XUISecurityError):
            self.client.request(
                "GET",
                "../admin",
            )

    def test_redirect_is_blocked(self):
        response = self.make_response(
            status_code=302,
            content=b"",
        )

        self.client.session.request = MagicMock(
            return_value=response
        )

        with self.assertRaises(XUISecurityError):
            self.client.request(
                "GET",
                "panel/api/inbounds/list",
            )

        response.close.assert_called()

    def test_large_content_length_is_blocked(self):
        response = self.make_response(
            content=b"x",
        )

        response.headers["Content-Length"] = str(
            3 * 1024 * 1024
        )

        self.client.session.request = MagicMock(
            return_value=response
        )

        with self.assertRaises(XUIError):
            self.client.request(
                "GET",
                "panel/api/inbounds/list",
            )

        response.close.assert_called()

    def test_response_stream_limit_is_enforced(self):
        response = self.make_response(
            content=b"",
        )

        response.headers.pop("Content-Length")

        response.iter_content.return_value = [
            b"x" * (2 * 1024 * 1024),
            b"x",
        ]

        self.client.session.request = MagicMock(
            return_value=response
        )

        with self.assertRaises(XUIError):
            self.client.request(
                "GET",
                "panel/api/inbounds/list",
            )

        response.close.assert_called()


if __name__ == "__main__":
    unittest.main()
      
