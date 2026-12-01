import { AlertTriangle } from "lucide-react";

export function QuoteHint({ show }: { show: boolean }) {
  if (!show) return null;
  return (
    <p className="text-[10px] font-semibold text-amber-600 dark:text-amber-400 flex items-start gap-1 mt-1">
      <AlertTriangle className="w-3 h-3 mt-0.5 shrink-0" />
      <span>
        Contains a quote character. In your <code>.env</code> wrap the whole
        value in single quotes, e.g. <code>KEY='your value'</code>, so bash /
        Docker don&apos;t misread it.
      </span>
    </p>
  );
}
