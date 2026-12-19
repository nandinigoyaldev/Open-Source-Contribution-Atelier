import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useThrottle } from "./useThrottle";

describe("useThrottle", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("invokes on the leading edge and collapses in-window calls into one trailing call", () => {
    const callback = vi.fn();
    const { result } = renderHook(() => useThrottle(callback, 300));

    act(() => {
      result.current("a");
      result.current("ab");
      result.current("abc");
    });
    expect(callback).toHaveBeenCalledTimes(1);
    expect(callback).toHaveBeenCalledWith("a");

    act(() => {
      vi.advanceTimersByTime(300);
    });
    expect(callback).toHaveBeenCalledTimes(2);
    expect(callback).toHaveBeenLastCalledWith("abc");
  });

  it("allows at most one call per window under rapid successive calls", () => {
    const callback = vi.fn();
    const { result } = renderHook(() => useThrottle(callback, 100));

    for (let i = 0; i < 10; i += 1) {
      act(() => result.current(i));
      act(() => {
        vi.advanceTimersByTime(50);
      });
    }
    // Leading call at t=0, then one trailing call per 100ms window.
    expect(callback.mock.calls.map(([arg]) => arg)).toEqual([
      0, 1, 3, 5, 7, 9,
    ]);
  });

  it("supports trailing-only mode", () => {
    const callback = vi.fn();
    const { result } = renderHook(() =>
      useThrottle(callback, 300, { leading: false, trailing: true }),
    );

    act(() => {
      result.current("a");
      result.current("ab");
    });
    expect(callback).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(300);
    });
    expect(callback).toHaveBeenCalledTimes(1);
    expect(callback).toHaveBeenCalledWith("ab");
  });

  it("supports leading-only mode with no trailing call", () => {
    const callback = vi.fn();
    const { result } = renderHook(() =>
      useThrottle(callback, 300, { leading: true, trailing: false }),
    );

    act(() => {
      result.current("a");
      result.current("ab");
    });
    expect(callback).toHaveBeenCalledTimes(1);

    act(() => {
      vi.advanceTimersByTime(300);
    });
    expect(callback).toHaveBeenCalledTimes(1);

    act(() => result.current("abc"));
    expect(callback).toHaveBeenCalledTimes(2);
    expect(callback).toHaveBeenLastCalledWith("abc");
  });

  it("cancel drops the pending trailing call and resets the window", () => {
    const callback = vi.fn();
    const { result } = renderHook(() => useThrottle(callback, 300));

    act(() => {
      result.current("a");
      result.current("ab");
    });
    act(() => result.current.cancel());
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(callback).toHaveBeenCalledTimes(1);

    act(() => result.current("abc"));
    expect(callback).toHaveBeenCalledTimes(2);
    expect(callback).toHaveBeenLastCalledWith("abc");
  });

  it("unmount cleanup prevents late callbacks", () => {
    const callback = vi.fn();
    const { result, unmount } = renderHook(() => useThrottle(callback, 300));

    act(() => {
      result.current("a");
      result.current("ab");
    });
    expect(callback).toHaveBeenCalledTimes(1);

    unmount();
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(callback).toHaveBeenCalledTimes(1);
  });
});
