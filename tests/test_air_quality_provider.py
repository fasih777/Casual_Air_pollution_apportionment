import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

import requests

from src.ingestion.air_quality_provider import (
    AirQualityProviderError,
    DataStalenessError,
    OpenMeteoAirQualityProvider,
)


class FakeCurrent:
    def __init__(self, timestamp, values):
        self.timestamp = timestamp
        self.values = values

    def Time(self):
        return self.timestamp

    def Variables(self, index):
        variable = Mock()
        variable.Value.return_value = self.values[index]
        return variable


class FakeResponse:
    Latitude = lambda self: 28.6
    Longitude = lambda self: 77.2

    def __init__(self, current):
        self.current = current

    def Current(self):
        return self.current


class AirQualityProviderTests(unittest.TestCase):
    def setUp(self):
        self.provider = OpenMeteoAirQualityProvider(
            cache_name=":memory:",
            max_allowed_staleness_seconds=7200,
        )

    def test_parses_current_values_into_normalized_schema(self):
        timestamp = datetime.now(timezone.utc).timestamp()
        response = FakeResponse(FakeCurrent(timestamp, [100, 20, 40, 10, 2, 300, 5]))
        self.provider.client.weather_api = Mock(return_value=[response])

        result = self.provider.fetch_live_air_quality(28.6, 77.2)

        self.assertEqual(result["us_aqi"], 100.0)
        self.assertEqual(result["nitrogen_dioxide"], 10.0)
        self.assertEqual(result["carbon_monoxide"], 300.0)

    def test_rejects_stale_observation(self):
        old_timestamp = datetime.now(timezone.utc).timestamp() - 7201
        response = FakeResponse(FakeCurrent(old_timestamp, [100] * 7))
        self.provider.client.weather_api = Mock(return_value=[response])

        with self.assertRaises(DataStalenessError):
            self.provider.fetch_live_air_quality(28.6, 77.2)

    def test_wraps_timeout(self):
        self.provider.client.weather_api = Mock(side_effect=requests.exceptions.Timeout())

        with self.assertRaises(AirQualityProviderError):
            self.provider.fetch_live_air_quality(28.6, 77.2)

    def test_rejects_invalid_coordinates_before_network_call(self):
        self.provider.client.weather_api = Mock()

        with self.assertRaises(ValueError):
            self.provider.fetch_live_air_quality(91, 77.2)
        self.provider.client.weather_api.assert_not_called()


if __name__ == "__main__":
    unittest.main()