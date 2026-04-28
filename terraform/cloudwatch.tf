resource "aws_cloudwatch_metric_alarm" "disk_alarm" {
  alarm_name          = "prod-disk-usage-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "disk_used_percent"
  namespace           = "CWAgent"
  period              = 60
  statistic           = "Average"
  threshold           = 80

  dimensions = {
    InstanceId = var.monitored_instance_id
  }
}
