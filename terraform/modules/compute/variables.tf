variable "nodes" {
  description = "以稳定配置键标识的节点列表。"
  type = map(object({
    host_name     = string
    private_ip    = string
    instance_type = string
    role          = string
  }))
}

variable "image_id" {
  description = "Packer 制作的基础镜像 ID。"
  type        = string
}

variable "vswitch_id" {
  description = "网络模块返回的交换机 ID。"
  type        = string
}

variable "security_group_id" {
  description = "网络模块返回的安全组 ID。"
  type        = string
}

variable "ssh_key_pair_name" {
  description = "已有的 ECS 密钥对名称。"
  type        = string
}

variable "public_bandwidth_mbps" {
  description = "公网出方向带宽上限。"
  type        = number
}

variable "tags" {
  description = "实例和系统盘的公共标签。"
  type        = map(string)
}
