variable "region" {
  default = "ap-south-1"
}

variable "anthropic_api_key" {
  sensitive = true
}

variable "monitored_instance_id" {
  description = "EC2 instance id monitored by the disk alarm."
  type        = string
}

variable "anthropic_model" {
  description = "Anthropic model used for remediation decision support."
  type        = string
  default     = "claude-3-5-sonnet-latest"
}

variable "remediation_confidence_threshold" {
  description = "Minimum confidence required to auto-remediate."
  type        = number
  default     = 0.75
}
