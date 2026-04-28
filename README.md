
# AI Ops Autonomous Remediation Agent (Production-Ready)

End-to-end AIOps system using AWS + Claude for autonomous incident response.

## Stack
- AWS Lambda
- AWS Systems Manager (SSM)
- Amazon CloudWatch + EventBridge
- Claude (Anthropic)

## Features
- Event-driven remediation
- AI-based diagnosis
- IAM guardrails
- SSM-based safe execution
- Audit logging

## Quick Start

```bash
cd terraform
terraform init
terraform apply \
  -var="anthropic_api_key=YOUR_KEY" \
  -var="monitored_instance_id=i-xxxxxxxxxxxxxxxxx"
```

## Architecture

CloudWatch → EventBridge → Lambda → Claude → SSM → Logs/Slack

## Notes
- Lambda now parses real CloudWatch alarm payloads and extracts `InstanceId`.
- Only approved SSM documents are allowed for remediation.
- `MONITORED_INSTANCE_ID` is required for alarm provisioning.
- AI decisions are confidence-gated using `REMEDIATION_CONFIDENCE_THRESHOLD` (default `0.75`).
- Each remediation response includes a rollback plan for on-call follow-up.

## Deploy Script
```bash
export ANTHROPIC_API_KEY="YOUR_KEY"
export MONITORED_INSTANCE_ID="i-xxxxxxxxxxxxxxxxx"
export REMEDIATION_CONFIDENCE_THRESHOLD="0.75" # optional
export ANTHROPIC_MODEL="claude-3-5-sonnet-latest" # optional
./scripts/deploy.sh
```

## Local Tests
```bash
python3 -m unittest tests/test_orchestrator.py
```

## Author
Manikandan G
