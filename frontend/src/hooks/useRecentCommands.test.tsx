
import { renderHook, act } from "@testing-library/react";
import { describe, it, expect, beforeEach, vi } from "vitest";
import { useRecentCommands } from "./useRecentCommands";

describe("useRecentCommands", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("starts with an empty list", () => {
    const { result } = renderHook(() => useRecentCommands());

    expect(result.current.recentCommands).toEqual([]);
  });

  it("adds a command and stores it in localStorage", () => {
    const { result } = renderHook(() => useRecentCommands());

    act(() => {
      result.current.addRecentCommand({
        id: "home",
        title: "Home",
        type: "navigation",
        to: "/",
      });
    });

    expect(result.current.recentCommands).toHaveLength(1);
    expect(localStorage.getItem("ca_recent_commands")).not.toBeNull();
  });

  it("removes duplicates and keeps the latest command first", () => {
    const { result } = renderHook(() => useRecentCommands());

    act(() => {
      result.current.addRecentCommand({
        id: "home",
        title: "Home",
        type: "navigation",
      });
      result.current.addRecentCommand({
        id: "search",
        title: "Search",
        type: "action",
      });
      result.current.addRecentCommand({
        id: "home",
        title: "Home",
        type: "navigation",
      });
    });

    expect(result.current.recentCommands.map((command) => command.id)).toEqual([
      "home",
      "search",
    ]);
  });

  it("keeps only the five most recent commands", () => {
    const { result } = renderHook(() => useRecentCommands());

    act(() => {
      for (let i = 1; i <= 6; i++) {
        result.current.addRecentCommand({
          id: `command-${i}`,
          title: `Command ${i}`,
          type: "action",
        });
      }
    });

    expect(result.current.recentCommands).toHaveLength(5);
    expect(result.current.recentCommands[0].id).toBe("command-6");
  });

  it("clears recent commands", () => {
    const { result } = renderHook(() => useRecentCommands());

    act(() => {
      result.current.addRecentCommand({
        id: "home",
        title: "Home",
        type: "navigation",
      });
      result.current.clearRecentCommands();
    });

    expect(result.current.recentCommands).toEqual([]);
    expect(localStorage.getItem("ca_recent_commands")).toBeNull();
  });
});
