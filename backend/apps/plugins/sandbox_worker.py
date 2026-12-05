"""Child-process entry point for sandboxed plugin hooks.

This file is executed as a script (``python -I sandbox_worker.py``) by
``apps.plugins.sandbox``. It must stay standard-library only and must not
import Django or anything from the ``apps`` package: the whole point is that
plugin code runs in a small, disposable interpreter with the limits already
applied.

Protocol: one JSON document is read from stdin; one JSON document is written to
the *original* stdout. Anything the plugin prints is redirected to stderr so it
cannot corrupt the result.
"""

import importlib
import json
import math
import os
import sys


def _apply_rlimits(limits):
    """Apply POSIX resource limits. Returns the names that were applied."""
    applied = []
    try:
        import resource  # type: ignore[import-not-found]
    except ImportError:  # Windows: limits are applied by the parent instead.
        return applied

    cpu = limits.get("cpu_seconds")
    if cpu:
        soft = max(1, math.ceil(cpu))
        try:
            getattr(resource, "setrlimit")(
                getattr(resource, "RLIMIT_CPU"), (soft, soft + 1)
            )
            applied.append("RLIMIT_CPU")
        except (ValueError, OSError):
            pass

    memory_mb = limits.get("memory_mb")
    if memory_mb:
        size = int(memory_mb) * 1024 * 1024
        for name in ("RLIMIT_AS", "RLIMIT_DATA"):
            limit_id = getattr(resource, name, None)
            if limit_id is None:
                continue
            try:
                getattr(resource, "setrlimit")(limit_id, (size, size))
                applied.append(name)
                break
            except (ValueError, OSError):
                continue
    return applied


def main():
    # Keep a private copy of the real stdout for the result, then point fd 1 at
    # stderr so plugin print() output cannot interfere with the protocol.
    result_stream = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr

    payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    applied = _apply_rlimits(payload.get("limits", {}))

    out = {"status": "ok", "value": None, "applied": applied}
    try:
        for path in reversed(payload.get("sys_path", [])):
            if path not in sys.path:
                sys.path.insert(0, path)
        module = importlib.import_module(payload["module"])
        handler = getattr(module, payload["function"])
        out["value"] = handler(*payload.get("args", []), **payload.get("kwargs", {}))
        try:
            data = json.dumps(out)
        except (TypeError, ValueError) as exc:
            out = {
                "status": "error",
                "error": f"hook result is not JSON serializable: {exc}",
                "applied": applied,
            }
            data = json.dumps(out)
    except MemoryError:
        data = json.dumps(
            {"status": "memory_limit", "error": "MemoryError", "applied": applied}
        )
    except BaseException as exc:  # noqa: BLE001 - report everything to the parent
        data = json.dumps(
            {
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
                "applied": applied,
            }
        )
    result_stream.write(data.encode("utf-8"))
    result_stream.flush()


if __name__ == "__main__":
    main()
