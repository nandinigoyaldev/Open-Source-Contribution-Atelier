# Plugin hook resource limits

Plugin hooks (`registry.execute_hook`) can run in a short-lived worker
subprocess with CPU, memory and wall-clock limits. It is **off by default**;
existing plugins keep running in-process.

## Settings (`backend/config/settings.py`)

| Setting | Default | Meaning |
|---|---|---|
| `PLUGIN_SANDBOX_ENABLED` | `False` (env `PLUGIN_SANDBOX_ENABLED=1`) | Run hooks in the worker |
| `PLUGIN_SANDBOX_DEFAULT_LIMITS` | `timeout_seconds=5, cpu_seconds=5, memory_mb=512` | Limits for every plugin |
| `PLUGIN_SANDBOX_LIMITS` | `{}` | Per-plugin overrides, e.g. `{"github_stats": {"timeout_seconds": 2}}` |
| `PLUGIN_SANDBOX_CIRCUIT_THRESHOLD` | `3` | Consecutive limit violations before the plugin is skipped |
| `PLUGIN_SANDBOX_CIRCUIT_COOLDOWN` | `300` | Seconds before one trial run is allowed again |

Invalid or non-positive values fall back to the defaults.

## Results

`registry.execute_hook_detailed(name, ...)` returns one `HookResult` per plugin
with `status` in `ok`, `error`, `timeout`, `cpu_limit`, `memory_limit`,
`crashed`, `circuit_open`, plus duration, peak memory and CPU seconds where the
platform reports them. `execute_hook` keeps its old shape (`[(plugin, value)]`)
and omits failed plugins. Nothing raises into the request.
Every sandboxed run is logged to the `apps.plugins.audit` logger.

## Enforcement per platform

| Limit | Linux / macOS | Windows |
|---|---|---|
| Wall clock | parent kills the process group | parent terminates the Job Object |
| CPU | `RLIMIT_CPU` + parent watchdog (`/proc`, Linux) | Job Object user-time limit + watchdog |
| Memory | `RLIMIT_AS` (falls back to `RLIMIT_DATA`) + watchdog (Linux) | Job Object per-process memory limit + watchdog |

macOS has no `/proc`, so only the rlimits and the wall-clock timeout apply there
(and `RLIMIT_AS` may be refused by the kernel; the result lists what was applied).

## Constraints and limits of the guarantee

- Arguments and return values must be JSON serializable.
- The worker does not call `django.setup()`: sandboxed hooks cannot use the ORM
  and do not see app secrets (the environment is reduced to an allowlist).
- This protects the web process from runaway loops, allocation bombs and hangs.
  It is **not a security sandbox**: the plugin has the same OS user, filesystem
  and network access. Memory on Windows is the committed private bytes, on
  Linux `RLIMIT_AS` is virtual address space, so set `memory_mb` with headroom.
- Polling-based checks run every ~20 ms, so a fast allocation can overshoot
  briefly where only the watchdog applies (Linux without a failing rlimit).
- The circuit breaker state is per process and in memory.
