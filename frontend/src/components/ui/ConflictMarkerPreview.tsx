import React, { useMemo } from "react";

export type ConflictLineKind =
  | "normal"
  | "current-marker"
  | "current"
  | "separator"
  | "incoming"
  | "incoming-marker";

export interface ConflictLine {
  text: string;
  kind: ConflictLineKind;
  /** Branch label carried by a marker line, e.g. `HEAD` or `feature/login`. */
  label?: string;
}

const CURRENT_MARKER = "<".repeat(7);
const SEPARATOR = "=".repeat(7);
const INCOMING_MARKER = ">".repeat(7);

/**
 * Classify every line of a conflicted file so the preview can colour the
 * markers, their branch labels and the two conflicting sides distinctly.
 * Nested conflicts (a marker inside an open conflict) keep their own
 * marker styling, and an unterminated conflict simply stays highlighted
 * to the end of the file instead of dropping lines.
 */
export function classifyConflictLines(content: string): ConflictLine[] {
  const lines = content.split("\n");
  const result: ConflictLine[] = [];
  let stage: "normal" | "current" | "incoming" = "normal";
  let depth = 0;

  for (const line of lines) {
    if (line.startsWith(CURRENT_MARKER)) {
      depth += 1;
      stage = "current";
      result.push({
        text: line,
        kind: "current-marker",
        label: line.slice(CURRENT_MARKER.length).trim() || undefined,
      });
      continue;
    }
    if (line.startsWith(SEPARATOR) && stage === "current") {
      stage = "incoming";
      result.push({ text: line, kind: "separator" });
      continue;
    }
    if (line.startsWith(INCOMING_MARKER) && depth > 0) {
      depth -= 1;
      if (depth === 0) stage = "normal";
      result.push({
        text: line,
        kind: "incoming-marker",
        label: line.slice(INCOMING_MARKER.length).trim() || undefined,
      });
      continue;
    }
    result.push({ text: line, kind: stage });
  }

  return result;
}

const LINE_STYLES: Record<ConflictLineKind, string> = {
  normal: "text-slate-800 dark:text-slate-200",
  "current-marker":
    "bg-blue-600 font-bold text-white dark:bg-blue-500 dark:text-white",
  current: "bg-blue-100 text-blue-950 dark:bg-blue-900/40 dark:text-blue-100",
  separator:
    "bg-amber-400 font-bold text-amber-950 dark:bg-amber-500 dark:text-amber-950",
  incoming:
    "bg-green-100 text-green-950 dark:bg-green-900/40 dark:text-green-100",
  "incoming-marker":
    "bg-green-700 font-bold text-white dark:bg-green-600 dark:text-white",
};

interface ConflictMarkerPreviewProps {
  /** Raw conflicted file content; highlighting re-renders as it changes. */
  content: string;
}

export function ConflictMarkerPreview({ content }: ConflictMarkerPreviewProps) {
  const lines = useMemo(() => classifyConflictLines(content), [content]);

  return (
    <pre
      aria-label="Conflict marker preview"
      className="overflow-x-auto rounded-xl border-2 border-black bg-white font-mono text-xs leading-5 dark:border-[#2e2924] dark:bg-[#151411]"
    >
      {lines.map((line, index) => {
        const marker =
          line.kind === "current-marker"
            ? CURRENT_MARKER
            : line.kind === "incoming-marker"
              ? INCOMING_MARKER
              : null;
        return (
          <div
            key={index}
            data-kind={line.kind}
            className={`whitespace-pre px-3 ${LINE_STYLES[line.kind]}`}
          >
            {marker && line.label ? (
              <>
                <span>{marker} </span>
                <span data-testid="conflict-branch-label" className="underline">
                  {line.label}
                </span>
              </>
            ) : (
              line.text || " "
            )}
          </div>
        );
      })}
    </pre>
  );
}

export default ConflictMarkerPreview;
