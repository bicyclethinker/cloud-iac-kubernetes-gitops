variable "name_prefix" {
  description = "网络资源的名称前缀。"
  type        = string
}

variable "zone_id" {
  description = "交换机所在的可用区。"
  type        = string
}

variable "vpc_cidr" {
  description = "VPC 网段。"
  type        = string
}

variable "subnet_cidr" {
  description = "交换机网段，须位于 VPC 网段内。"
  type        = string
}

variable "ssh_cidr" {
  description = "允许 SSH 登录的来源网段。"
  type        = string
}

variable "tags" {
  description = "网络资源的公共标签。"
  type        = map(string)
}
