import unittest

from src.models.source_attribution import SOURCE_NAMES, attribute_sources


class SourceAttributionTests(unittest.TestCase):
    def test_percentages_are_exactly_100(self):
        result = attribute_sources(
            {
                "pm2_5": 45.8,
                "pm10": 105.2,
                "nitrogen_dioxide": 9.3,
                "sulphur_dioxide": 37.1,
                "carbon_monoxide": 562.0,
                "dust": 117.0,
            }
        )

        self.assertEqual(set(result.percentages), set(SOURCE_NAMES))
        self.assertEqual(sum(result.percentages.values()), 100.0)
        self.assertIn(result.dominant_source, SOURCE_NAMES)

    def test_missing_measurements_use_equal_fallback(self):
        result = attribute_sources({})

        self.assertEqual(sum(result.percentages.values()), 100.0)
        self.assertEqual(set(result.percentages.values()), {25.0})
        self.assertIn("equal fallback", result.justification)

    def test_satellite_fire_signal_increases_biomass_score(self):
        observations = {
            "pm2_5": 20,
            "pm10": 25,
            "nitrogen_dioxide": 5,
            "sulphur_dioxide": 2,
            "carbon_monoxide": 1800,
            "dust": 2,
        }
        without_satellite = attribute_sources(observations)
        with_satellite = attribute_sources(
            observations,
            {"hotspot_count": 8, "frp_sum_mw": 250},
        )

        self.assertGreater(
            with_satellite.percentages["Biomass/Open Burning"],
            without_satellite.percentages["Biomass/Open Burning"],
        )
        self.assertIn("NASA FIRMS", with_satellite.justification)

    def test_invalid_values_do_not_produce_nan(self):
        result = attribute_sources(
            {
                "pm2_5": -1,
                "pm10": "not-a-number",
                "nitrogen_dioxide": None,
                "sulphur_dioxide": float("nan"),
            }
        )

        self.assertEqual(sum(result.percentages.values()), 100.0)
        self.assertTrue(all(value >= 0 for value in result.percentages.values()))

    def test_missing_satellite_caps_proxy_confidence(self):
        result = attribute_sources(
            {
                "pm2_5": 31.7,
                "pm10": 31.7,
                "nitrogen_dioxide": 14.2,
                "sulphur_dioxide": 6.9,
                "carbon_monoxide": 486,
                "dust": 0,
            },
            {"available": False, "reason": "NASA_FIRMS_MAP_KEY is not configured"},
        )

        self.assertLessEqual(result.confidence, 0.55)
        self.assertIn("Satellite corroboration unavailable", " ".join(result.evidence))


if __name__ == "__main__":
    unittest.main()