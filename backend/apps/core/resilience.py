"""
Centralized circuit breaker manager for external third-party API calls
(GitHub API, Stripe, OpenAI) using ``pybreaker`` and Prometheus metrics.

States:
  * CLOSED    (0) — normal operation; failures are counted.
  * OPEN      (1) — failing fast with ``ServiceTemporarilyUnavailableError`` without network I/O.
  * HALF-OPEN (2) — after ``reset_timeout`` seconds, allows a trial call to probe recovery.
"""

from __future__ import annotations

import functools
import logging
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

STATE_CLOSED = "closed"
STATE_OPEN = "open"
STATE_HALF_OPEN = "half_open"

STATE_VALUES = {
    STATE_CLOSED: 0,
    STATE_OPEN: 1,
    STATE_HALF_OPEN: 2,
}

try:
    import pybreaker  # type: ignore

    _PYBREAKER_AVAILABLE = True
except ImportError:
    pybreaker = None  # type: ignore[assignment]
    _PYBREAKER_AVAILABLE = False

try:
    from prometheus_client import Counter, Gauge

    CIRCUIT_BREAKER_STATE = Gauge(
        "circuit_breaker_state",
        "Current circuit breaker state (0=closed, 1=open, 2=half_open)",
        ["service"],
    )
    CIRCUIT_BREAKER_TRANSITIONS_TOTAL = Counter(
        "circuit_breaker_transitions_total",
        "Total circuit breaker state transitions",
        ["service", "from_state", "to_state"],
    )
    CIRCUIT_BREAKER_FAILURES_TOTAL = Counter(
        "circuit_breaker_failures_total",
        "Total failures recorded by circuit breakers",
        ["service"],
    )
    CIRCUIT_BREAKER_SHORT_CIRCUITS_TOTAL = Counter(
        "circuit_breaker_short_circuits_total",
        "Total calls rejected fast while circuit was OPEN",
        ["service"],
    )
except Exception:
    CIRCUIT_BREAKER_STATE = None
    CIRCUIT_BREAKER_TRANSITIONS_TOTAL = None
    CIRCUIT_BREAKER_FAILURES_TOTAL = None
    CIRCUIT_BREAKER_SHORT_CIRCUITS_TOTAL = None


class CircuitOpenError(Exception):
    """Exception raised when a circuit breaker is open."""


class ServiceTemporarilyUnavailableError(CircuitOpenError):
    """
    Raised immediately when an external service's circuit breaker is OPEN,
    failing fast without performing network requests.
    """

    def __init__(
        self,
        service_name: str,
        message: Optional[str] = None,
        retry_after: Optional[float] = None,
    ):
        self.service_name = service_name
        self.retry_after = retry_after
        self.state = STATE_OPEN
        super().__init__(
            message
            or f"Service '{service_name}' is temporarily unavailable (circuit OPEN)."
        )


class TransientExternalServiceError(Exception):
    """Raised on 5xx HTTP responses or timeouts from an external API."""

    def __init__(
        self, service_name: str, status_code: Optional[int] = None, detail: str = ""
    ):
        self.service_name = service_name
        self.status_code = status_code
        super().__init__(
            detail or f"Transient error from '{service_name}' (status={status_code})"
        )


@dataclass(frozen=True)
class ServiceBreakerConfig:
    service: str
    fail_max: int = 5
    reset_timeout: int = 30


DEFAULT_SERVICE_BREAKER_CONFIGS: dict[str, ServiceBreakerConfig] = {
    "github": ServiceBreakerConfig(service="github", fail_max=5, reset_timeout=30),
    "stripe": ServiceBreakerConfig(service="stripe", fail_max=5, reset_timeout=30),
    "openai": ServiceBreakerConfig(service="openai", fail_max=5, reset_timeout=30),
}


def _record_prometheus_state(service: str, state_name: str) -> None:
    if CIRCUIT_BREAKER_STATE is not None:
        try:
            CIRCUIT_BREAKER_STATE.labels(service=service).set(
                STATE_VALUES.get(state_name, 0)
            )
        except Exception:
            pass


