# 阿里云 Kubernetes 集群自动化交付平台

基于阿里云 ECS、Packer、Terraform、Ansible、Semaphore、NetBox 和 Argo CD 的基础设施交付实验项目。通过代码完成基础镜像制作、云主机创建、Kubernetes 建群、资产登记和应用发布，练习 IaC（基础设施即代码）与 GitOps 工作流。

默认实验拓扑为 **1 台控制面节点 + 1 台工作节点**，节点使用 Rocky Linux 9 x86_64，默认地域为阿里云杭州 `cn-hangzhou`。Semaphore 和 NetBox 通过 Docker Compose 运行在本地 Linux 控制端。

## 交付流程

```text
Packer 制作基础镜像
        ↓
Terraform 创建 VPC、交换机、安全组和 ECS
        ↓
Python 将主机、IP 和角色登记到 NetBox
        ↓
Ansible 从 NetBox 获取动态主机清单并部署 Kubernetes
        ↓
Argo CD 从 Git 仓库同步应用到集群
```

Semaphore 提供任务执行入口；资产状态随交付过程在 NetBox 中记录为 `staged`、`active` 和 `offline`。

## 技术组成

| 工具 | 用途 | 主要入口 |
| --- | --- | --- |
| Packer | 构建阿里云 Rocky Linux 基础镜像 | `packer/rocky9.pkr.hcl` |
| Terraform | 创建网络和两台 ECS，输出主机信息 | `terraform/main.tf` |
| Ansible | 系统初始化、containerd、Kubernetes、Calico 和 Argo CD 部署 | `ansible/cluster.yml`、`ansible/argocd.yml` |
| Semaphore | 通过页面执行 Bash 任务 | `platform/jobs/run.sh` |
| NetBox | 保存资产、IP、角色和交付状态，提供动态清单 | `platform/sync_netbox.py`、`ansible/inventory/netbox.yml` |
| Argo CD | 从 Git 仓库部署示例应用 | `gitops/application.yaml` |

工具及镜像版本以仓库内的配置文件为准。`terraform/modules/` 提供网络和计算模块，`terraform/reference/` 提供引用示例；当前 `terraform/main.tf` 使用直接声明资源的方式创建实验环境。

## 目录结构

```text
.
├── packer/                    # 镜像构建配置与初始化脚本
├── terraform/                 # 云资源配置、变量、输出和 Provider 锁文件
│   ├── modules/network/       # 网络模块
│   ├── modules/compute/       # 计算模块
│   └── reference/             # 模块引用示例
├── ansible/                   # Playbook、角色、动态清单与模板测试
├── platform/                  # Compose 平台、管理脚本与资产同步
│   ├── jobs/run.sh            # Semaphore 任务入口
│   ├── netbox/                # NetBox 配置与账号初始化
│   ├── semaphore/             # 执行环境 Dockerfile 与 Python 依赖
│   └── tests/                 # 单元测试与平台集成检查
├── gitops/                    # Argo CD Application 与 Nginx 示例应用
│   └── apps/demo/
└── tests/busybox.yaml         # 集群网络与 DNS 测试用 Pod
```

## 环境准备

- 阿里云账号及具备所需资源操作权限的 AccessKey。
- 同地域可用的 Rocky Linux 9 x86_64 源镜像、ECS 实例规格和 SSH 密钥对。
- Linux 控制端，建议使用 Rocky Linux；安装 Git、Python 3.9+、Docker Engine 和 Docker Compose 插件。
- 控制端至少保留 10 GiB 空闲磁盘空间，并能通过 SSH 连接 ECS。
- 制作镜像需要 Packer；在控制端直接执行 Terraform 或 Ansible 时，还需安装相应工具与依赖。Semaphore 镜像已包含 Terraform 和 Ansible 执行环境。

以下命令使用 **Linux Bash**。Windows 用户可在 Linux 虚拟机或已配置 Docker 的 WSL 环境中操作，不要直接将 Bash 命令复制到 PowerShell 执行。

> 创建 ECS、构建镜像和保留云资源会产生费用。请先检查资源配置，实验结束后执行云资源销毁并核对残留。

## 快速开始

### 1. 获取项目

```bash
git clone https://github.com/bicyclethinker/cloud-iac-kubernetes-gitops.git aliyun-k8s-platform
cd aliyun-k8s-platform
```

### 2. 制作基础镜像

在本地创建 `packer/local.pkrvars.hcl`，填写 `source_image_id`、`build_instance_type` 和唯一的 `image_name`。按 Packer Alicloud 插件的认证方式在本地配置凭据，再执行：

```bash
cd packer
packer init .
packer validate -var-file=local.pkrvars.hcl .
packer build -var-file=local.pkrvars.hcl .
cd ..
```

记录构建生成的镜像 ID，供下一步使用。源镜像、自定义镜像和待创建的 ECS 应位于同一地域。

### 3. 配置 Terraform 本地变量

在 `terraform/credentials.auto.tfvars` 中填写本人的 `access_key_id` 和 `access_key_secret`，只保存在本地。

在 `terraform/local.tfvars` 中填写实验参数，例如：

```hcl
region            = "cn-hangzhou"
zone_id           = "替换为可用区 ID"
image_id          = "替换为 Packer 生成的镜像 ID"
owner             = "student01"
ssh_cidr          = "替换为控制端公网 IPv4/32"
ssh_key_pair_name = "替换为该地域已有的 ECS 密钥对名称"
```

`owner` 为 2～20 位，以小写字母开头、字母或数字结尾，只包含小写字母、数字和连字符，且不能有连续连字符。`ssh_cidr` 应只允许控制端的单个公网 IPv4 地址。

### 4. 启动本地管理平台

