
import unittest

from core.security import (
    validate_panel_url,
    validate_customer_id,
)


class TestPanelURLSecurity(unittest.TestCase):

    def test_http_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_panel_url(
                "http://example.com"
            )

    def test_embedded_credentials_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_panel_url(
                "https://admin:password@example.com"
            )

    def test_query_string_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_panel_url(
                "https://example.com/panel?token=123"
            )

    def test_fragment_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_panel_url(
                "https://example.com/panel#admin"
            )

    def test_invalid_port_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_panel_url(
                "https://example.com:99999"
            )

    def test_unsupported_port_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_panel_url(
                "https://example.com:1234"
            )

    def test_empty_url_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_panel_url("")


class TestCustomerIDValidation(unittest.TestCase):

    def test_valid_customer_id(self):
        result = validate_customer_id(
            "customer-123"
        )

        self.assertEqual(
            result,
            "customer-123"
        )

    def test_empty_customer_id_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_customer_id("")

    def test_non_string_customer_id_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_customer_id(123)

    def test_long_customer_id_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_customer_id(
                "a" * 129
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
  
