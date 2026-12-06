resource "alicloud_vpc" "lab" {
  vpc_name   = "${var.name_prefix}-vpc"
  cidr_block = var.vpc_cidr
  tags       = var.tags
}

resource "alicloud_vswitch" "lab" {
  vpc_id       = alicloud_vpc.lab.id
  zone_id      = var.zone_id
  vswitch_name = "${var.name_prefix}-vswitch"
  cidr_block   = var.subnet_cidr
  tags         = var.tags
}

resource "alicloud_security_group" "cluster" {
  security_group_name = "${var.name_prefix}-sg"
  vpc_id              = alicloud_vpc.lab.id
  inner_access_policy = "Accept"
  tags                = var.tags
}

resource "alicloud_security_group_rule" "ssh" {
  type              = "ingress"
  ip_protocol       = "tcp"
  port_range        = "22/22"
  nic_type          = "intranet"
  policy            = "accept"
  priority          = 1
  security_group_id = alicloud_security_group.cluster.id
  cidr_ip           = var.ssh_cidr
}
