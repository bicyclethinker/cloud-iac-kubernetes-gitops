"""离线验证平台入口重构；不运行 Docker、不访问云或现有配置。"""
import contextlib
import io
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import platformctl
import semaphore_setup


class LocalConfigTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.directory = self.root / "platform"
        self.directory.mkdir()
        self.key = self.root / "example.pem"
        self.key.write_text("test-only-key\n")
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(platformctl, "HERE", self.directory))
        stack.enter_context(patch.object(platformctl, "ROOT", self.root))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def test_init_copies_key_and_preserves_existing_config(self):
        platformctl.initialize(str(self.key))
        config = self.directory / ".env"
        original = config.read_bytes()
        values = platformctl.read_env()
        self.assertEqual(values["IAC_PROJECT_DIR"], str(self.root))
        self.assertEqual(len(values["NETBOX_READ_TOKEN_KEY"]), 12)
        self.assertEqual(len(values["NETBOX_WRITE_TOKEN_SECRET"]), 40)
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        copied = self.directory / "secrets/ecs_ssh_key"
        self.assertEqual(copied.read_bytes(), self.key.read_bytes())
        self.assertEqual(stat.S_IMODE(copied.stat().st_mode), 0o600)
        platformctl.initialize(str(self.key))
        self.assertEqual(config.read_bytes(), original)
        self.assertEqual(self.key.read_text(), "test-only-key\n")

    def test_moved_project_rejected_without_rewriting_config(self):
        platformctl.initialize(None)
        config = self.directory / ".env"
        original = config.read_bytes()
        with patch.object(platformctl, "ROOT", self.root / "moved"):
            with self.assertRaisesRegex(ValueError, "项目已移动"):
                platformctl.initialize(None)
        self.assertEqual(config.read_bytes(), original)

    def test_reset_only_changes_page_passwords(self):
        platformctl.initialize(None)
        before = platformctl.read_env()
        with patch.object(platformctl, "compose"), patch.object(platformctl, "Semaphore"):
            platformctl.reset_admin()
        after = platformctl.read_env()
        passwords = {"NETBOX_ADMIN_PASSWORD", "SEMAPHORE_ADMIN_PASSWORD"}
        self.assertEqual({key: value for key, value in after.items() if key not in passwords},
                         {key: value for key, value in before.items() if key not in passwords})
        self.assertTrue(all(after[key] == "admin" for key in passwords))


class FakeSemaphore:
    """内存中的 API，仅支持初始化对象；启动任务会直接使测试失败。"""
    ensure = semaphore_setup.Semaphore.ensure

    def __init__(self):
        self.collections = {}
        self.updates = []
        self.next_id = 1

    def request(self, path, data=None, method=None):
        if "tasks" in path or "templates" in path:
            raise AssertionError("初始化不能读写任务模板或启动任务")
        path = path.split("?", 1)[0]
        if method == "PUT":
            collection, entry_id = path.rsplit("/", 1)
            entry = next(item for item in self.collections[collection] if item["id"] == int(entry_id))
            entry.update(data)
            self.updates.append(entry_id)
            return entry
        entries = self.collections.setdefault(path, [])
        if data is None:
            return entries
        entry = dict(data, id=self.next_id)
        self.next_id += 1
        entries.append(entry)
        return entry


class StartupTests(unittest.TestCase):
    def test_setup_reuses_foundation_and_preserves_manual_templates(self):
        api = FakeSemaphore()
        manual = {"id": 99, "name": "学生创建的模板", "app": "bash"}
        api.collections["project/1/templates"] = [manual.copy()]
        with patch.object(semaphore_setup, "Semaphore", return_value=api), contextlib.redirect_stdout(io.StringIO()):
            semaphore_setup.setup_semaphore({})
            count = sum(len(items) for items in api.collections.values())
            semaphore_setup.setup_semaphore({})
        self.assertEqual(count, 6)
        self.assertEqual(sum(len(items) for items in api.collections.values()), count)
        self.assertEqual(api.collections["project/1/templates"], [manual])
        self.assertEqual(api.updates, [])

    def test_selftest_rejects_missing_or_unsafe_templates_before_running(self):
        good = {"id": 10, "name": "00 检查执行环境", "app": "bash",
                "playbook": "platform/jobs/run.sh", "arguments": '["check"]'}
        bad = {"id": 11, "name": "04 查看 NetBox 主机清单", "app": "bash",
               "playbook": "platform/jobs/run.sh", "arguments": '["destroy"]'}
        for templates in ([], [good], [good, bad], [good, good]):
            with self.subTest(templates=templates), patch.object(semaphore_setup, "Semaphore") as cls:
                cls.return_value.request.side_effect = [[{"id": 1, "name": "IaC Lab"}], templates]
                with self.assertRaises(ValueError):
                    semaphore_setup.check_semaphore_jobs({})
                self.assertEqual(cls.return_value.request.call_count, 2)

    def test_selftest_runs_only_validated_readonly_templates(self):
        templates = [
            {"id": 10, "name": "00 检查执行环境", "app": "bash",
             "playbook": "platform/jobs/run.sh", "arguments": '["check"]'},
            {"id": 11, "name": "04 查看 NetBox 主机清单", "app": "bash",
             "playbook": "platform/jobs/run.sh", "arguments": '["inventory"]'},
        ]
        with patch.object(semaphore_setup, "Semaphore") as cls, contextlib.redirect_stdout(io.StringIO()):
            cls.return_value.request.side_effect = [
                [{"id": 1, "name": "IaC Lab"}], templates,
                {"id": 20}, {"status": "success"}, {"id": 21}, {"status": "success"}]
            semaphore_setup.check_semaphore_jobs({})
            posts = [call for call in cls.return_value.request.call_args_list if len(call.args) == 2]
            self.assertEqual([call.args[1] for call in posts], [{"template_id": 10}, {"template_id": 11}])

    def test_failed_start_does_not_initialize_objects(self):
        with patch.object(platformctl, "read_env", return_value={}), \
             patch.object(platformctl.shutil, "disk_usage") as disk, \
             patch.object(platformctl, "compose", side_effect=RuntimeError("failed")), \
             patch.object(platformctl, "bootstrap") as bootstrap, \
             patch.object(platformctl, "verify") as verify:
            disk.return_value.free = 20 * 1024 ** 3
            with self.assertRaises(RuntimeError):
                platformctl.start_platform()
            bootstrap.assert_not_called()
            verify.assert_not_called()

    def test_startup_checks_do_not_depend_on_manual_netbox_config(self):
        with patch.object(platformctl, "compose") as compose:
            platformctl.verify()
        calls = [call.args for call in compose.call_args_list]
        self.assertFalse(any("inventory" in call for call in calls))
        syntax = [call for call in calls if "--syntax-check" in call]
        self.assertEqual(len(syntax), 2)
        self.assertTrue(all("localhost," in call for call in syntax))

    def test_stop_only_stops_compose(self):
        with patch.object(sys, "argv", ["platformctl.py", "stop"]), \
             patch.object(platformctl, "compose") as compose, \
             contextlib.redirect_stdout(io.StringIO()):
            platformctl.main()
        compose.assert_called_once_with("stop")


if __name__ == "__main__":
    unittest.main()