在项目根目录执行，将示例私钥路径替换为自己的实际路径：

```bash
python3 platform/platformctl.py init --ssh-key /absolute/path/to/ecs-key.pem
python3 platform/platformctl.py up
python3 platform/platformctl.py status
```

`init` 会生成本地 `platform/.env`，并将私钥复制到 `platform/secrets/ecs_ssh_key`。`up` 会构建并启动容器、初始化管理员和 API Token、准备 Semaphore 基础配置，再进行工具与配置检查。

| 服务 | 本地访问地址 | 首次初始化账号 |
| --- | --- | --- |
| Semaphore | <http://localhost:3001> | `admin / admin` |
| NetBox | <http://localhost:8000> | `admin / admin` |

当前配置面向本地教学，服务端口绑定在控制端的 `127.0.0.1`；默认管理员密码应按实际使用场景调整。若控制端是远程 Linux，请通过 SSH 端口转发访问页面。

### 5. 配置资产对象和任务模板

启动平台后，还需要在 NetBox 页面手动创建：

- 集群 `iac-lab`，以及创建它所需的集群类型。
- 标签，slug 为 `iac-course`。
- 两个设备角色，slug 分别为 `control-plane` 和 `worker`。
- 两个文本自定义字段，名称分别为 `private_ip` 和 `cloud_instance_id`，关联到虚拟机对象。

Semaphore 已准备 `IaC Lab` 项目及其 Repository、Environment、Inventory 等基础配置。任务模板需要在页面手动创建，类型选择 Bash，脚本路径填写 `platform/jobs/run.sh`，使用相应参数：

| 参数 | 操作 | 前提与效果 |
| --- | --- | --- |
| `check` | 检查执行环境 | 查看 Terraform、Ansible、NetBox Collection 和 Python 依赖 |
| `plan` | 预览云资源变更 | 读取本地 Terraform 变量 |
| `apply` | 创建云资源并登记资产 | 先检查 NetBox 对象，完成后记录为 `staged` |
| `import` | 同步现有云主机资产 | 从 Terraform 输出读取主机信息 |
| `inventory` | 查看动态主机清单 | 从 NetBox 查询主机并显示分组 |
| `cluster` | 部署 Kubernetes | 检查清单和 SSH，完成后记录为 `active` |
| `destroy` | 销毁云资源 | 回写已记录主机的状态为 `offline` |

建议执行顺序为 `check → plan → apply → inventory → cluster`。任务中的 `apply` 和 `destroy` 使用自动确认参数，执行前应核对项目变量与计划结果。

如需运行 `selftest`，还须创建名称精确为 `00 检查执行环境` 和 `04 查看 NetBox 主机清单` 的两个模板，参数分别为 `check` 和 `inventory`。

### 6. 安装 Argo CD 并接入 GitOps

集群交付成功后，可在 Semaphore 容器中使用已有动态清单安装 Argo CD。在项目根目录执行：

```bash
docker compose --project-directory platform --env-file platform/.env -f platform/compose.yaml \
  exec -T semaphore ansible-playbook \
  -i /workspace/ansible/inventory/netbox.yml /workspace/ansible/argocd.yml
```

`gitops/application.yaml` 当前保留了教学占位地址。使用本仓库时，将其中的 `spec.source` 调整为：

```yaml
repoURL: https://github.com/bicyclethinker/cloud-iac-kubernetes-gitops.git
targetRevision: main
path: gitops/apps/demo
```

若使用自己的仓库，请替换 `repoURL`；私有仓库还需在 Argo CD 中配置仓库访问凭据。将调整后的 Application 文件传到有集群 kubeconfig 的环境中，使用 `kubectl apply -f` 创建 Application，再在 Argo CD 中手动 Sync。

示例部署两个 Nginx 副本，通过 ClusterIP Service 提供集群内访问。当前 Application 未启用自动同步、自愈和自动删除，可在首次手动同步验证后继续扩展。

## 常用检查

```bash
# 本地平台状态、日志与执行环境检查
python3 platform/platformctl.py status
python3 platform/platformctl.py logs
python3 platform/platformctl.py verify

# 需先完成 NetBox 配置和指定 Semaphore 模板的创建
python3 platform/platformctl.py selftest
```

平台 Python 单元测试可在安装 Python 的环境中执行：

```bash
python3 -m unittest discover -s platform/tests -p 'test_*.py'
```

Ansible 模板测试依赖 Ansible、Jinja2 和 PyYAML，可在已安装这些依赖的 Linux 环境中执行：

```bash
python3 -m unittest discover -s ansible/tests -p 'test_*.py'
```

测试脚本分别覆盖资产同步、动态清单校验、平台入口和集群模板等逻辑；真实云资源创建及集群连通性仍需在实验环境中验证。

## 实验结束与资源回收

1. 在 Semaphore 中执行 `destroy` 任务，销毁当前 Terraform State 管理的云资源。
2. 在阿里云控制台检查 ECS、磁盘、公网资源及 Packer 构建残留；按需清理保留的自定义镜像。
3. 在项目根目录执行 `python3 platform/platformctl.py stop`，停止本地平台。

`stop` 只停止本地容器，保留数据卷，**不会销毁阿里云资源**。不要在回收云资源前删除 Terraform State。

## 凭据与版本管理

仓库的 `.gitignore` 已配置忽略 `.env`、私钥、`secrets/`、Terraform State、计划文件、本地 `*.tfvars` 和 Packer 本地变量等内容。`terraform/.terraform.lock.hcl` 应保留并提交，以固定 Provider 依赖。

上传前使用 `git status` 和 `git diff --cached` 核对提交内容，确认没有真实 AccessKey、私钥或运行时 Token。忽略规则不会自动移除已经被 Git 跟踪的文件。
