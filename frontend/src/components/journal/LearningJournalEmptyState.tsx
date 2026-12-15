import React from "react";
import { NotebookPen, PenLine, Sparkles } from "lucide-react";

interface LearningJournalEmptyStateProps {
  /** Called when the learner chooses to write their first entry. */
  onWriteFirstEntry?: () => void;
}

/**
 * Empty state for the Learning Journal when the learner has no entries
 * yet: a friendly illustration, a short prompt explaining why journaling
 * helps, and a clear first action.
 */
export function LearningJournalEmptyState({
  onWriteFirstEntry,
}: LearningJournalEmptyStateProps) {
  return (
    <section
      aria-label="No journal entries yet"
      className="flex flex-col items-center gap-4 rounded-2xl border-4 border-dashed border-black bg-white px-6 py-12 text-center dark:border-[#2e2924] dark:bg-[#151411]"
    >
      <div
        aria-hidden="true"
        data-testid="journal-empty-illustration"
        className="relative flex h-28 w-28 items-center justify-center rounded-full bg-amber-100 dark:bg-amber-900/30"
      >
        <NotebookPen className="h-14 w-14 text-amber-700 dark:text-amber-300" />
        <Sparkles className="absolute right-3 top-3 h-6 w-6 text-amber-500 dark:text-amber-300" />
        <PenLine className="absolute bottom-3 left-3 h-6 w-6 text-amber-600 dark:text-amber-400" />
      </div>

      <h2 className="text-xl font-black dark:text-[#f0ebe2]">
        Your learning journal is empty
      </h2>
      <p className="max-w-md text-sm font-bold text-muted dark:text-[#c4bbae]">
        Writing down what you learned each day helps it stick. Start with one
        small entry — what did you learn today, and what will you try
        tomorrow?
      </p>

      <button
        type="button"
        onClick={onWriteFirstEntry}
        className="inline-flex items-center gap-2 rounded-xl border-2 border-black bg-primary px-4 py-2 text-sm font-black shadow-card-sm transition hover:-translate-y-0.5 dark:border-[#2e2924]"
      >
        <PenLine aria-hidden="true" className="h-4 w-4" />
        Write your first entry
      </button>
    </section>
  );
}

export default LearningJournalEmptyState;
