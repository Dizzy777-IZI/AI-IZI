import unittest

from gmgn_browser_session import validate_gmgn_url


class GMGNUrlValidationTests(unittest.TestCase):
    def test_accepts_exact_gmgn_https_host(self):
        url = "https://gmgn.ai/profile/example?chain=sol"
        self.assertEqual(validate_gmgn_url(url), url)

    def test_accepts_explicit_default_https_port(self):
        url = "https://gmgn.ai:443/monitor?chain=sol"
        self.assertEqual(validate_gmgn_url(url), url)

    def test_rejects_plain_http(self):
        with self.assertRaises(ValueError):
            validate_gmgn_url("http://gmgn.ai/monitor")

    def test_rejects_lookalike_domain(self):
        with self.assertRaises(ValueError):
            validate_gmgn_url("https://gmgn.ai.attacker.example/")

    def test_rejects_subdomain(self):
        with self.assertRaises(ValueError):
            validate_gmgn_url("https://login.gmgn.ai/")

    def test_rejects_url_userinfo(self):
        with self.assertRaises(ValueError):
            validate_gmgn_url("https://user:password@gmgn.ai/")

    def test_rejects_nonstandard_port(self):
        with self.assertRaises(ValueError):
            validate_gmgn_url("https://gmgn.ai:8443/")


if __name__ == "__main__":
    unittest.main()