def _record_prometheus_transition(service: str, old_state: str, new_state: str) -> None:
    _record_prometheus_state(service, new_state)
    if CIRCUIT_BREAKER_TRANSITIONS_TOTAL is not None:
        try:
            CIRCUIT_BREAKER_TRANSITIONS_TOTAL.labels(
                service=service, from_state=old_state, to_state=new_state
            ).inc()
        except Exception:
            pass


def _record_prometheus_failure(service: str) -> None:
    if CIRCUIT_BREAKER_FAILURES_TOTAL is not None:
        try:
            CIRCUIT_BREAKER_FAILURES_TOTAL.labels(service=service).inc()
        except Exception:
            pass


def _record_prometheus_short_circuit(service: str) -> None:
    if CIRCUIT_BREAKER_SHORT_CIRCUITS_TOTAL is not None:
        try:
            CIRCUIT_BREAKER_SHORT_CIRCUITS_TOTAL.labels(service=service).inc()
        except Exception:
            pass


def _normalize_pybreaker_state(state_obj: Any) -> str:
    raw = str(getattr(state_obj, "name", state_obj) or STATE_CLOSED).lower()
    if "half" in raw:
        return STATE_HALF_OPEN
    if "open" in raw:
        return STATE_OPEN
    return STATE_CLOSED


if _PYBREAKER_AVAILABLE:

    class PrometheusCircuitBreakerListener(pybreaker.CircuitBreakerListener):  # type: ignore[misc]
        """Listener that updates Prometheus gauges/counters on pybreaker events."""

        def __init__(self, service_name: str):
            self.service_name = service_name
            _record_prometheus_state(service_name, STATE_CLOSED)

        def state_change(self, cb, old_state, new_state):
            old_name = _normalize_pybreaker_state(old_state)
            new_name = _normalize_pybreaker_state(new_state)
            _record_prometheus_transition(self.service_name, old_name, new_name)
            logger.warning(
                "Circuit breaker '%s' transitioned %s -> %s",
                self.service_name,
                old_name.upper(),
                new_name.upper(),
            )

        def failure(self, cb, exc):
            _record_prometheus_failure(self.service_name)

        def success(self, cb):
            _record_prometheus_state(
                self.service_name, _normalize_pybreaker_state(cb.current_state)
            )


