import importlib
import sys
import types
import unittest
from datetime import date
from unittest.mock import patch

from constants import QUESTIONNAIRE_DEFAULTS
from llm.prompts import LLM_SYSTEM_RECOMMENDED_PVMAPS_CONFIG_PROMPT
from llm.recommendation_context import (
    build_retrieval_queries,
    build_run_context,
    merge_retrieved_chunks,
)


def chunk(name, page=1):
    return {"text": f"text {name}", "metadata": {"title": name, "page": page}}


class RunContextTests(unittest.TestCase):
    def test_solar_only(self):
        self.assertEqual(build_run_context(), {"analysis": "solar"})

    def test_crop_run_includes_crop_date_and_goal(self):
        context = build_run_context(
            "maize", date(2024, 5, 15), {"project_goal": "farm and power"}
        )
        self.assertEqual(context["analysis"], "solar_and_crop")
        self.assertEqual(context["crop"], "maize")
        self.assertEqual(context["sowing_date"], "2024-05-15")
        self.assertEqual(context["project_goal"], "farm and power")


class QueryTests(unittest.TestCase):
    def test_queries_target_design_topics_for_the_crop(self):
        queries = build_retrieval_queries({"crop": "maize"}, "estimate my yield")
        self.assertTrue(any("maize" in q and "pitch" in q for q in queries))
        self.assertTrue(any("albedo" in q for q in queries))
        self.assertEqual(queries[-1], "estimate my yield")

    def test_no_message_no_raw_query(self):
        queries = build_retrieval_queries({}, None)
        self.assertEqual(len(queries), 3)


class MergeTests(unittest.TestCase):
    def test_interleaves_and_dedupes(self):
        merged = merge_retrieved_chunks(
            [[chunk("a"), chunk("b")], [chunk("a"), chunk("c")]], limit=10
        )
        self.assertEqual([c["metadata"]["title"] for c in merged], ["a", "b", "c"])

    def test_limit(self):
        results = [[chunk(f"q{i}-{j}") for j in range(4)] for i in range(4)]
        self.assertEqual(len(merge_retrieved_chunks(results, limit=6)), 6)

    def test_empty(self):
        self.assertEqual(merge_retrieved_chunks([]), [])
        self.assertEqual(merge_retrieved_chunks([[], []]), [])


class PromptTests(unittest.TestCase):
    def test_stale_crop_rule_is_gone(self):
        prompt = LLM_SYSTEM_RECOMMENDED_PVMAPS_CONFIG_PROMPT
        self.assertNotIn("Do not claim crop yield, cost, profit, or payback is modeled.", prompt)
        self.assertIn("solar_and_crop", prompt)
        self.assertIn("Run context", prompt)


class RecommenderInputTests(unittest.TestCase):
    def test_run_context_is_in_the_prompt(self):
        client = types.ModuleType("llm.client")
        captured = {}

        def fake_call(messages, api_key):
            captured["messages"] = messages
            return '{"pvmaps_inputs": {}}'

        client.call_llm = fake_call
        with patch.dict(sys.modules, {"llm.client": client}):
            sys.modules.pop("llm.recommended_pvmaps_config", None)
            module = importlib.import_module("llm.recommended_pvmaps_config")
            module.generate_recommended_pvmaps_config(
                "key", run_context={"analysis": "solar_and_crop", "crop": "maize"}
            )
        user_text = captured["messages"][1]["content"]
        self.assertIn("Run context", user_text)
        self.assertIn('"crop": "maize"', user_text)


class ServiceFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        client = types.ModuleType("llm.client")
        client.call_llm = lambda *args, **kwargs: "Explanation"
        runner = types.ModuleType("models.pvmaps.matlab_runner")
        runner.run_pvmaps = lambda *args, **kwargs: {}
        with patch.dict(sys.modules, {"llm.client": client, "models.pvmaps.matlab_runner": runner}):
            cls.service = importlib.import_module("services.pvmaps_estimate_service")

    def test_retrieval_runs_each_query_and_survives_failures(self):
        calls = []

        def fake_retrieve(source, query, n_results=3):
            calls.append(query)
            if "albedo" in query:
                raise RuntimeError("one collection broke")
            return [chunk(query[:20])]

        with patch.object(self.service, "retrieve_for_source", side_effect=fake_retrieve):
            result = self.service.retrieve_recommendation_context(
                {}, "my message", {"crop": "maize"}
            )
        self.assertEqual(len(calls), 4)
        self.assertEqual(len(result), 3)

    def test_crop_run_passes_crop_context_to_recommender(self):
        values = dict(QUESTIONNAIRE_DEFAULTS)
        candidate = {
            "pvmaps_inputs": values,
            "justifications": {field: "x" for field in values},
        }
        state = {"chat_messages": []}
        combined = {"pv": {"yearly_yield": 1.0}, "crop": {
            "mean_grain_yield_t_ha": 5.0, "maturity_date": "2024-09-01"}}
        with patch.object(self.service, "retrieve_recommendation_context", return_value=[]), \
             patch.object(self.service, "generate_recommended_pvmaps_config", return_value=candidate) as generate, \
             patch.object(self.service, "run_combined_estimate", return_value=combined), \
             patch.object(self.service, "log_simulation_run"):
            self.assertTrue(self.service.run_recommended_pvmaps_estimate(
                state, "unused", {"latitude": 40, "longitude": -86},
                crop="maize", sowing_date=date(2024, 5, 15),
            ))
        context = generate.call_args.kwargs["run_context"]
        self.assertEqual(context["analysis"], "solar_and_crop")
        self.assertEqual(context["crop"], "maize")


if __name__ == "__main__":
    unittest.main()
