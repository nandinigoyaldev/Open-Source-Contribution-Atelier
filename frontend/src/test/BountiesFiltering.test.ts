import { describe, it, expect } from "vitest";
import { filterBounties } from "../lib/bountyFilters";
import { Bounty } from "../lib/api";

describe("Bounties Filtering Logic", () => {
  const bounties: Bounty[] = [
    { id: 1, title: "A", status: "Open", description: "", xp_reward: 10, created_at: "", claimed_by: null, difficulty: "Beginner" },
    { id: 2, title: "B", status: "Claimed", description: "", xp_reward: 20, created_at: "", claimed_by: null, difficulty: "Intermediate" },
    { id: 3, title: "C", status: "Completed", description: "", xp_reward: 30, created_at: "", claimed_by: null, difficulty: "Advanced" },
    { id: 4, title: "D", status: "Open", description: "", xp_reward: 10, created_at: "", claimed_by: null, difficulty: undefined },
  ];

  it("should return all bounties when filters are 'all'", () => {
    const result = filterBounties(bounties, "all", "all");
    expect(result.length).toBe(4);
  });

  it("should filter by status", () => {
    const result = filterBounties(bounties, "open", "all");
    expect(result.length).toBe(2);
    expect(result[0].id).toBe(1);
    expect(result[1].id).toBe(4);
  });

  it("should filter by difficulty", () => {
    const result = filterBounties(bounties, "all", "intermediate");
    expect(result.length).toBe(1);
    expect(result[0].id).toBe(2);
  });

  it("should filter by both status and difficulty", () => {
    const result = filterBounties(bounties, "completed", "advanced");
    expect(result.length).toBe(1);
    expect(result[0].id).toBe(3);
  });

  it("should handle undefined difficulty gracefully", () => {
    const result = filterBounties(bounties, "open", "expert");
    expect(result.length).toBe(0);
  });
});
