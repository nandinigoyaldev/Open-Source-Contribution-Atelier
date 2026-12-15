export interface FuzzyMatch {
  indices: number[];
  score: number;
  prefix: boolean;
}

// Indices refer to the original text, so they can be rendered without HTML injection.
export function fuzzyMatch(text: string, query: string): FuzzyMatch | null {
  const lower = text.toLowerCase();
  const normalizedQuery = query.toLowerCase().trim();
  const characters = normalizedQuery.replace(/\s+/g, "");
  if (!characters) return { indices: [], score: 0, prefix: false };

  // Keep the best path ending at each position. Ties retain the earlier path.
  let previous: (FuzzyMatch | null)[] = [];
  for (let q = 0; q < characters.length; q++) {
    const current: (FuzzyMatch | null)[] = Array(text.length).fill(null);
    let bestPrior: FuzzyMatch | null = null;
    let bestPriorIndex = -1;
    for (let i = 0; i < lower.length; i++) {
      const prior = previous[i - 1];
      if (
        prior &&
        (!bestPrior || prior.score + i - 1 > bestPrior.score + bestPriorIndex)
      ) {
        bestPrior = prior;
        bestPriorIndex = i - 1;
      }
      if (lower[i] !== characters[q]) continue;
      const boundary = i === 0 || /[^\p{L}\p{N}]/u.test(text[i - 1]);
      const bonus = 10 + (boundary ? 8 : 0);
      if (q === 0) {
        current[i] = { indices: [i], score: bonus - i, prefix: false };
      } else if (bestPrior) {
        let selected = bestPrior;
        let score = bestPrior.score + bonus - (i - bestPriorIndex - 1);
        const adjacent = previous[i - 1];
        if (adjacent && adjacent.score + bonus + 12 > score) {
          selected = adjacent;
          score = adjacent.score + bonus + 12;
        }
        current[i] = {
          indices: [...selected.indices, i],
          score,
          prefix: false,
        };
      }
    }
    previous = current;
  }
  const best = previous.reduce<FuzzyMatch | null>(
    (result, candidate) =>
      candidate && (!result || candidate.score > result.score)
        ? candidate
        : result,
    null,
  );
  if (!best) return null;
  // A literal prefix must always outrank non-prefix subsequences.
  if (lower.startsWith(normalizedQuery)) {
    return {
      indices: Array.from(normalizedQuery, (_, i) => i).filter(
        (i) => !/\s/.test(normalizedQuery[i]),
      ),
      score: best.score,
      prefix: true,
    };
  }
  return best;
}
