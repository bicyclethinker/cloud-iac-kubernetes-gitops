import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


inventory = load("check_inventory")
syncer = load("sync_netbox")


class ValidationTests(unittest.TestCase):
    def test_empty_inventory_rejected(self):
        with self.assertRaises(ValueError):
            inventory.validate({})

    def test_ansible_tagged_json(self):
        self.assertEqual(inventory.plain_data({"ip": {"__ansible_unsafe": "203.0.113.10"}}), {"ip": "203.0.113.10"})

    def test_complete_inventory(self):
        host = {"ansible_host": "203.0.113.10", "private_ip": "172.20.1.10",
                "node_hostname": "test", "node_role": "worker"}
        inventory.validate({"control_plane": {"hosts": ["cp"]}, "workers": {"hosts": ["wk"]},
                            "_meta": {"hostvars": {"cp": host, "wk": host}}})

    def test_multiple_control_planes_rejected(self):
        with self.assertRaises(ValueError):
            inventory.validate({"control_plane": {"hosts": ["cp1", "cp2"]}, "workers": {"hosts": ["wk"]}})

    def test_empty_nodes_rejected(self):
        with self.assertRaises(ValueError):
            syncer.sync({}, "staged", Mock())


class NetBoxConfigTests(unittest.TestCase):
    def test_config_check_requires_all_manual_objects_without_writes(self):
        api = Mock()
        api.require.side_effect = [1, 2, 3, 4, 5, 6]
        self.assertEqual(syncer.check_config(api), (1, 2, {"control-plane": 3, "worker": 4}))
        self.assertEqual(api.require.call_count, 6)
        api.request.assert_not_called()

    def test_missing_config_stops_before_asset_writes(self):
        api = Mock()
        api.require.side_effect = [1, 2, 3, 4, ValueError("缺少 private_ip 字段")]
        nodes = {"cp": {"role": "control-plane", "public_ip": "203.0.113.10",
                         "private_ip": "172.20.1.10", "instance_id": "i-test", "host_name": "cp"}}
        with self.assertRaisesRegex(ValueError, "private_ip"):
            syncer.sync(nodes, "staged", api)
        api.find.assert_not_called()
        api.request.assert_not_called()

    def test_config_only_does_not_read_terraform_or_sync_assets(self):
        with patch.object(syncer.sys, "argv", ["sync_netbox.py", "--check-config"]), \
             patch.object(syncer, "NetBox"), patch.object(syncer, "check_config") as check, \
             patch.object(syncer.subprocess, "check_output") as terraform, \
             patch.object(syncer, "sync") as sync:
            syncer.main()
        check.assert_called_once()
        terraform.assert_not_called()
        sync.assert_not_called()


class BasicSyncTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {"cp": {"role": "control-plane", "public_ip": "203.0.113.10",
                             "private_ip": "172.20.1.10", "instance_id": "i-test", "host_name": "cp"}}

    def test_create_and_repeat_update_keep_primary_ip_link(self):
        for exists in (False, True):
            with self.subTest(exists=exists):
                api = Mock()
                api.find.side_effect = [{"id": 10}, {"id": 20}, {"id": 30}] if exists else [None, None, None]
                api.request.side_effect = [{"id": 10}, {"id": 30}, None] if exists else [
                    {"id": 10}, {"id": 20}, {"id": 30}, None]
                with patch.object(syncer, "check_config", return_value=(1, 2, {"control-plane": 3})):
                    syncer.sync(self.nodes, "staged", api)
                first = api.request.call_args_list[0].args
                self.assertEqual(first[1]["status"], "staged")
                self.assertEqual(first[1]["tags"], [2])
                self.assertEqual(first[2:] , ("PATCH",) if exists else ())
                api.request.assert_called_with("virtualization/virtual-machines/10/", {"primary_ip4": 30}, "PATCH")
                ip_call = api.request.call_args_list[-2].args
                self.assertEqual(ip_call[1]["assigned_object_id"], 20)

    def test_offline_updates_vm_without_registering_network_records(self):
        api = Mock()
        api.find.return_value = {"id": 10}
        with patch.object(syncer, "check_config", return_value=(1, 2, {"control-plane": 3})):
            syncer.sync(self.nodes, "offline", api)
        self.assertEqual(api.find.call_count, 1)
        self.assertEqual(api.request.call_count, 1)
        self.assertEqual(api.request.call_args.args[1]["status"], "offline")


if __name__ == "__main__":
    unittest.main()
