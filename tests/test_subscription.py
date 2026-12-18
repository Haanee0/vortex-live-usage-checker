
import base64
import unittest

from core.subscription import (
    decode_subscription,
    parse_subscription,
)


class SubscriptionParserTests(unittest.TestCase):

    def test_parse_vless(self):
        data = "vless://test-id@example.com:443#Test"

        result = parse_subscription(data)

        self.assertEqual(result["total_configs"], 1)
        self.assertEqual(result["configs"][0]["protocol"], "VLESS")

    def test_parse_vmess(self):
        data = "vmess://eyJ2IjoiMiJ9"

        result = parse_subscription(data)

        self.assertEqual(result["total_configs"], 1)
        self.assertEqual(result["configs"][0]["protocol"], "VMESS")

    def test_parse_trojan(self):
        data = "trojan://password@example.com:443#Test"

        result = parse_subscription(data)

        self.assertEqual(result["total_configs"], 1)
        self.assertEqual(result["configs"][0]["protocol"], "TROJAN")

    def test_parse_shadowsocks(self):
        data = "ss://YWVzLTI1Ni1nY206cGFzcw@example.com:443#Test"

        result = parse_subscription(data)

        self.assertEqual(result["total_configs"], 1)
        self.assertEqual(result["configs"][0]["protocol"], "SS")

    def test_parse_multiple_configs(self):
        data = "\n".join([
            "vless://id@example.com:443",
            "trojan://password@example.com:443",
            "ss://method@example.com:443",
        ])

        result = parse_subscription(data)

        self.assertEqual(result["total_configs"], 3)

    def test_decode_base64_subscription(self):
        original = "vless://id@example.com:443"
        encoded = base64.b64encode(
            original.encode("utf-8")
        ).decode("ascii")

        decoded = decode_subscription(encoded)

        self.assertEqual(decoded, original)

    def test_empty_subscription(self):
        result = parse_subscription("")

        self.assertEqual(result["total_configs"], 0)
        self.assertEqual(result["configs"], [])

    def test_invalid_subscription_type(self):
        with self.assertRaises(ValueError):
            decode_subscription(None)

    def test_invalid_base64(self):
        with self.assertRaises(ValueError):
            decode_subscription("%%%invalid-base64%%%")

    def test_unsupported_protocol_is_ignored(self):
        result = parse_subscription(
            "http://example.com/config"
        )

        self.assertEqual(result["total_configs"], 0)


if __name__ == "__main__":
    unittest.main()
  
