import { Bounty } from "./api";

export function filterBounties(
  bounties: Bounty[],
  statusFilter: string,
  difficultyFilter: string
): Bounty[] {
  return bounties.filter((b) => {
    const matchStatus =
      statusFilter === "all" || b.status.toLowerCase() === statusFilter.toLowerCase();
    const matchDifficulty =
      difficultyFilter === "all" ||
      (b.difficulty && b.difficulty.toLowerCase() === difficultyFilter.toLowerCase());
    return matchStatus && matchDifficulty;
  });
}
