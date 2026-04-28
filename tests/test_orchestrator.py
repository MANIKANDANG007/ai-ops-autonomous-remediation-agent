import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "lambda")))
import orchestrator  # noqa: E402


class OrchestratorTests(unittest.TestCase):
    def test_parse_alarm_extracts_instance_from_metric_dimensions(self):
        event = {
            "time": "2026-04-28T00:00:00Z",
            "detail": {
                "alarmName": "prod-disk-usage-high",
                "state": {"value": "ALARM"},
                "configuration": {
                    "metrics": [
                        {
                            "metricStat": {
                                "metric": {
                                    "dimensions": {"InstanceId": "i-1234567890abcdef0"}
                                }
                            }
                        }
                    ]
                },
            },
        }

        alarm = orchestrator.parse_alarm(event)

        self.assertEqual(alarm["instance_id"], "i-1234567890abcdef0")
        self.assertEqual(alarm["alarm_name"], "prod-disk-usage-high")
        self.assertEqual(alarm["state"], "ALARM")

    def test_decide_remediation_maps_disk_alarm(self):
        decision = orchestrator.decide_remediation(
            {
                "alarm_name": "prod-disk-usage-high",
                "instance_id": "i-1234567890abcdef0",
                "timestamp": "2026-04-28T00:00:00Z",
                "state": "ALARM",
            },
            {},
        )

        self.assertEqual(decision["action"], "remediate")
        self.assertEqual(decision["document_key"], "disk_cleanup")

    def test_decide_remediation_escalates_unknown_alarm(self):
        decision = orchestrator.decide_remediation(
            {
                "alarm_name": "prod-cpu-usage-high",
                "instance_id": "i-1234567890abcdef0",
                "timestamp": "2026-04-28T00:00:00Z",
                "state": "ALARM",
            },
            {},
        )

        self.assertEqual(decision["action"], "escalate")
        self.assertIn("No approved mapping", decision["reason"])

    def test_decide_remediation_escalates_when_confidence_below_threshold(self):
        alarm = {
            "alarm_name": "prod-disk-usage-high",
            "instance_id": "i-1234567890abcdef0",
            "timestamp": "2026-04-28T00:00:00Z",
            "state": "ALARM",
        }
        with mock.patch.object(
            orchestrator,
            "ai_assisted_decision",
            return_value={
                "action": "remediate",
                "document_key": "disk_cleanup",
                "confidence": 0.20,
                "decision_source": "ai",
            },
        ), mock.patch.object(orchestrator, "CONFIDENCE_THRESHOLD", 0.75):
            decision = orchestrator.decide_remediation(alarm, {})

        self.assertEqual(decision["action"], "escalate")
        self.assertIn("Confidence below threshold", decision["reason"])

    def test_ai_assisted_decision_falls_back_to_baseline_on_model_failure(self):
        baseline = {
            "action": "remediate",
            "document_key": "disk_cleanup",
            "severity": "high",
            "confidence": 0.85,
            "decision_source": "rules",
        }
        alarm = {
            "alarm_name": "prod-disk-usage-high",
            "instance_id": "i-1234567890abcdef0",
            "timestamp": "2026-04-28T00:00:00Z",
            "state": "ALARM",
        }

        with mock.patch.object(orchestrator, "get_anthropic_client", return_value=object()), mock.patch.object(
            orchestrator, "invoke_claude_decision", side_effect=RuntimeError("model failed")
        ):
            decision = orchestrator.ai_assisted_decision(alarm, baseline)

        self.assertEqual(decision, baseline)


if __name__ == "__main__":
    unittest.main()
