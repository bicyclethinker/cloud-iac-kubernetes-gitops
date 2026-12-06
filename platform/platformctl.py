#!/usr/bin/env python3
"""本地教学平台入口（Python 3.9+）。

常用顺序：init → up → status；实验结束后 stop。
Semaphore 的 API 初始化和任务轮询放在 semaphore_setup.py。
"""
import argparse
import base64
import os
from pathlib import Path
import secrets
import shutil
import string
import subprocess
import sys
import urllib.error

from semaphore_setup import Semaphore, check_semaphore_jobs, setup_semaphore

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def read_env():
    """读取 init 生成的本地配置。"""
    path = HERE / ".env"
    if not path.exists():
        raise ValueError("请先运行 python3 platformctl.py init --ssh-key /你的私钥.pem")
    result = {}
    for line in path.read_text().splitlines():
        if line and not line.startswith("#"):
            key, value = line.split("=", 1)
            result[key] = value.strip("'")
    return result


def random_alnum(length):
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(length))


def initialize(key):
    """首次生成配置，已有配置保留；私钥复制到 secrets 目录。"""
    if not (HERE / ".env").exists():
        if "'" in str(ROOT) or "\n" in str(ROOT):
            raise ValueError("项目路径不能含单引号或换行")
        values = {
            "IAC_PROJECT_DIR": str(ROOT), "DB_PASSWORD": secrets.token_hex(24),
            "REDIS_PASSWORD": secrets.token_hex(24), "NETBOX_SECRET_KEY": secrets.token_hex(40),
            "NETBOX_TOKEN_PEPPER": secrets.token_hex(40),
            "NETBOX_ADMIN_PASSWORD": "admin",
            "SEMAPHORE_ADMIN_PASSWORD": "admin",
            "SEMAPHORE_ACCESS_KEY_ENCRYPTION": base64.b64encode(secrets.token_bytes(32)).decode(),
        }
        for kind in ("READ", "WRITE"):
            values["NETBOX_%s_TOKEN_KEY" % kind] = random_alnum(12)
            values["NETBOX_%s_TOKEN_SECRET" % kind] = random_alnum(40)
        # 此处生成运行时配置；静态源文件中不保存实际密码。
        with os.fdopen(os.open(HERE / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
            out.write("# 自动生成的本地机密，禁止提交或分享。保留本文件和数据卷配套使用。\n")
            out.writelines("%s='%s'\n" % pair for pair in values.items())
        print("网页登录使用 admin/admin；其他机密已随机生成：platform/.env（600 权限）")
    else:
        print("保留现有 .env，不重置密码、Token 或加密密钥")
    if read_env()["IAC_PROJECT_DIR"] != str(ROOT):
        raise ValueError("项目已移动，请在 .env 中更新 IAC_PROJECT_DIR 后继续")
    directory = HERE / "secrets"
    directory.mkdir(exist_ok=True, mode=0o700)
    if key:
        source = Path(key).expanduser().resolve()
        destination = directory / "ecs_ssh_key"
        if not source.is_file():
            raise ValueError("私钥文件不存在")
        if source != destination.resolve():
            shutil.copyfile(source, destination)
        destination.chmod(0o600)
        print("已复制 SSH 私钥到忽略目录，不改变原私钥")


def compose(*args, **kwargs):
    """所有 Compose 命令共用同一个目录、配置文件和环境文件。"""
    command = [
        "docker", "compose",
        "--project-directory", str(HERE),
        "--env-file", str(HERE / ".env"),
        "-f", str(HERE / "compose.yaml"),
    ]
    return subprocess.run(command + list(args), check=True, **kwargs)


def reset_admin():
    """只重置两个本地教学页面的密码，不动数据库密码、Token 或加密密钥。"""
    read_env()
    compose("exec", "-T", "semaphore", "semaphore", "user", "change-by-login",
            "--login", "admin", "--password", "admin", "--config", "/etc/semaphore/config.json")
    netbox_script = """from django.contrib.auth import get_user_model, authenticate
user = get_user_model().objects.get(username='admin')
user.set_password('admin')
user.save(update_fields=['password'])
assert authenticate(username='admin', password='admin') is not None
print('NetBox admin/admin 登录认证通过')
"""
    compose(
        "exec", "-T", "netbox",
        "/opt/netbox/venv/bin/python", "/opt/netbox/netbox/manage.py",
        "shell", "--no-startup", "--no-imports", input=netbox_script, text=True,
    )
    # 更新 init 生成的本地运行时配置，保留其余随机机密及原有权限。
    path = HERE / ".env"
    names = {"NETBOX_ADMIN_PASSWORD", "SEMAPHORE_ADMIN_PASSWORD"}
    lines = path.read_text().splitlines()
    with path.open("w") as out:
        for line in lines:
            name = line.split("=", 1)[0]
            out.write((name + "='admin'" if name in names else line) + "\n")
    path.chmod(0o600)
    Semaphore(read_env())
    print("Semaphore admin/admin 登录认证通过；本地配置已同步，其他机密未修改。")


def bootstrap():
    """初始化 NetBox 账号及 Token，再准备 Semaphore 项目基础配置。"""
    compose(
        "exec", "-T", "netbox",
        "/opt/netbox/venv/bin/python", "/opt/netbox/netbox/manage.py",
        "shell", "--no-startup", "--no-imports",
        input=(HERE / "netbox/bootstrap.py").read_text(), text=True,
    )
    setup_semaphore(read_env())


def verify():
    # 启动时尚未手动配置 NetBox，语法检查使用本地占位清单，不查询动态清单。
    compose("exec", "-T", "semaphore", "bash", "/workspace/platform/jobs/run.sh", "check")
    compose("exec", "-T", "semaphore", "terraform", "-chdir=/workspace/terraform",
            "init", "-input=false", "-lockfile=readonly")
    compose("exec", "-T", "semaphore", "terraform", "-chdir=/workspace/terraform", "validate")
    compose("exec", "-T", "semaphore", "ansible-playbook", "-i", "localhost,",
            "/workspace/ansible/cluster.yml", "--syntax-check")
    compose("exec", "-T", "semaphore", "ansible-playbook", "-i", "localhost,",
            "/workspace/ansible/argocd.yml", "--syntax-check")


def selftest():
    """验证资产登记和清单，再测试已手动创建的 00、04 模板。"""
    compose("exec", "-T", "semaphore", "python3", "/workspace/platform/tests/integration.py")
    check_semaphore_jobs(read_env())


def start_platform():
    """启动容器 → 初始化平台对象 → 检查执行环境。"""
    env = read_env()
    if shutil.disk_usage(ROOT).free < 10 * 1024 ** 3:
        raise ValueError("请先腾出至少 10 GiB 空间，不会自动清理你的 Docker 数据")

    compose("config", "--quiet")
    compose("up", "-d", "--build", "--wait", "--wait-timeout", "900")
    bootstrap()
    verify()
    port = env.get("SEMAPHORE_PORT", "3001")
    print("完成：Semaphore http://localhost:%s；NetBox http://localhost:8000。账号都是 admin。" % port)


def main():
    commands = ("init", "up", "status", "logs", "stop",
                "bootstrap", "verify", "selftest", "credentials", "reset-admin")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=commands)
    parser.add_argument("--ssh-key", help="阿里云密钥对对应的本地 .pem 路径，只复制不上传")
    args = parser.parse_args()

    if args.command == "init":
        initialize(args.ssh_key)
    elif args.command == "up":
        start_platform()
    elif args.command == "status":
        compose("ps")
    elif args.command == "logs":
        compose("logs", "--tail", "80", "netbox", "semaphore")
    elif args.command == "stop":
        compose("stop")
        print("已停止本地平台，保留数据卷；不会清理云资源。")
    elif args.command == "bootstrap":
        bootstrap()
    elif args.command == "verify":
        verify()
    elif args.command == "selftest":
        selftest()
    elif args.command == "reset-admin":
        reset_admin()
    elif args.command == "credentials":
        env = read_env()
        print("当前本地平台登录密码：")
        print("NetBox admin：" + env["NETBOX_ADMIN_PASSWORD"])
        print("Semaphore admin：" + env["SEMAPHORE_ADMIN_PASSWORD"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, RuntimeError, urllib.error.URLError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
