import { describe, expect, it, beforeEach } from "vitest";
import {
  A11Y_STORAGE_KEY,
  DEFAULT_A11Y_PREFERENCES,
  applyA11yPreferencesToDocument,
  readLocalA11yPreferences,
  resolveA11yConflict,
  writeLocalA11yPreferences,
  type A11yPreferences,
} from "../../lib/a11yPreferences";

describe("a11yPreferences", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.classList.remove("reduced-motion", "larger-text", "high-contrast");
  });

  it("returns defaults when neither local nor remote preferences exist", () => {
    const result = resolveA11yConflict(null, null);
    expect(result.resolved).toEqual(DEFAULT_A11Y_PREFERENCES);
    expect(result.shouldSyncRemote).toBe(false);
  });

  it("uses local cache when offline or remote is missing and marks for sync", () => {
    const local: A11yPreferences = {
      reducedMotion: true,
      largerText: true,
      highContrast: false,
      updatedAt: "2026-12-19T10:00:00.000Z",
    };
    writeLocalA11yPreferences(local);
    expect(localStorage.getItem(A11Y_STORAGE_KEY)).toBeTruthy();
    const result = resolveA11yConflict(readLocalA11yPreferences(), null);
    expect(result.resolved).toEqual(local);
    expect(result.shouldSyncRemote).toBe(true);
  });

  it("prefers newer remote profile preferences over stale local cache", () => {
    const local: A11yPreferences = {
      reducedMotion: true,
      largerText: false,
      highContrast: false,
      updatedAt: "2026-12-18T10:00:00.000Z",
    };
    const remote: A11yPreferences = {
      reducedMotion: false,
      largerText: true,
      highContrast: true,
      updatedAt: "2026-12-19T12:00:00.000Z",
    };
    const result = resolveA11yConflict(local, remote);
    expect(result.resolved).toEqual(remote);
    expect(result.shouldSyncRemote).toBe(false);
  });

  it("applies accessibility classes to documentElement", () => {
    applyA11yPreferencesToDocument({
      reducedMotion: true,
      largerText: true,
      highContrast: true,
      updatedAt: "2026-12-19T12:00:00.000Z",
    });
    expect(document.documentElement.classList.contains("reduced-motion")).toBe(true);
    expect(document.documentElement.classList.contains("larger-text")).toBe(true);
    expect(document.documentElement.classList.contains("high-contrast")).toBe(true);
  });
});
