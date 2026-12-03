import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useReducedMotionPreference } from "./useReducedMotionPreference";

afterEach(() => vi.unstubAllGlobals());

describe("useReducedMotionPreference", () => {
  it("tracks preference changes and unsubscribes", () => {
    let matches = false;
    const listeners = new Set<() => void>();
    const media = {
      get matches() {
        return matches;
      },
      addEventListener: (_: string, listener: () => void) =>
        listeners.add(listener),
      removeEventListener: (_: string, listener: () => void) =>
        listeners.delete(listener),
    };
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => media),
    );
    const { result, unmount } = renderHook(() => useReducedMotionPreference());
    expect(result.current).toBe(false);
    act(() => {
      matches = true;
      listeners.forEach((listener) => listener());
    });
    expect(result.current).toBe(true);
    act(() => {
      matches = false;
      listeners.forEach((listener) => listener());
    });
    expect(result.current).toBe(false);
    unmount();
    expect(listeners.size).toBe(0);
  });

  it("falls back when matchMedia is unavailable", () => {
    vi.stubGlobal("matchMedia", undefined);
    expect(renderHook(() => useReducedMotionPreference()).result.current).toBe(
      false,
    );
  });
});
