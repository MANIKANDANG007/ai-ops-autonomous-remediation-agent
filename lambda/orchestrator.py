
import json
import logging
import os
import re
from datetime import datetime, timezone
from functools import lru_cache

import boto3
from botocore.exceptions import ClientError

try:
    from anthropic import Anthropic
except ImportError:  # pragma: no cover - runtime dependency in Lambda package
    Anthropic = None

logger = logging.getLogger()
logger.setLevel(logging.INFO)

APPROVED_DOCUMENTS = {
    "disk_cleanup": "AWSProd-DiskCleanupSafe",
    "log_rotation": "AWSProd-ForceLogRotation",
    "cache_flush": "AWSProd-FlushAppCache",
}

INSTANCE_ID_PATTERN = re.compile(r"^i-[a-z0-9]{8,17}$")
MODEL_NAME = os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest")
CONFIDENCE_THRESHOLD = float(os.getenv("REMEDIATION_CONFIDENCE_THRESHOLD", "0.75"))


@lru_cache(maxsize=1)
def get_ssm_client():
    return boto3.client("ssm")


@lru_cache(maxsize=1)
def get_ec2_client():
    return boto3.client("ec2")


@lru_cache(maxsize=1)
def get_anthropic_client():
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key or Anthropic is None:
        return None
    return Anthropic(api_key=api_key)


def lambda_handler(event, context):
    request_id = getattr(context, "aws_request_id", "unknown")
    log_event("event_received", request_id=request_id, event=event)

    try:
        alarm = parse_alarm(event)
        instance_id = alarm["instance_id"]

        verify_instance_is_managed(instance_id)
        system_state = gather_system_state(instance_id, alarm)
        decision = decide_remediation(alarm, system_state)

        if decision["action"] != "remediate":
            log_event("decision_escalated", request_id=request_id, decision=decision)
            return response(202, "Escalated to human", alarm=alarm, decision=decision)

        document_name = APPROVED_DOCUMENTS.get(decision["document_key"])
        if not document_name:
            raise ValueError(f"Unsupported remediation document key: {decision['document_key']}")

        command_id = execute_ssm_document(instance_id, document_name, alarm)
        rollback_plan = build_rollback_plan(decision, alarm, command_id)
        log_event(
            "remediation_executed",
            request_id=request_id,
            instance_id=instance_id,
            document=document_name,
            command_id=command_id,
            rollback_plan=rollback_plan,
        )
        return response(
            200,
            "Remediation triggered",
            alarm=alarm,
            decision=decision,
            command_id=command_id,
            rollback_plan=rollback_plan,
        )
    except (ValueError, KeyError) as exc:
        log_event("input_validation_error", request_id=request_id, error=str(exc))
        return response(400, "Invalid alarm payload", error=str(exc))
    except ClientError as exc:
        log_event("aws_api_error", request_id=request_id, error=str(exc))
        return response(502, "AWS API error while processing remediation", error=str(exc))
    except Exception as exc:  # noqa: BLE001
        log_event("unexpected_error", request_id=request_id, error=str(exc))
        return response(500, "Unhandled error during remediation", error=str(exc))


def parse_alarm(event):
    detail = event.get("detail", {})
    alarm_name = detail.get("alarmName", "unknown-alarm")
    state = detail.get("state", {})
    severity = state.get("value", "UNKNOWN")
    event_timestamp = event.get("time", datetime.now(timezone.utc).isoformat())

    instance_id = extract_instance_id(detail)
    if not instance_id:
        raise ValueError("Unable to determine instance id from alarm event payload")
    if not INSTANCE_ID_PATTERN.match(instance_id):
        raise ValueError(f"Invalid EC2 instance id format: {instance_id}")

    return {
        "alarm_name": alarm_name,
        "instance_id": instance_id,
        "timestamp": event_timestamp,
        "state": severity,
    }


def extract_instance_id(detail):
    configuration = detail.get("configuration", {})
    metrics = configuration.get("metrics", [])

    for metric in metrics:
        metric_stat = metric.get("metricStat", {})
        metric_dimensions = metric_stat.get("metric", {}).get("dimensions", {})
        if "InstanceId" in metric_dimensions:
            return metric_dimensions["InstanceId"]

        expression_dimensions = metric.get("metric", {}).get("dimensions", {})
        if "InstanceId" in expression_dimensions:
            return expression_dimensions["InstanceId"]

    trigger_dimensions = detail.get("trigger", {}).get("dimensions", [])
    for item in trigger_dimensions:
        if item.get("name") == "InstanceId":
            return item.get("value")

    return None


def gather_system_state(instance_id, alarm):
    return {
        "instance_id": instance_id,
        "alarm_name": alarm["alarm_name"],
        "alarm_state": alarm["state"],
    }


