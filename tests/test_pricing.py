import json
import unittest
from pathlib import Path

import pricing


def usage(inp=0, out=0, cache_read=0, cache_write=0):
    return {"calls": 1, "input": inp, "output": out,
            "cache_read": cache_read, "cache_write": cache_write}


class PricingTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        self.p = pricing.load(self.root / "pricing.json")

    def test_normalize(self):
        self.assertEqual(pricing.normalize("openai-codex/gpt-6.2-astra"), "gpt-6.2-astra")
        self.assertEqual(pricing.normalize("z-ai/glm-5.3"), "glm-5.3")
        self.assertEqual(pricing.normalize("anthropic/claude-sonnet-5-5"), "claude-sonnet-5-5")

    def test_known_price_matches_omp(self):
        agent = {"tokens": {"total": 27208}, "models": {
            "opencode-go/deepseek-v4.1-flash": usage(26_312_000, 256_000, 640_000)}}
        result = pricing.estimate(agent, self.p)
        self.assertAlmostEqual(result["usd"], 4.10, places=2)
        self.assertEqual(result["coverage"], 1.0)

    def test_unknown_model_falls_back(self):
        agent = {"tokens": {"total": 1_000_000}, "models": {
            "totally-unknown-model": usage(1_000_000)}}
        result = pricing.estimate(agent, self.p)
        self.assertGreater(result["usd"], 0)
        self.assertLess(result["coverage"], 1.0)
        self.assertTrue(result["missing"])

    def test_empty(self):
        result = pricing.estimate({"tokens": {}, "models": {}}, self.p)
        self.assertEqual(result["usd"], 0)
        self.assertEqual(result["coverage"], 0)


if __name__ == "__main__":
    unittest.main()
