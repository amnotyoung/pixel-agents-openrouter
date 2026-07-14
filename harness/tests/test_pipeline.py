import json
import tempfile
import unittest
from pathlib import Path

from complaint_harness.llm import MockBackend
from complaint_harness.models import Complaint
from complaint_harness.pipeline import ComplaintHarness


class PipelineTests(unittest.TestCase):
    def test_mock_run_executes_validation_and_repair(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            harness = ComplaintHarness(MockBackend(), runs_dir=temp_dir, max_revisions=2)
            run = harness.run(
                [
                    Complaint(
                        "T-001",
                        "처리 절차 문의",
                        "신청한 민원의 처리 기준과 제출 자료를 자세히 알려주세요.",
                    )
                ]
            )

            result = run.results[0]
            self.assertEqual(result.status, "passed")
            self.assertEqual(result.revision_count, 1)
            self.assertTrue(result.quality and result.quality.passed)
            self.assertTrue((run.run_dir / "manifest.json").exists())
            self.assertTrue((run.run_dir / "events.jsonl").exists())
            self.assertTrue((run.run_dir / "results.json").exists())

            events = [
                json.loads(line)
                for line in (run.run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            validation_states = [
                event["status"] for event in events if event["stage"] == "validate"
            ]
            self.assertEqual(validation_states, ["failed", "passed"])

    def test_invalid_input_is_rejected_without_llm_calls(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            run = ComplaintHarness(MockBackend(), runs_dir=temp_dir).run(
                [Complaint("", "", "짧음")]
            )
            self.assertEqual(run.results[0].status, "rejected")
            self.assertEqual(run.results[0].agent_outputs, {})


if __name__ == "__main__":
    unittest.main()
