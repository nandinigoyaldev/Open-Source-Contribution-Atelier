import { describe, expect, it } from "vitest";
import {
  convertAvailabilitySlot,
  formatSlotInTimeZone,
  getViewerTimeZone,
} from "../lib/mentorshipTimezone";

describe("mentorshipTimezone", () => {
  it("falls back to browser timezone when profile timezone is missing", () => {
    const resolved = getViewerTimeZone(null);
    expect(typeof resolved).toBe("string");
    expect(resolved.length).toBeGreaterThan(0);
    expect(getViewerTimeZone("  ")).toBe(resolved);
    expect(getViewerTimeZone("Asia/Tokyo")).toBe("Asia/Tokyo");
  });

  it("displays distinct zone names across US DST spring-forward boundary", () => {
    // 2026-03-08: US DST springs forward at 02:00 EST -> 03:00 EDT (07:00 UTC)
    const beforeDst = formatSlotInTimeZone("2026-03-08T06:00:00Z", "America/New_York");
    const afterDst = formatSlotInTimeZone("2026-03-08T08:00:00Z", "America/New_York");

    expect(beforeDst.zoneName).toBe("EST");
    expect(afterDst.zoneName).toBe("EDT");
  });

  it("converts a slot into both mentor-local and viewer-local times", () => {
    const converted = convertAvailabilitySlot(
      "2026-07-15T14:00:00Z",
      "America/New_York",
      "Europe/London",
    );

    expect(converted.mentor.zoneName).toBe("EDT");
    expect(converted.viewer.zoneName).toBe("BST");
    expect(converted.mentor.formatted).not.toBe(converted.viewer.formatted);
  });
});