def decide_remediation(alarm, _system_state):
    baseline = rule_based_decision(alarm)
    if baseline["action"] != "remediate":
        baseline["decision_source"] = "rules"
        baseline["confidence"] = 1.0
        return baseline

    ai_candidate = ai_assisted_decision(alarm, baseline)
    if ai_candidate["action"] == "remediate" and ai_candidate.get("confidence", 0) >= CONFIDENCE_THRESHOLD:
        return ai_candidate

    return {
        "action": "escalate",
        "reason": (
            f"Confidence below threshold ({ai_candidate.get('confidence', 0):.2f} < {CONFIDENCE_THRESHOLD:.2f}) "
            f"or remediation not approved by policy."
        ),
        "decision_source": ai_candidate.get("decision_source", "rules"),
        "candidate_decision": ai_candidate,
    }


def rule_based_decision(alarm):
    name = alarm["alarm_name"].lower()
    if "disk" in name:
        document_key = "disk_cleanup"
    elif "log" in name:
        document_key = "log_rotation"
    elif "cache" in name:
        document_key = "cache_flush"
    else:
        return {"action": "escalate", "reason": f"No approved mapping for alarm: {alarm['alarm_name']}"}

    return {
        "action": "remediate",
        "document_key": document_key,
        "severity": "high" if alarm.get("state") == "ALARM" else "medium",
        "confidence": 0.85,
        "decision_source": "rules",
    }


def ai_assisted_decision(alarm, baseline):
    client = get_anthropic_client()
    if client is None:
        return baseline

    try:
        ai_output = invoke_claude_decision(client, alarm, baseline)
    except Exception as exc:  # noqa: BLE001
        log_event("ai_decision_fallback", error=str(exc))
        return baseline

    action = ai_output.get("action", baseline["action"])
    confidence = clamp_confidence(safe_float(ai_output.get("confidence"), baseline.get("confidence", 0.0)))

    if action == "escalate":
        return {
            "action": "escalate",
            "reason": ai_output.get("reason", "Escalated by model decision"),
            "decision_source": "ai",
            "confidence": confidence,
        }

    document_key = ai_output.get("document_key", baseline.get("document_key"))
    if document_key not in APPROVED_DOCUMENTS:
        return {
            "action": "escalate",
            "reason": f"Model suggested unapproved document key: {document_key}",
            "decision_source": "ai",
            "confidence": confidence,
        }

    return {
        "action": action,
        "document_key": document_key,
        "severity": baseline["severity"],
        "confidence": confidence,
        "decision_source": "ai",
        "reason": ai_output.get("reason", "AI-assisted decision"),
    }


def invoke_claude_decision(client, alarm, baseline):
    prompt = {
        "task": "Decide whether automated remediation should run.",
        "policy": {
            "allowed_actions": ["remediate", "escalate"],
            "approved_document_keys": list(APPROVED_DOCUMENTS.keys()),
            "default_decision": baseline,
            "response_contract": {
                "action": "remediate|escalate",
                "document_key": "one approved key when remediating",
                "confidence": "number between 0 and 1",
                "reason": "brief reason",
            },
        },
        "alarm": alarm,
    }

    result = client.messages.create(
        model=MODEL_NAME,
        max_tokens=250,
        temperature=0,
        messages=[
            {
                "role": "user",
                "content": (
                    "Return only valid JSON matching response_contract. "
                    f"Input:\n{json.dumps(prompt)}"
                ),
            }
        ],
    )

    text = "".join(getattr(block, "text", "") for block in result.content if getattr(block, "type", "") == "text")
    return json.loads(text)


def build_rollback_plan(decision, alarm, command_id):
    if decision.get("document_key") == "disk_cleanup":
        return {
            "trigger": "Disk cleanup side-effect detected",
            "steps": [
                f"Inspect command output for {command_id} in SSM Run Command history.",
                "If service impact detected, restart affected service and clear temp files only.",
                f"Re-check alarm {alarm['alarm_name']} metrics and open incident for manual rollback.",
            ],
        }
    return {
        "trigger": "Unexpected remediation impact",
        "steps": [
            f"Inspect command output for {command_id} and validate app health.",
            "Escalate to on-call and revert application change through standard runbook.",
        ],
    }


def safe_float(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def clamp_confidence(value):
    return max(0.0, min(1.0, value))


def verify_instance_is_managed(instance_id):
    response = get_ec2_client().describe_instances(InstanceIds=[instance_id])
    reservations = response.get("Reservations", [])
    instances = [i for reservation in reservations for i in reservation.get("Instances", [])]
    if not instances:
        raise ValueError(f"Instance not found: {instance_id}")


def execute_ssm_document(instance_id, document_name, alarm):
    response = get_ssm_client().send_command(
        InstanceIds=[instance_id],
        DocumentName=document_name,
        Comment=f"Triggered by alarm {alarm['alarm_name']} at {alarm['timestamp']}",
        TimeoutSeconds=600,
    )
    return response["Command"]["CommandId"]


def log_event(event_type, **kwargs):
    message = {"event_type": event_type, **kwargs}
    logger.info(json.dumps(message, default=str))


def response(status_code, message, **kwargs):
    return {
        "statusCode": status_code,
        "body": json.dumps({"message": message, **kwargs}),
    }
