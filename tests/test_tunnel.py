import unittest

from tunnel import extract_public_url


class TunnelTests(unittest.TestCase):
    def test_extract_public_url_from_cloudflared_output(self):
        line = "INF +--------------------------------------------------------------------------------------------+ https://abc-123.trycloudflare.com"

        self.assertEqual(extract_public_url(line), "https://abc-123.trycloudflare.com")

    def test_extract_public_url_returns_empty_string_when_missing(self):
        self.assertEqual(extract_public_url("waiting for connection"), "")

    def test_extract_public_url_ignores_cloudflare_api_endpoint(self):
        line = "INF Requesting new quick Tunnel on trycloudflare.com https://api.trycloudflare.com"

        self.assertEqual(extract_public_url(line), "")


if __name__ == "__main__":
    unittest.main()
