import unittest

from termux.azer_bridge_agent import validate_api_base


class TermuxAgentConfigTests(unittest.TestCase):
    def setUp(self):
        self.allowed = {"azer-api-41i7.onrender.com"}

    def test_accepts_pinned_https_origin(self):
        self.assertEqual(
            validate_api_base("https://azer-api-41i7.onrender.com/", self.allowed),
            "https://azer-api-41i7.onrender.com",
        )

    def test_rejects_unapproved_host(self):
        with self.assertRaises(ValueError):
            validate_api_base("https://attacker.example", self.allowed)

    def test_rejects_http_and_custom_ports(self):
        for url in (
            "http://azer-api-41i7.onrender.com",
            "https://azer-api-41i7.onrender.com:8443",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_api_base(url, self.allowed)

    def test_rejects_credentials_query_fragment_and_path(self):
        urls = (
            "https://user:pass@azer-api-41i7.onrender.com",
            "https://azer-api-41i7.onrender.com/?token=leak",
            "https://azer-api-41i7.onrender.com/#fragment",
            "https://azer-api-41i7.onrender.com/api",
        )
        for url in urls:
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_api_base(url, self.allowed)


if __name__ == "__main__":
    unittest.main()
