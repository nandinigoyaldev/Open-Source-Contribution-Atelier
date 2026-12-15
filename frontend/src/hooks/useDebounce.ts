import { useCallback, useEffect, useRef } from "react";

export interface UseDebounceOptions {
  /** Invoke on the leading edge of the wait window. Default: false. */
  leading?: boolean;
  /** Invoke on the trailing edge with the latest arguments. Default: true. */
  trailing?: boolean;
}

export interface DebouncedFunction<Args extends unknown[]> {
  (...args: Args): void;
  /** Drop any pending trailing invocation. */
  cancel: () => void;
}

/**
 * Debounce a callback: rapid successive calls collapse into one invocation
 * after `delayMs` of quiet (trailing), optionally firing immediately on the
 * first call of a burst (leading). Pending calls are cancelled on unmount
 * so no callback fires after the component is gone.
 */
export function useDebounce<Args extends unknown[]>(
  callback: (...args: Args) => void,
  delayMs: number,
  options: UseDebounceOptions = {},
): DebouncedFunction<Args> {
  const { leading = false, trailing = true } = options;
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

  const debounced = useCallback(
    (...args: Args) => {
      const coolingDown = timerRef.current !== null;

      if (leading && !coolingDown) {
        callbackRef.current(...args);
        pendingArgsRef.current = null;
      } else if (trailing) {
        pendingArgsRef.current = args;
      }

      if (timerRef.current !== null) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => {
        timerRef.current = null;
        if (trailing && pendingArgsRef.current !== null) {
          const pending = pendingArgsRef.current;
          pendingArgsRef.current = null;
          callbackRef.current(...pending);
        }
      }, delayMs);
    },
    [delayMs, leading, trailing],
  );

  return Object.assign(debounced, { cancel });
}

export default useDebounce;
