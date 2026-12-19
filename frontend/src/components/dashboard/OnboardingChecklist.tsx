import React from "react";

export interface OnboardingStep {
  id: string;
  label?: string;
  completed: boolean;
  completed_at: string | null;
}

export interface OnboardingChecklistData {
  steps: OnboardingStep[];
  completed_count: number;
  total_count: number;
  all_completed: boolean;
  dismissed: boolean;
  visible: boolean;
}

export interface OnboardingChecklistProps {
  data: OnboardingChecklistData;
  onCompleteStep?: (stepId: string) => void;
  onDismiss?: () => void;
}

export const OnboardingChecklist: React.FC<OnboardingChecklistProps> = ({
  data,
  onCompleteStep,
  onDismiss,
}) => {
  if (!data.visible || data.all_completed || data.dismissed) {
    return null;
  }

  return (
    <section
      className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-700 dark:bg-slate-900"
      data-testid="onboarding-checklist"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Getting Started ({data.completed_count}/{data.total_count})
          </h2>
        </div>
        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            className="text-xs font-medium text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-100"
            data-testid="onboarding-dismiss-btn"
          >
            Dismiss
          </button>
        )}
      </div>
      <ul className="space-y-2">
        {data.steps.map((step) => (
          <li key={step.id} className="flex items-center justify-between text-xs">
            <label className="flex items-center gap-2 text-slate-700 dark:text-slate-200">
              <input
                type="checkbox"
                checked={step.completed}
                onChange={() => !step.completed && onCompleteStep?.(step.id)}
              />
              <span className={step.completed ? "line-through opacity-70" : ""}>
                {step.label || step.id}
              </span>
            </label>
            {step.completed_at && (
              <span className="text-[11px] text-slate-400">{step.completed_at}</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
};
