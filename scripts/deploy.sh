#!/bin/bash
set -euo pipefail

: "${ANTHROPIC_API_KEY:?ANTHROPIC_API_KEY environment variable is required}"
: "${MONITORED_INSTANCE_ID:?MONITORED_INSTANCE_ID environment variable is required}"

cd terraform
terraform init

tf_args=(
  -auto-approve
  -var="anthropic_api_key=${ANTHROPIC_API_KEY}"
  -var="monitored_instance_id=${MONITORED_INSTANCE_ID}"
)

if [[ -n "${ANTHROPIC_MODEL:-}" ]]; then
  tf_args+=(-var="anthropic_model=${ANTHROPIC_MODEL}")
fi

if [[ -n "${REMEDIATION_CONFIDENCE_THRESHOLD:-}" ]]; then
  tf_args+=(-var="remediation_confidence_threshold=${REMEDIATION_CONFIDENCE_THRESHOLD}")
fi

terraform apply "${tf_args[@]}"
