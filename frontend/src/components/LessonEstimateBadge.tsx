import { useMemo } from "react";
import { Clock } from "lucide-react";
import {
  calculateLessonDifficulty,
  estimateLessonTime,
  formatLessonEstimate,
  type DifficultyLevel,
} from "../lib/readingTime";

export interface LessonEstimateBadgeProps {
  /** Lesson markdown. The difficulty meter is worked out from it. */
  markdown?: string;
  /** Word count, when the caller already has it. Otherwise the markdown is counted. */
  wordCount?: number;
  /** Number of coding challenges in the lesson. Each adds five minutes. */
  challengeCount?: number;
  /** Completion time set by the author. Shown instead of the calculated time. */
  authorMinutes?: number;
  className?: string;
}

const LEVELS: DifficultyLevel[] = ["beginner", "intermediate", "advanced"];

const LEVEL_LABELS: Record<DifficultyLevel, string> = {
  beginner: "Beginner",
  intermediate: "Intermediate",
  advanced: "Advanced",
};

const PILL_CLASS =
  "inline-flex items-center gap-1.5 text-[10px] font-mono font-black bg-surface-low text-text px-3 py-1 rounded-full border-2 border-black shadow-card-sm uppercase dark:bg-[#1f1c18] dark:border-[#2e2924] dark:text-[#f0ebe2]";

/**
 * Shows how long a lesson takes and how demanding its content is.
 * Both values are calculated from the lesson text, so they follow content edits.
 */
export function LessonEstimateBadge({
  markdown = "",
  wordCount,
  challengeCount = 0,
  authorMinutes,
  className = "",
}: LessonEstimateBadgeProps) {
  const estimate = useMemo(
    () => estimateLessonTime({ markdown, wordCount, challengeCount }),
    [markdown, wordCount, challengeCount],
  );
  const difficulty = useMemo(
    () => calculateLessonDifficulty(markdown),
    [markdown],
  );

  const timeLabel =
    authorMinutes === undefined
      ? formatLessonEstimate(estimate)
      : `${authorMinutes} min to complete`;
  const levelIndex = difficulty ? LEVELS.indexOf(difficulty.level) : -1;

  return (
    <span
      data-testid="lesson-estimate-badge"
      className={`inline-flex flex-wrap items-center gap-2 ${className}`.trim()}
    >
      <span className={PILL_CLASS} data-testid="lesson-estimate-time">
        <Clock size={12} strokeWidth={3} aria-hidden="true" />
        <span>{timeLabel}</span>
      </span>
      {difficulty && (
        <span
          className={PILL_CLASS}
          data-testid="lesson-estimate-difficulty"
          title="Worked out from the lesson text: readability and amount of code"
        >
          <span
            role="meter"
            aria-label="Content difficulty"
            aria-valuemin={1}
            aria-valuemax={LEVELS.length}
            aria-valuenow={levelIndex + 1}
            aria-valuetext={LEVEL_LABELS[difficulty.level]}
            className="inline-flex items-end gap-0.5"
          >
            {LEVELS.map((level, index) => (
              <span
                key={level}
                data-filled={index <= levelIndex ? "true" : "false"}
                className={`inline-block w-1 rounded-sm border border-black dark:border-[#f0ebe2] ${
                  index <= levelIndex ? "bg-accent" : "bg-transparent"
                }`}
                style={{ height: `${6 + index * 3}px` }}
              />
            ))}
          </span>
          <span>Content: {LEVEL_LABELS[difficulty.level]}</span>
        </span>
      )}
    </span>
  );
}

export default LessonEstimateBadge;
