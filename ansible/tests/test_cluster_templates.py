"""离线检查 Calico 模板、VXLAN 配置、CA 校验和 kubelet 私网 IP。"""

from pathlib import Path
import unittest

from ansible.plugins.filter.core import regex_search
from jinja2 import Environment, StrictUndefined
import yaml


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "dockerproxy.net/calico"


class CalicoTests(unittest.TestCase):
    def render(self, pod_subnet="192.168.0.0/16"):
        raw = (ROOT / "roles/calico/templates/calico.yaml.j2").read_text()
        defaults = yaml.safe_load((ROOT / "roles/calico/defaults/main.yml").read_text())
        result = Environment(undefined=StrictUndefined).from_string(raw).render(
            **defaults, control_plane_pod_subnet=pod_subnet,
        )
        return [document for document in yaml.safe_load_all(result) if document]

    def test_vxlan_domestic_images_and_preserved_resources(self):
        documents = self.render()
        resources = {(item["kind"], item["metadata"]["name"]): item for item in documents}
        self.assertIn(("CustomResourceDefinition", "ippools.crd.projectcalico.org"), resources)
        for kind in ("ServiceAccount", "ClusterRole", "ClusterRoleBinding"):
            self.assertTrue(any(item["kind"] == kind for item in documents))
        self.assertIn(("Deployment", "calico-kube-controllers"), resources)
        self.assertEqual(resources[("ConfigMap", "calico-config")]["data"]["calico_backend"], "vxlan")
        node = next(container for container in resources[("DaemonSet", "calico-node")]["spec"]["template"]["spec"]["containers"] if container["name"] == "calico-node")
        env = {item["name"]: item["value"] for item in node["env"] if "value" in item}
        self.assertEqual(env["CALICO_IPV4POOL_VXLAN"], "Always")
        self.assertEqual(env["CALICO_IPV4POOL_IPIP"], "Never")
        self.assertEqual(env["CALICO_IPV4POOL_CIDR"], "192.168.0.0/16")
        self.assertEqual(env["IP_AUTODETECTION_METHOD"], "kubernetes-internal-ip")
        self.assertEqual(env["CLUSTER_TYPE"], "k8s")
        images = set()
        for item in documents:
            if item["kind"] not in ("DaemonSet", "Deployment"):
                continue
            spec = item["spec"]["template"]["spec"]
            for container in spec.get("containers", []) + spec.get("initContainers", []):
                images.add(container["image"])
        self.assertEqual(images, {REPOSITORY + "/" + name + ":v3.33.0" for name in ("calico", "node", "third-party-cni-plugins")})
        self.assertNotIn("--bird-live", node["livenessProbe"]["exec"]["command"])
        self.assertNotIn("--bird-ready", node["readinessProbe"]["exec"]["command"])

    def test_pod_subnet_is_rendered_from_variable(self):
        documents = self.render("10.244.0.0/16")
        daemonset = next(item for item in documents if item["kind"] == "DaemonSet" and item["metadata"]["name"] == "calico-node")
        node = next(item for item in daemonset["spec"]["template"]["spec"]["containers"] if item["name"] == "calico-node")
        env = {item["name"]: item["value"] for item in node["env"] if "value" in item}
        self.assertEqual(env["CALICO_IPV4POOL_CIDR"], "10.244.0.0/16")


class WorkerTests(unittest.TestCase):
    def test_join_uses_private_ip_token_and_ca_hash(self):
        environment = Environment(undefined=StrictUndefined)
        environment.filters["regex_search"] = regex_search
        raw = (ROOT / "roles/worker/templates/kubeadm-join.yaml.j2").read_text()
        ca_hash = "sha256:" + "a" * 64
        result = environment.from_string(raw).render(
            worker_control_plane="cp1", hostvars={"cp1": {"private_ip": "172.20.1.10"}},
            node_hostname="iac-test-worker", private_ip="172.20.1.11",
            worker_join_command={"stdout": "kubeadm join 172.20.1.10:6443 --token abcdef.0123456789abcdef --discovery-token-ca-cert-hash " + ca_hash},
        )
        config = yaml.safe_load(result)
        discovery = config["discovery"]["bootstrapToken"]
        self.assertEqual(discovery["apiServerEndpoint"], "172.20.1.10:6443")
        self.assertEqual(discovery["token"], "abcdef.0123456789abcdef")
        self.assertEqual(discovery["caCertHashes"], [ca_hash])
        self.assertNotIn("unsafeSkipCAVerification", discovery)
        self.assertEqual(config["nodeRegistration"]["kubeletExtraArgs"], [{"name": "node-ip", "value": "172.20.1.11"}])


if __name__ == "__main__":
    unittest.main()
