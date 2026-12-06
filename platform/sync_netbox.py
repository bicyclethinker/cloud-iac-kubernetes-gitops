"""将 Terraform 主机信息登记到 NetBox，并更新交付状态。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


class NetBox:
    def __init__(self):
        self.url = os.environ.get("NETBOX_API", "http://netbox:8080").rstrip("/") + "/api/"
        self.token = os.environ["NETBOX_WRITE_TOKEN"]

    def request(self, path, data=None, method=None):
        request = urllib.request.Request(self.url + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Authorization": "Bearer " + self.token,
                     "Content-Type": "application/json"}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            # 不输出请求头或 Token；服务端验证错误仅涉及资产字段。
            detail = exc.read().decode()[:1500]
            raise RuntimeError("NetBox HTTP %s (%s): %s" % (exc.code, path, detail)) from None

    def find(self, path, **filters):
        result = self.request(path + "?" + urllib.parse.urlencode(filters))
        if result["count"] > 1:
            raise ValueError("匹配到多个对象，拒绝猜测：" + path)
        return result["results"][0] if result["results"] else None

    def require(self, path, **filters):
        obj = self.find(path, **filters)
        if not obj:
            raise ValueError("请先完成第四天的 NetBox 页面配置，未找到：%s %s" % (path, filters))
        return obj["id"]


def check_config(api):
    """确认课堂手动配置已完成；只查询，不自动补建对象。"""
    cluster = api.require("virtualization/clusters/", name="iac-lab")
    tag = api.require("extras/tags/", slug="iac-course")
    roles = {slug: api.require("dcim/device-roles/", slug=slug)
             for slug in ("control-plane", "worker")}
    for name in ("private_ip", "cloud_instance_id"):
        api.require("extras/custom-fields/", name=name)
    return cluster, tag, roles


def sync(nodes, state, api):
    if not nodes:
        raise ValueError("Terraform 未输出 nodes；请先创建资源")
    cluster, tag, roles = check_config(api)
    # 每台主机依次登记：主机记录 → 虚拟网卡 → 公网 IP。
    for node in nodes.values():
        name = node["host_name"]
        vm = api.find("virtualization/virtual-machines/", name=name, cluster_id=cluster)
        fields = {
            "name": name, "cluster": cluster,
            "role": roles[node["role"]],
            "status": state,
            "tags": [tag],
            "custom_fields": {"private_ip": node["private_ip"],
                              "cloud_instance_id": node["instance_id"]},
        }
        if vm:
            vm = api.request("virtualization/virtual-machines/%s/" % vm["id"], fields, "PATCH")
        else:
            vm = api.request("virtualization/virtual-machines/", fields)
        # 下线时只更新主机状态，保留已有网卡和 IP 记录。
        if state != "offline":
            interface = api.find("virtualization/interfaces/", virtual_machine_id=vm["id"], name="management")
            if not interface:
                interface = api.request("virtualization/interfaces/", {"virtual_machine": vm["id"], "name": "management"})
            address = node["public_ip"] + "/32"
            ip = api.find("ipam/ip-addresses/", address=address)
            assignment = {"address": address, "status": "active",
                          "assigned_object_type": "virtualization.vminterface", "assigned_object_id": interface["id"]}
            if ip:
                ip = api.request("ipam/ip-addresses/%s/" % ip["id"], assignment, "PATCH")
            else:
                ip = api.request("ipam/ip-addresses/", assignment)
            api.request("virtualization/virtual-machines/%s/" % vm["id"], {"primary_ip4": ip["id"]}, "PATCH")
        print("%s -> %s" % (name, state))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-config", action="store_true", help="只检查 NetBox 手动配置，不创建资产")
    parser.add_argument("--nodes-file", type=Path)
    parser.add_argument("--status", choices=("staged", "active", "offline"), default="staged")
    args = parser.parse_args()
    if args.check_config:
        check_config(NetBox())
        print("NetBox 课程配置检查通过")
        return
    if args.nodes_file:
        nodes = json.loads(args.nodes_file.read_text())
    else:
        nodes = json.loads(subprocess.check_output(
            ["terraform", "output", "-json", "nodes"], cwd=ROOT / "terraform", text=True))
    sync(nodes, args.status, NetBox())


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, RuntimeError, urllib.error.URLError) as exc:
        sys.exit(str(exc))
