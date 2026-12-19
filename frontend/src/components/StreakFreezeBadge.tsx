import React from "react";

export interface StreakFreezeBadgeProps {
  remainingFreezes: number;
  consumedToday?: boolean;
  freezesBefore?: number;
}

export const StreakFreezeBadge: React.FC<StreakFreezeBadgeProps> = ({
  remainingFreezes,
  consumedToday = false,
  freezesBefore,
}) => {
  return (
    <div
      className="inline-flex items-center gap-2 rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-xs font-medium text-sky-800 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-200"
      data-testid="streak-freeze-badge"
    >
      <span aria-hidden="true">*</span>
      <span>
        {remainingFreezes} freeze{remainingFreezes === 1 ? "" : "s"} left
      </span>
      {consumedToday && typeof freezesBefore === "number" && (
        <span className="text-sky-600 dark:text-sky-300" data-testid="freeze-consumed-note">
          (was {freezesBefore}, 1 used)
        </span>
      )}
    </div>
  );
};
