"""Semaphore API：初始化课程基础配置，并检查手动创建的只读任务。"""
import http.cookiejar
import json
import time
import urllib.error
import urllib.request


class Semaphore:
    def __init__(self, env):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.base_url = "http://127.0.0.1:%s/api/" % env.get("SEMAPHORE_PORT", "3001")
        self.request("auth/login", {"auth": "admin", "password": env["SEMAPHORE_ADMIN_PASSWORD"]})

    def request(self, path, data=None, method=None):
        request = urllib.request.Request(self.base_url + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Content-Type": "application/json"}, method=method)
        try:
            with self.opener.open(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raise RuntimeError("Semaphore HTTP %s：%s（请查看平台日志）" % (exc.code, path)) from None

    def ensure(self, path, data):
        entries = self.request(path + "?sort=name&order=asc")
        matches = [entry for entry in entries if entry["name"] == data["name"]]
        if len(matches) > 1:
            raise ValueError("同名对象不唯一：" + data["name"])
        return matches[0] if matches else self.request(path, data)


def setup_semaphore(env):
    """补齐项目、凭据、代码来源、环境和清单；任务模板在页面手动创建。"""
    api = Semaphore(env)
    project = api.ensure("projects", {"name": "IaC Lab", "alert": False, "max_parallel_tasks": 1})
    prefix = "project/%s/" % project["id"]
    key = api.ensure(prefix + "keys", {"name": "IaC local files", "type": "none", "project_id": project["id"]})
    repo = api.ensure(prefix + "repositories", {"name": "IaC workspace", "git_url": "/workspace",
        "git_branch": "main", "ssh_key_id": key["id"], "project_id": project["id"]})
    environment = api.ensure(prefix + "environment", {"name": "IaC runtime", "json": "{}", "env": "{}",
        "project_id": project["id"]})
    inventory = api.ensure(prefix + "inventory", {"name": "NetBox dynamic inventory", "type": "file",
        "inventory": "/workspace/ansible/inventory/netbox.yml", "ssh_key_id": key["id"], "project_id": project["id"]})
    print("Semaphore：IaC Lab 项目、凭据、Repository、Environment 和 Inventory 已就绪；请在页面手动创建任务模板。")


def check_semaphore_jobs(env):
    """仅运行 00 环境检查和 04 清单查询。"""
    api = Semaphore(env)
    project = next(p for p in api.request("projects") if p["name"] == "IaC Lab")
    prefix = "project/%s/" % project["id"]
    templates = api.request(prefix + "templates?sort=name&order=asc")
    # 先核对两个手动模板，再运行，避免名称正确但参数误填为创建或销毁。
    selected = []
    for name, action in (("00 检查执行环境", "check"), ("04 查看 NetBox 主机清单", "inventory")):
        matches = [template for template in templates if template["name"] == name]
        if len(matches) != 1:
            raise ValueError("请先在页面创建唯一的任务模板：" + name)
        template = matches[0]
        arguments = template.get("arguments") or "[]"
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        if (template.get("app") != "bash" or
                template.get("playbook") != "platform/jobs/run.sh" or arguments != [action]):
            raise ValueError("请核对模板的 Bash 类型、脚本路径和参数：" + name)
        selected.append(template)

    for template in selected:
        name = template["name"]
        task = api.request(prefix + "tasks", {"template_id": template["id"]})
        for _ in range(60):
            result = api.request(prefix + "tasks/%s" % task["id"])
            if result["status"] == "success":
                print("Semaphore 页面作业执行通过：" + name)
                break
            if result["status"] in ("error", "stopped"):
                raise RuntimeError("Semaphore 作业失败，请在页面查看日志：" + name)
            time.sleep(2)
        else:
            raise RuntimeError("Semaphore 验证作业未及时结束，请检查页面任务状态")
