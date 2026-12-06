output "vpc_id" {
  description = "VPC ID。"
  value       = alicloud_vpc.lab.id
}

output "vswitch_id" {
  description = "供计算模块使用的交换机 ID。"
  value       = alicloud_vswitch.lab.id
}

output "security_group_id" {
  description = "供计算模块使用的安全组 ID。"
  value       = alicloud_security_group.cluster.id
}
