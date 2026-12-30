export interface RoundResult {
  levelId: number;
  title: string;
  elapsedSeconds: number;
  correct: boolean;
  expectedAction: string;
  chosenAction: string;
  missedFinding: string | null;
}

// Score formula: 100 base points for a correct review + up to 50 speed bonus
// (50 - elapsedSeconds, floored at 0) when answered within 50s; 0 points if incorrect.
export function calculateRoundScore(
  correct: boolean,
  elapsedSeconds: number,
): number {
  if (!correct) return 0;
  const speedBonus = Math.max(0, 50 - Math.max(0, Math.floor(elapsedSeconds)));
  return 100 + speedBonus;
}

export function calculateTotalScore(results: RoundResult[]): number {
  return results.reduce(
    (sum, r) => sum + calculateRoundScore(r.correct, r.elapsedSeconds),
    0,
  );
}
