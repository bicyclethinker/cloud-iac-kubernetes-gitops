resource "alicloud_instance" "nodes" {
  for_each = var.nodes

  instance_name = each.value.host_name
  host_name     = each.value.host_name
  image_id      = var.image_id
  instance_type = each.value.instance_type
  private_ip    = each.value.private_ip

  vswitch_id      = var.vswitch_id
  security_groups = [var.security_group_id]
  key_name        = var.ssh_key_pair_name

  system_disk_category = "cloud_essd_entry"
  system_disk_size     = 40

  instance_charge_type       = "PostPaid"
  internet_charge_type       = "PayByTraffic"
  internet_max_bandwidth_out = var.public_bandwidth_mbps

  tags        = merge(var.tags, { Role = each.value.role })
  volume_tags = merge(var.tags, { Role = each.value.role })
}
