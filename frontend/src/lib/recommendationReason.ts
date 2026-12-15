import enTranslations from "../i18n/locales/en.json";

/**
 * Map a recommendation's backend `reason` text to a known signal, so the
 * card can show a short human explanation from translation files instead
 * of hardcoded English. Unknown or empty reasons fall back to a neutral
 * message.
 */
export type RecommendationSignal =
  | "weak-quiz-topic"
  | "weak-coding-topic"
  | "ready-for-challenge"
  | "keep-streak"
  | "ready-to-contribute"
  | "unknown";

const SIGNAL_PATTERNS: Array<[RegExp, RecommendationSignal]> = [
  [/struggled with this quiz/i, "weak-quiz-topic"],
  [/trouble with a recent coding exercise/i, "weak-coding-topic"],
  [/doing great.*challenge/i, "ready-for-challenge"],
  [/keep your streak alive/i, "keep-streak"],
  [/ready to contribute/i, "ready-to-contribute"],
];

export function getRecommendationSignal(
  reason: string | null | undefined,
): RecommendationSignal {
  if (!reason || !reason.trim()) return "unknown";
  for (const [pattern, signal] of SIGNAL_PATTERNS) {
    if (pattern.test(reason)) return signal;
  }
  return "unknown";
}

/** Translation key for the one-line explanation shown on the card. */
export function getRecommendationReasonKey(
  reason: string | null | undefined,
): string {
  return `recommendation.reason.${getRecommendationSignal(reason)}`;
}


const EN_COPY = enTranslations as Record<string, string>;

/**
 * English copy from the translation file, used when the i18n provider has
 * not loaded a translation for the key yet.
 */
export function getRecommendationReasonFallback(
  reason: string | null | undefined,
): string {
  return (
    EN_COPY[getRecommendationReasonKey(reason)] ??
    EN_COPY["recommendation.reason.unknown"]
  );
}
