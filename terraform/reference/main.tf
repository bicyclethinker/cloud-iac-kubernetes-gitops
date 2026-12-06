# 第 2 天销毁资源并确认 State 中已无受管资源后，替换根目录 main.tf。
# 此目录保存模块化参考配置；按第二天课件复制到 terraform 根目录后使用。
locals {
  name_prefix = "iac-${var.owner}"

  common_tags = {
    Project   = "iac-kubernetes-course"
    Owner     = var.owner
    Env       = "lab"
    ManagedBy = "terraform"
  }

  nodes = {
    control_plane = {
      host_name     = "${local.name_prefix}-cp"
      private_ip    = "172.20.1.10"
      instance_type = var.control_plane_instance_type
      role          = "control-plane"
    }
    worker = {
      host_name     = "${local.name_prefix}-worker"
      private_ip    = "172.20.1.11"
      instance_type = var.worker_instance_type
      role          = "worker"
    }
  }
}

module "network" {
  source = "./modules/network"

  name_prefix = local.name_prefix
  zone_id     = var.zone_id
  vpc_cidr    = "172.20.0.0/16"
  subnet_cidr = "172.20.1.0/24"
  ssh_cidr    = var.ssh_cidr
  tags        = local.common_tags
}

module "compute" {
  source = "./modules/compute"

  nodes                 = local.nodes
  image_id              = var.image_id
  vswitch_id            = module.network.vswitch_id
  security_group_id     = module.network.security_group_id
  ssh_key_pair_name     = var.ssh_key_pair_name
  public_bandwidth_mbps = var.public_bandwidth_mbps
  tags                  = local.common_tags

  # 创建主机前，确保网络模块的 SSH 规则也已配置。
  depends_on = [module.network]
}
