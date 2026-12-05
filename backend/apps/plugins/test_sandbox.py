import os
import shutil
import sys
import tempfile
import textwrap
from unittest import mock

from django.test import SimpleTestCase, override_settings

from . import sandbox
from .sandbox import (
    STATUS_CIRCUIT_OPEN,
    STATUS_CPU_LIMIT,
    STATUS_CRASHED,
    STATUS_ERROR,
    STATUS_MEMORY_LIMIT,
    STATUS_OK,
    STATUS_TIMEOUT,
    SandboxLimits,
    get_limits,
    run_hook_sandboxed,
)

PLUGIN_SOURCE = textwrap.dedent("""
    import os, time

    def good(x=1):
        print("noisy plugin output")
        return {"doubled": x * 2}

    def cpu_burn():
        while True:
            pass

    def sleeper():
        time.sleep(60)

    def memory_hog():
        chunks = []
        while True:
            chunks.append(bytearray(b"x" * (8 * 1024 * 1024)))

    def raises():
        raise ValueError("boom")

    def hard_crash():
        os._exit(3)

    def unserializable():
        return object()
    """)


class PluginFixtureMixin(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.plugin_dir = tempfile.mkdtemp(prefix="atelier_plugin_")
        with open(os.path.join(cls.plugin_dir, "limit_plugin.py"), "w") as fh:
            fh.write(PLUGIN_SOURCE)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.plugin_dir, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        sandbox.circuit_breaker.reset()

    def run_plugin(self, func, limits=None, **kwargs):
        limits = limits or SandboxLimits(
            timeout_seconds=15, cpu_seconds=10, memory_mb=256
        )
        return run_hook_sandboxed(
            "limit_plugin",
            func,
            "limit_plugin",
            func,
            sys_path=[self.plugin_dir],
            limits=limits,
            **kwargs,
        )


class SandboxTests(PluginFixtureMixin):

    def test_well_behaved_plugin_returns_value(self):
        res = self.run_plugin("good", kwargs={"x": 21})
        self.assertEqual(res.status, STATUS_OK, res.error)
        self.assertEqual(res.value, {"doubled": 42})
        self.assertTrue(res.sandboxed)
        self.assertIn("wall_clock_timeout", res.enforced_by)

    def test_plugin_print_does_not_corrupt_result(self):
        res = self.run_plugin("good")
        self.assertEqual(res.value, {"doubled": 2})

    def test_sleeping_plugin_is_killed_by_timeout(self):
        res = self.run_plugin(
            "sleeper", SandboxLimits(timeout_seconds=1, cpu_seconds=10, memory_mb=256)
        )
        self.assertEqual(res.status, STATUS_TIMEOUT)
        self.assertLess(res.duration, 8)

    def test_cpu_burning_plugin_hits_cpu_limit(self):
        res = self.run_plugin(
            "cpu_burn", SandboxLimits(timeout_seconds=20, cpu_seconds=1, memory_mb=256)
        )
        self.assertEqual(res.status, STATUS_CPU_LIMIT, res.error)
        self.assertLess(res.duration, 15)

    def test_memory_hog_hits_memory_limit(self):
        res = self.run_plugin(
            "memory_hog",
            SandboxLimits(timeout_seconds=20, cpu_seconds=15, memory_mb=128),
        )
        self.assertEqual(res.status, STATUS_MEMORY_LIMIT, res.error)

    def test_raising_plugin_returns_error(self):
        res = self.run_plugin("raises")
        self.assertEqual(res.status, STATUS_ERROR)
        self.assertIn("boom", res.error)

    def test_hard_crash_returns_crashed(self):
        res = self.run_plugin("hard_crash")
        self.assertEqual(res.status, STATUS_CRASHED)
        self.assertIn("3", res.error)

    def test_unserializable_result_is_an_error(self):
        res = self.run_plugin("unserializable")
        self.assertEqual(res.status, STATUS_ERROR)
        self.assertIn("serializable", res.error)

    def test_unserializable_arguments_are_an_error(self):
        res = self.run_plugin("good", args=(object(),))
        self.assertEqual(res.status, STATUS_ERROR)

    def test_missing_function_is_an_error(self):
        res = self.run_plugin("does_not_exist")
        self.assertEqual(res.status, STATUS_ERROR)

    def test_child_environment_hides_app_secrets(self):
        with mock.patch.dict(os.environ, {"SECRET_KEY": "super-secret"}):
            env = sandbox._child_env()
        self.assertNotIn("SECRET_KEY", env)

    @override_settings(
        PLUGIN_SANDBOX_CIRCUIT_THRESHOLD=2, PLUGIN_SANDBOX_CIRCUIT_COOLDOWN=300
    )
    def test_circuit_opens_after_repeated_violations_and_resets_on_success(self):
        tight = SandboxLimits(timeout_seconds=0.5, cpu_seconds=10, memory_mb=256)
        self.assertEqual(self.run_plugin("sleeper", tight).status, STATUS_TIMEOUT)
        self.assertEqual(self.run_plugin("sleeper", tight).status, STATUS_TIMEOUT)
        res = self.run_plugin("good")
        self.assertEqual(res.status, STATUS_CIRCUIT_OPEN)
        sandbox.circuit_breaker.reset("limit_plugin")
        self.assertEqual(self.run_plugin("good").status, STATUS_OK)

    @override_settings(
        PLUGIN_SANDBOX_CIRCUIT_THRESHOLD=2, PLUGIN_SANDBOX_CIRCUIT_COOLDOWN=300
    )
    def test_success_resets_violation_count(self):
        tight = SandboxLimits(timeout_seconds=0.5, cpu_seconds=10, memory_mb=256)
        self.run_plugin("sleeper", tight)
        self.assertEqual(self.run_plugin("good").status, STATUS_OK)
        self.run_plugin("sleeper", tight)
        self.assertEqual(self.run_plugin("good").status, STATUS_OK)

    @override_settings(
        PLUGIN_SANDBOX_CIRCUIT_THRESHOLD=1, PLUGIN_SANDBOX_CIRCUIT_COOLDOWN=100
    )
    def test_circuit_allows_trial_after_cooldown(self):
        tight = SandboxLimits(timeout_seconds=0.5, cpu_seconds=10, memory_mb=256)
        self.run_plugin("sleeper", tight)
        self.assertEqual(self.run_plugin("good").status, STATUS_CIRCUIT_OPEN)
        real = sandbox.time.monotonic()
        with mock.patch.object(sandbox.time, "monotonic", return_value=real + 1000):
            self.assertEqual(self.run_plugin("good").status, STATUS_OK)

    def test_audit_log_emitted_for_violations(self):
        with self.assertLogs("apps.plugins.audit", level="WARNING") as logs:
            self.run_plugin(
                "sleeper",
                SandboxLimits(timeout_seconds=0.5, cpu_seconds=10, memory_mb=256),
            )
        self.assertIn("status=timeout", logs.output[0])
        self.assertEqual(getattr(logs.records[0], "plugin"), "limit_plugin")

    @override_settings(
        PLUGIN_SANDBOX_DEFAULT_LIMITS={"timeout_seconds": 3, "memory_mb": 64},
        PLUGIN_SANDBOX_LIMITS={
            "slow": {"timeout_seconds": 9},
            "bad": {"memory_mb": -1},
        },
    )
    def test_limits_resolution(self):
        self.assertEqual(get_limits("other").timeout_seconds, 3)
        self.assertEqual(get_limits("other").memory_mb, 64)
        self.assertEqual(get_limits("slow").timeout_seconds, 9)
        self.assertEqual(get_limits("slow").memory_mb, 64)
        # invalid values fall back to the defaults
        self.assertEqual(get_limits("bad").memory_mb, 512)

    def test_sandbox_disabled_by_default(self):
        self.assertFalse(sandbox.sandbox_enabled())


class RegistryIntegrationTests(PluginFixtureMixin):
    """execute_hook with the sandbox switched on; reuses the plugin fixture."""

    def _registry_with(self, hooks):
        from .manifest import validate_manifest
        from .registry import PluginRegistry

        reg = PluginRegistry()
        reg.active_plugins["limit_plugin"] = validate_manifest(
            {
                "name": "limit_plugin",
                "display_name": "Limit",
                "version": "1.0.0",
                "api_version": "1.0.0",
                "description": "d",
                "author": "a",
                "entry_point": "limit_plugin",
                "hooks": hooks,
            }
        )
        return reg

    def test_in_process_default_is_unchanged(self):
        reg = self._registry_with({"on_x": "limit_plugin.good"})
        with mock.patch.dict(sys.modules):
            sys.path.insert(0, self.plugin_dir)
            try:
                results = reg.execute_hook("on_x")
            finally:
                sys.path.remove(self.plugin_dir)
        self.assertEqual(results, [("limit_plugin", {"doubled": 2})])

    def test_registry_runs_hooks_sandboxed_and_survives_failures(self):
        reg = self._registry_with(
            {"on_good": "limit_plugin.good", "on_sleep": "limit_plugin.sleeper"}
        )
        with override_settings(
            PLUGIN_SANDBOX_ENABLED=True,
            PLUGINS_DIR=self.plugin_dir,
            PLUGIN_SANDBOX_LIMITS={"limit_plugin": {"timeout_seconds": 1}},
        ):
            self.assertEqual(
                reg.execute_hook("on_good"), [("limit_plugin", {"doubled": 2})]
            )
            detailed = reg.execute_hook_detailed("on_sleep")
            self.assertEqual(detailed[0].status, STATUS_TIMEOUT)
            # legacy API simply omits the failed plugin; no exception
            self.assertEqual(reg.execute_hook("on_sleep"), [])
