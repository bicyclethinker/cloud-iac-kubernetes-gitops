output "nodes" {
  description = "保持与平铺版一致的节点信息，供 Ansible 和 NetBox 使用。"
  value = {
    for key, instance in alicloud_instance.nodes : key => {
      instance_id   = instance.id
      host_name     = instance.host_name
      role          = var.nodes[key].role
      private_ip    = instance.private_ip
      public_ip     = instance.public_ip
      instance_type = instance.instance_type
    }
  }
}
