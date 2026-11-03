import unittest
import warnings
from unittest.mock import Mock, patch

from src.ingestion.legacy_openaq import LegacyOpenAQClient


class LegacyOpenAQTests(unittest.TestCase):
    def test_constructor_emits_deprecation_warning(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            LegacyOpenAQClient()

        self.assertTrue(any(item.category is DeprecationWarning for item in caught))

    @patch("src.ingestion.legacy_openaq.requests.get")
    def test_fetch_returns_payload_with_strict_timeout(self, get):
        response = Mock()
        response.json.return_value = {"results": []}
        get.return_value = response

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            result = LegacyOpenAQClient().fetch_nearest_station(17.385, 78.4867)

        self.assertEqual(result, {"results": []})
        get.assert_called_once()
        self.assertEqual(get.call_args.kwargs["timeout"], 5.0)

    @patch("src.ingestion.legacy_openaq.requests.get", side_effect=TimeoutError("offline"))
    def test_fetch_fails_closed(self, get):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            result = LegacyOpenAQClient().fetch_nearest_station(17.385, 78.4867)

        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()