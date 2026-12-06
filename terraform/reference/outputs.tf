output "nodes" {
  description = "交给后续 Ansible/CMDB 使用的主机名、IP 和节点角色。"
  value       = module.compute.nodes
}

output "vpc_id" {
  description = "实验 VPC ID。"
  value       = module.network.vpc_id
}
