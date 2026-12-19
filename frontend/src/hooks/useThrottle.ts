import { useCallback, useEffect, useRef } from "react";

export interface UseThrottleOptions {
  /** Invoke on the leading edge of the window. Default: true. */
  leading?: boolean;
  /** Invoke once more on the trailing edge with the latest arguments. Default: true. */
  trailing?: boolean;
}

export interface ThrottledFunction<Args extends unknown[]> {
  (...args: Args): void;
  /** Drop any pending trailing invocation and reset the window. */
  cancel: () => void;
}

/**
 * Throttle a callback to at most one invocation per `intervalMs` window.
 * Calls inside a window collapse into a single trailing invocation with
 * the latest arguments. Pending calls are cancelled on unmount so no
 * callback fires after the component is gone.
 */
export function useThrottle<Args extends unknown[]>(
  callback: (...args: Args) => void,
  intervalMs: number,
  options: UseThrottleOptions = {},
): ThrottledFunction<Args> {
  const { leading = true, trailing = true } = options;
  const callbackRef = useRef(callback);
  callbackRef.current = callback;
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingArgsRef = useRef<Args | null>(null);

  const cancel = useCallback(() => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    pendingArgsRef.current = null;
  }, []);

  useEffect(() => cancel, [cancel]);

  const startWindow = useCallback(() => {
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      if (trailing && pendingArgsRef.current !== null) {
        const pending = pendingArgsRef.current;
        pendingArgsRef.current = null;
        callbackRef.current(...pending);
        // The trailing call opens a fresh window.
        startWindow();
      }
    }, intervalMs);
  }, [intervalMs, trailing]);

  const throttled = useCallback(
    (...args: Args) => {
      if (timerRef.current === null) {
        if (leading) {
          callbackRef.current(...args);
        } else if (trailing) {
          pendingArgsRef.current = args;
        }
        startWindow();
      } else if (trailing) {
        pendingArgsRef.current = args;
      }
    },
    [leading, trailing, startWindow],
  );

  return Object.assign(throttled, { cancel });
}

export default useThrottle;
