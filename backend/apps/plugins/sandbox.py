"""Resource-limited execution of plugin hooks.

Plugin hooks can optionally run in a short-lived worker subprocess
(``sandbox_worker.py``) with a wall-clock timeout, a CPU-time limit and a memory
limit. A hook that blows a limit is killed and reported as a structured
``HookResult``; the request that triggered the hook is never affected.

What is enforced where
----------------------
* Everywhere: wall-clock timeout (parent kills the process tree), parent-side
  watchdog polling CPU time and memory where the OS exposes them
  (Windows via ctypes, Linux via /proc).
* Linux/macOS: ``resource.setrlimit`` (RLIMIT_CPU, RLIMIT_AS) in the child.
* Windows: a Job Object with a per-process memory limit and
  kill-on-close, assigned right after the child starts.

This is a *resource guard*, not a security sandbox. The plugin still runs as
the same OS user with the same filesystem and network access; it only protects
the web worker from runaway loops, allocation bombs and hangs. Memory limits
are checked by polling on platforms without an enforcing limit, so a very fast
allocation can overshoot before it is killed.
"""

import json
import logging
import math
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings

logger = logging.getLogger(__name__)
audit_logger = logging.getLogger("apps.plugins.audit")

WORKER_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "sandbox_worker.py"
)

STATUS_OK = "ok"
STATUS_ERROR = "error"
STATUS_TIMEOUT = "timeout"
STATUS_CPU_LIMIT = "cpu_limit"
STATUS_MEMORY_LIMIT = "memory_limit"
STATUS_CRASHED = "crashed"
STATUS_CIRCUIT_OPEN = "circuit_open"

# Statuses that count towards opening the circuit breaker.
VIOLATION_STATUSES = frozenset({STATUS_TIMEOUT, STATUS_CPU_LIMIT, STATUS_MEMORY_LIMIT})

MAX_OUTPUT_BYTES = 1024 * 1024
_ENV_ALLOWLIST = (
    "PATH",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "TEMP",
    "TMP",
    "TMPDIR",
    "LANG",
    "LC_ALL",
    "HOME",
)


@dataclass(frozen=True)
class SandboxLimits:
    timeout_seconds: float = 5.0
    cpu_seconds: float = 5.0
    memory_mb: int = 512


@dataclass
class HookResult:
    plugin: str
    hook: str
    status: str
    value: Any = None
    error: str = ""
    duration: float = 0.0
    peak_memory_bytes: Optional[int] = None
    cpu_seconds: Optional[float] = None
    enforced_by: List[str] = field(default_factory=list)
    sandboxed: bool = False

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def sandbox_enabled() -> bool:
    return bool(getattr(settings, "PLUGIN_SANDBOX_ENABLED", False))


