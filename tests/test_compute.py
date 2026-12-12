import unittest

import compute
from sources.common import new_agent


def agent(**kw):
    a = new_agent(True)
    a.update(kw)
    a["tokens"] = {"input": 100, "output": 10, "cache_read": 1000,
                   "cache_write": 0, "total": 1110}
    a["models"] = {"gpt-6.2-astra": {"calls": 2, "input": 100, "output": 10,
                                     "cache_read": 1000, "cache_write": 0,
                                     "cost": None}}
    a["days"] = {"2026-05-30": {"sessions": 1, "turns": 1, "tools": 1, "tokens": 100},
                 "2026-05-31": {"sessions": 1, "turns": 1, "tools": 0, "tokens": 100}}
    a["months"] = {"2026-05": {"sessions": 2, "turns": 2, "tokens": 200}}
    a["hours"] = [0] * 24
    a["hours"][14] = 5
    a["tools"] = {"read": 10, "bash": 3}
    return a


class ComputeTest(unittest.TestCase):
    def raw(self):
        return {
            "meta": {"login": "tester", "name": "Тест", "year": 2026,
                     "tz": "Europe/Moscow", "generated_at": "2026-12-11T21:00:00+03:00",
                     "sources": {"omp": True}, "coverage": {"omp": {"first": "2026-05-30",
                                                                    "last": "2026-05-31"}}},
            "agents": {"omp": agent(sessions=2, turns=2, calls=2, subagents=1,
                                     auto_sessions=1, cost=1.5),
                       "codex": agent(sessions=1, turns=1, calls=1, subagents=3)},
            "github": {"merged": 10, "aiPairs": 7, "aiShare": 70, "reviews": 3,
                        "ships": 2, "aiComments": 5, "written": 6},
        }

    def test_totals_and_schema(self):
        data = compute.build(self.raw())
        self.assertEqual(data["totals"]["sessions"], 3)
        self.assertEqual(data["totals"]["turns"], 3)
        self.assertEqual(data["totals"]["tokens"]["total"], 2220)
        self.assertEqual(len(data["badges"]), 15)
        self.assertTrue(data["persona"]["title"])
        self.assertEqual(data["github"]["aiShare"], 70)
        self.assertIsNone(data["auto"]["calls"])
        self.assertEqual([m["month"] for m in data["months"]], list(range(1, 13)))

    def test_no_data_does_not_crash(self):
        data = compute.build({"meta": {"login": "x", "year": 2026}, "agents": {}})
        self.assertEqual(data["totals"]["sessions"], 0)
        self.assertEqual(data["persona"]["title"], "Эльф-мастер")
        self.assertEqual(data["badges"][-1]["id"], "collector")

    def test_cursor_without_turns_not_in_cast(self):
        cursor = new_agent(True)
        cursor["days"] = {"2026-02-27": {"sessions": 0, "turns": 0, "tools": 0, "tokens": 0}}
        raw = self.raw()
        raw["agents"]["cursor"] = cursor
        data = compute.build(raw)
        self.assertFalse(data["agents"]["cursor"]["present"])


if __name__ == "__main__":
    unittest.main()