class _FallbackCircuitBreaker:
    """
    Thread-safe pybreaker-compatible fallback used when ``pybreaker`` is not
    installed in the current Python environment.
    """

    def __init__(
        self,
        *,
        name: str,
        fail_max: int = 5,
        reset_timeout: int = 30,
        exclude: Iterable[type[BaseException]] = (),
    ):
        self.name = name
        self.fail_max = fail_max
        self.reset_timeout = reset_timeout
        self.exclude = tuple(exclude)
        self._lock = threading.Lock()
        self._state = STATE_CLOSED
        self._fail_counter = 0
        self._opened_at: Optional[float] = None
        _record_prometheus_state(self.name, STATE_CLOSED)

    @property
    def current_state(self) -> str:
        with self._lock:
            if (
                self._state == STATE_OPEN
                and self._opened_at is not None
                and (time.monotonic() - self._opened_at) >= self.reset_timeout
            ):
                self._transition(STATE_HALF_OPEN)
            return self._state

    @property
    def fail_counter(self) -> int:
        return self._fail_counter

    def _transition(self, new_state: str) -> None:
        old_state = self._state
        if old_state == new_state:
            return
        self._state = new_state
        if new_state == STATE_OPEN:
            self._opened_at = time.monotonic()
        elif new_state == STATE_CLOSED:
            self._opened_at = None
            self._fail_counter = 0
        _record_prometheus_transition(self.name, old_state, new_state)

    def call(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        state = self.current_state
        if state == STATE_OPEN:
            _record_prometheus_short_circuit(self.name)
            raise ServiceTemporarilyUnavailableError(
                self.name, retry_after=float(self.reset_timeout)
            )

        try:
            result = func(*args, **kwargs)
        except BaseException as exc:
            if self.exclude and isinstance(exc, self.exclude):
                with self._lock:
                    if self._state == STATE_HALF_OPEN:
                        self._transition(STATE_CLOSED)
                raise
            _record_prometheus_failure(self.name)
            with self._lock:
                self._fail_counter += 1
                if (
                    self._state == STATE_HALF_OPEN
                    or self._fail_counter >= self.fail_max
                ):
                    self._transition(STATE_OPEN)
            raise

        with self._lock:
            if self._state == STATE_HALF_OPEN:
                self._transition(STATE_CLOSED)
            else:
                self._fail_counter = 0
        return result


class CircuitBreakerManager:
    """
    Centralized registry and manager for per-service ``pybreaker`` circuit breakers.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._breakers: dict[str, Any] = {}

    def get_config(self, service_name: str) -> ServiceBreakerConfig:
        key = service_name.strip().lower()
        base = DEFAULT_SERVICE_BREAKER_CONFIGS.get(
            key,
            ServiceBreakerConfig(
                service=key,
                fail_max=int(getattr(settings, "CIRCUIT_BREAKER_FAILURE_THRESHOLD", 5)),
                reset_timeout=int(
                    getattr(settings, "CIRCUIT_BREAKER_RESET_TIMEOUT", 30)
                ),
            ),
        )
        overrides = getattr(settings, "CIRCUIT_BREAKER_SERVICES", None)
        if isinstance(overrides, dict) and isinstance(overrides.get(key), dict):
            svc_cfg = overrides[key]
            return ServiceBreakerConfig(
                service=key,
                fail_max=int(svc_cfg.get("fail_max", base.fail_max)),
                reset_timeout=int(svc_cfg.get("reset_timeout", base.reset_timeout)),
            )
        return base

    def get_breaker(
        self,
        service_name: str,
        *,
        exclude: Iterable[type[BaseException]] = (),
    ) -> Any:
        key = service_name.strip().lower()
        with self._lock:
            if key in self._breakers:
                return self._breakers[key]

            cfg = self.get_config(key)
            if _PYBREAKER_AVAILABLE:
                breaker = pybreaker.CircuitBreaker(
                    fail_max=cfg.fail_max,
                    reset_timeout=cfg.reset_timeout,
                    exclude=list(exclude),
                    listeners=[PrometheusCircuitBreakerListener(key)],
                    name=key,
                )
            else:
                breaker = _FallbackCircuitBreaker(
                    name=key,
                    fail_max=cfg.fail_max,
                    reset_timeout=cfg.reset_timeout,
                    exclude=exclude,
                )
            self._breakers[key] = breaker
            return breaker

    def call(
        self,
        service_name: str,
        func: Callable[..., Any],
        *args: Any,
        exclude: Iterable[type[BaseException]] = (),
        **kwargs: Any,
    ) -> Any:
        breaker = self.get_breaker(service_name, exclude=exclude)
        try:
            return breaker.call(func, *args, **kwargs)
        except ServiceTemporarilyUnavailableError:
            raise
        except Exception as exc:
            if _PYBREAKER_AVAILABLE and isinstance(exc, pybreaker.CircuitBreakerError):
                _record_prometheus_short_circuit(service_name)
                cfg = self.get_config(service_name)
                raise ServiceTemporarilyUnavailableError(
                    service_name, retry_after=float(cfg.reset_timeout)
                ) from exc
            raise

    def get_state(self, service_name: str) -> str:
        breaker = self.get_breaker(service_name)
        return _normalize_pybreaker_state(breaker.current_state)

    def reset(self, service_name: Optional[str] = None) -> None:
        with self._lock:
            if service_name is not None:
                self._breakers.pop(service_name.strip().lower(), None)
            else:
                self._breakers.clear()


circuit_breaker_manager = CircuitBreakerManager()


def get_circuit_breaker(
    service_name: str, *, exclude: Iterable[type[BaseException]] = ()
):
    return circuit_breaker_manager.get_breaker(service_name, exclude=exclude)


def call_with_circuit_breaker(
    service_name: str,
    func: Callable[..., Any],
    *args: Any,
    exclude: Iterable[type[BaseException]] = (),
    **kwargs: Any,
) -> Any:
    return circuit_breaker_manager.call(
        service_name, func, *args, exclude=exclude, **kwargs
    )


def circuit_protected(
    service_name: str, *, exclude: Iterable[type[BaseException]] = ()
):
    """Decorator wrapping an external API call with a named circuit breaker."""

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            return call_with_circuit_breaker(
                service_name, func, *args, exclude=exclude, **kwargs
            )

        return wrapper

    return decorator


def raise_for_transient_status(response: Any, service_name: str) -> Any:
    """
    Raise ``TransientExternalServiceError`` on HTTP 5xx responses so the circuit
    breaker records them, while leaving 2xx/3xx/4xx responses to normal handling.
    """
    status_code = getattr(response, "status_code", None)
    if status_code is not None and int(status_code) >= 500:
        raise TransientExternalServiceError(
            service_name=service_name,
            status_code=int(status_code),
            detail=f"{service_name} returned HTTP {status_code}",
        )
    return response


@contextmanager
def circuit_breaker_context(service_name: str):
    """Context manager checking OPEN state before entry and recording success/failure."""
    breaker = get_circuit_breaker(service_name)
    state = _normalize_pybreaker_state(breaker.current_state)
    if state == STATE_OPEN:
        _record_prometheus_short_circuit(service_name)
        raise ServiceTemporarilyUnavailableError(service_name)
    try:
        yield breaker
    except ServiceTemporarilyUnavailableError:
        raise
    except Exception:
        _record_prometheus_failure(service_name)
        raise


class CircuitBreaker:
    """
    Legacy cache-backed Circuit Breaker preserved for backward compatibility.
    """

    def __init__(
        self, service_name: str, failure_threshold: int = 5, recovery_timeout: int = 30
    ):
        self.service_name = service_name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.state_key = f"cb:{service_name}:state"
        self.failures_key = f"cb:{service_name}:failures"
        self.opened_at_key = f"cb:{service_name}:opened_at"

    def get_state(self) -> str:
        state = cache.get(self.state_key, "closed")
        if state == "open":
            opened_at = cache.get(self.opened_at_key)
            if opened_at and (time.time() - opened_at > self.recovery_timeout):
                self.set_state("half_open")
                return "half_open"
        return state

    def set_state(self, state: str):
        cache.set(self.state_key, state, timeout=None)
        if state == "open":
            cache.set(
                self.opened_at_key, time.time(), timeout=self.recovery_timeout * 2
            )
        elif state == "closed":
            cache.delete(self.opened_at_key)
            cache.delete(self.failures_key)

    def record_success(self):
        state = cache.get(self.state_key, "closed")
        if state == "half_open":
            logger.info(
                f"Circuit breaker for service '{self.service_name}' closed after successful trial."
            )
            self.set_state("closed")
        else:
            cache.delete(self.failures_key)

    def record_failure(self):
        try:
            failures = cache.get(self.failures_key, 0)
        except Exception as e:
            logger.warning("Caught exception: %s", e)
            failures = 0
        failures += 1
        cache.set(self.failures_key, failures, timeout=self.recovery_timeout * 2)

        state = self.get_state()
        if state == "half_open" or failures >= self.failure_threshold:
            logger.warning(
                f"Circuit breaker for service '{self.service_name}' opened (failures: {failures})."
            )
            self.set_state("open")

    def __enter__(self):
        state = self.get_state()
        if state == "open":
            raise CircuitOpenError(
                f"Circuit for service '{self.service_name}' is currently open."
            )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            if not issubclass(exc_type, CircuitOpenError):
                self.record_failure()
        else:
            self.record_success()
        return False