def _positive(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 and math.isfinite(number) else default


def get_limits(plugin_name: str) -> SandboxLimits:
    """Resolve limits: built-in defaults < PLUGIN_SANDBOX_DEFAULT_LIMITS < per-plugin."""
    base = SandboxLimits()
    merged: Dict[str, Any] = {}
    merged.update(getattr(settings, "PLUGIN_SANDBOX_DEFAULT_LIMITS", {}) or {})
    merged.update(
        (getattr(settings, "PLUGIN_SANDBOX_LIMITS", {}) or {}).get(plugin_name, {})
    )
    return SandboxLimits(
        timeout_seconds=_positive(merged.get("timeout_seconds"), base.timeout_seconds),
        cpu_seconds=_positive(merged.get("cpu_seconds"), base.cpu_seconds),
        memory_mb=int(_positive(merged.get("memory_mb"), base.memory_mb)),
    )


# ---------------------------------------------------------------------------
# Circuit breaker
# ---------------------------------------------------------------------------


class CircuitBreaker:
    """Stops running a plugin after repeated limit violations (per process)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._state: Dict[str, Tuple[int, float]] = {}  # name -> (failures, open_until)

    @staticmethod
    def _config() -> Tuple[int, float]:
        threshold = int(getattr(settings, "PLUGIN_SANDBOX_CIRCUIT_THRESHOLD", 3))
        cooldown = float(getattr(settings, "PLUGIN_SANDBOX_CIRCUIT_COOLDOWN", 300))
        return threshold, cooldown

    def is_open(self, plugin: str) -> bool:
        with self._lock:
            failures, open_until = self._state.get(plugin, (0, 0.0))
            if open_until and time.monotonic() >= open_until:
                # Cooldown over: allow one trial run (half-open).
                self._state[plugin] = (failures, 0.0)
                return False
            return open_until > 0

    def record(self, plugin: str, status: str) -> None:
        threshold, cooldown = self._config()
        with self._lock:
            failures, _ = self._state.get(plugin, (0, 0.0))
            if status == STATUS_OK:
                self._state.pop(plugin, None)
            elif status in VIOLATION_STATUSES:
                failures += 1
                open_until = (
                    time.monotonic() + cooldown if failures >= threshold else 0.0
                )
                self._state[plugin] = (failures, open_until)

    def reset(self, plugin: Optional[str] = None) -> None:
        with self._lock:
            if plugin is None:
                self._state.clear()
            else:
                self._state.pop(plugin, None)


circuit_breaker = CircuitBreaker()


# ---------------------------------------------------------------------------
# Platform helpers
# ---------------------------------------------------------------------------


class _ProcessGuard:
    """Platform-specific limit enforcement and usage sampling for one child."""

    def __init__(self, proc: "subprocess.Popen", limits: SandboxLimits):
        self.proc = proc
        self.limits = limits
        self.enforced_by: List[str] = []
        self._win = None
        if os.name == "nt":
            self._setup_windows()

    # -- Windows: see sandbox_windows.py ----------------------------------
    def _setup_windows(self) -> None:
        from .sandbox_windows import WindowsJob

        self._win = WindowsJob(
            self.proc.pid, self.limits.cpu_seconds, self.limits.memory_mb
        )
        if self._win.attached:
            self.enforced_by += ["job_object_memory", "job_object_cpu"]

    def resume(self) -> None:
        if self._win:
            self._win.resume()

    # -- Linux -----------------------------------------------------------
    def _linux_memory(self) -> Optional[int]:
        try:
            with open(f"/proc/{self.proc.pid}/statm") as fh:
                return int(fh.read().split()[1]) * getattr(os, "sysconf")(
                    "SC_PAGE_SIZE"
                )
        except (OSError, ValueError, IndexError):
            return None

    def _linux_cpu(self) -> Optional[float]:
        try:
            with open(f"/proc/{self.proc.pid}/stat") as fh:
                parts = fh.read().rsplit(")", 1)[1].split()
            return (int(parts[11]) + int(parts[12])) / getattr(os, "sysconf")(
                "SC_CLK_TCK"
            )
        except (OSError, ValueError, IndexError):
            return None

    # -- Public ----------------------------------------------------------
    def memory_bytes(self) -> Optional[int]:
        if os.name == "nt":
            return self._win.memory_bytes() if self._win else None
        if sys.platform.startswith("linux"):
            return self._linux_memory()
        return None

    def cpu_seconds(self) -> Optional[float]:
        if os.name == "nt":
            return self._win.cpu_seconds() if self._win else None
        if sys.platform.startswith("linux"):
            return self._linux_cpu()
        return None

    def kill(self) -> None:
        try:
            if os.name == "nt":
                if self._win:
                    self._win.terminate()
                self.proc.kill()
            else:
                import signal

                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    self.proc.kill()
        except OSError:
            pass

    def close(self) -> None:
        if os.name == "nt":
            if self._win:
                self._win.close()
                self._win = None


def _child_env() -> Dict[str, str]:
    """Minimal environment: no SECRET_KEY, DB URLs or other app secrets."""
    env = {k: os.environ[k] for k in _ENV_ALLOWLIST if k in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def _audit(result: HookResult, limits: SandboxLimits) -> None:
    level = logging.INFO if result.ok else logging.WARNING
    audit_logger.log(
        level,
        "plugin hook %s.%s status=%s duration=%.3fs peak_mem=%s cpu=%s",
        result.plugin,
        result.hook,
        result.status,
        result.duration,
        result.peak_memory_bytes,
        result.cpu_seconds,
        extra={
            "plugin": result.plugin,
            "hook": result.hook,
            "status": result.status,
            "duration": result.duration,
            "limits": {
                "timeout_seconds": limits.timeout_seconds,
                "cpu_seconds": limits.cpu_seconds,
                "memory_mb": limits.memory_mb,
            },
            "enforced_by": result.enforced_by,
            "error": result.error,
        },
    )


def run_hook_sandboxed(
    plugin: str,
    hook: str,
    module_path: str,
    function: str,
    args: tuple = (),
    kwargs: Optional[dict] = None,
    sys_path: Optional[List[str]] = None,
    limits: Optional[SandboxLimits] = None,
) -> HookResult:
    """Run ``module_path.function(*args, **kwargs)`` in a limited subprocess.

    Never raises: every failure mode is returned as a ``HookResult``. Arguments
    and the return value must be JSON serializable.
    """
    limits = limits or get_limits(plugin)

    if circuit_breaker.is_open(plugin):
        result = HookResult(
            plugin,
            hook,
            STATUS_CIRCUIT_OPEN,
            error="plugin disabled after repeated limit violations",
            sandboxed=True,
        )
        _audit(result, limits)
        return result

    result = _run(
        plugin, hook, module_path, function, args, kwargs or {}, sys_path or [], limits
    )
    circuit_breaker.record(plugin, result.status)
    _audit(result, limits)
    return result


def _run(
    plugin, hook, module_path, function, args, kwargs, sys_path, limits
) -> HookResult:
    result = HookResult(plugin, hook, STATUS_ERROR, sandboxed=True)
    try:
        payload = json.dumps(
            {
                "module": module_path,
                "function": function,
                "args": list(args),
                "kwargs": kwargs,
                "sys_path": sys_path,
                "limits": {
                    "cpu_seconds": limits.cpu_seconds,
                    "memory_mb": limits.memory_mb,
                },
            }
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        result.error = f"hook arguments are not JSON serializable: {exc}"
        return result

    popen_kwargs: Dict[str, Any] = {}
    if os.name == "nt":
        from .sandbox_windows import CREATE_SUSPENDED

        popen_kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW") | CREATE_SUSPENDED
        )
    else:
        popen_kwargs["start_new_session"] = True

    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            [sys.executable, "-I", WORKER_PATH],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_child_env(),
            **popen_kwargs,
        )
    except OSError as exc:
        result.error = f"could not start sandbox worker: {exc}"
        return result

    guard = _ProcessGuard(proc, limits)
    guard.resume()
    result.enforced_by = list(guard.enforced_by) + ["wall_clock_timeout"]
    if os.name != "nt":
        result.enforced_by += ["RLIMIT_CPU", "RLIMIT_AS"]  # confirmed by the worker
    if guard.memory_bytes() is not None:
        result.enforced_by.append("memory_watchdog")

    box: Dict[str, Any] = {}

    def _communicate():
        try:
            box["out"] = proc.communicate(payload)  # type: ignore[arg-type]
        except Exception as exc:  # pragma: no cover
            box["exc"] = exc

    thread = threading.Thread(target=_communicate, daemon=True)
    thread.start()

    violation = None
    peak = 0
    cpu = None
    memory_cap = limits.memory_mb * 1024 * 1024
    try:
        while thread.is_alive():
            thread.join(0.02)
            if not thread.is_alive():
                break
            mem = guard.memory_bytes()
            if mem:
                peak = max(peak, mem)
            used_cpu = guard.cpu_seconds()
            if used_cpu is not None:
                cpu = used_cpu
            if time.monotonic() - started > limits.timeout_seconds:
                violation = STATUS_TIMEOUT
            elif mem and mem > memory_cap:
                violation = STATUS_MEMORY_LIMIT
            elif cpu is not None and cpu > limits.cpu_seconds:
                violation = STATUS_CPU_LIMIT
            if violation:
                guard.kill()
                break
        thread.join(2.0)
    finally:
        guard.close()
        if proc.poll() is None:
            guard.kill()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:  # pragma: no cover
            pass

    result.duration = round(time.monotonic() - started, 4)
    result.peak_memory_bytes = peak or None
    result.cpu_seconds = round(cpu, 3) if cpu is not None else None

    if violation:
        result.status = violation
        result.error = {
            STATUS_TIMEOUT: f"exceeded wall-clock timeout of {limits.timeout_seconds}s",
            STATUS_MEMORY_LIMIT: f"exceeded memory limit of {limits.memory_mb}MB",
            STATUS_CPU_LIMIT: f"exceeded CPU limit of {limits.cpu_seconds}s",
        }[violation]
        return result

    if "out" not in box:
        result.error = "sandbox worker output could not be read"
        return result

    stdout, stderr = box["out"]
    if stderr:
        logger.debug(
            "plugin %s stderr: %s", plugin, stderr[-2000:].decode("utf-8", "replace")
        )
    code = proc.returncode

    parsed = None
    if stdout and len(stdout) <= MAX_OUTPUT_BYTES:
        try:
            parsed = json.loads(stdout.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            parsed = None
    elif stdout:
        result.error = "hook result exceeds the maximum allowed size"
        return result

    if isinstance(parsed, dict) and parsed.get("status") in (
        STATUS_OK,
        STATUS_ERROR,
        STATUS_MEMORY_LIMIT,
    ):
        if os.name != "nt":
            # Report only the rlimits the worker actually managed to apply.
            result.enforced_by = [
                e for e in result.enforced_by if not e.startswith("RLIMIT_")
            ]
            result.enforced_by += list(parsed.get("applied", []))
        result.status = parsed["status"]
        result.value = parsed.get("value")
        result.error = parsed.get("error", "")
        if result.status == STATUS_MEMORY_LIMIT:
            result.error = f"exceeded memory limit of {limits.memory_mb}MB"
        return result

    # No result document: the process died before reporting.
    if os.name != "nt" and code is not None and code < 0 and -code in _cpu_signals():
        result.status = STATUS_CPU_LIMIT
        result.error = f"exceeded CPU limit of {limits.cpu_seconds}s"
    elif os.name == "nt" and cpu is not None and cpu >= limits.cpu_seconds * 0.9:
        result.status = STATUS_CPU_LIMIT
        result.error = f"exceeded CPU limit of {limits.cpu_seconds}s"
    else:
        result.status = STATUS_CRASHED
        result.error = f"sandbox worker exited without a result (exit code {code})"
    return result


def _cpu_signals() -> Tuple[int, ...]:
    import signal

    return (getattr(signal, "SIGXCPU"),) if hasattr(signal, "SIGXCPU") else ()
