export type TriageShortcutAction =
  | "label"
  | "severity"
  | "skip"
  | "open-issue"
  | "help"
  | "close-help";

export interface TriageShortcutDef {
  key: string;
  action: TriageShortcutAction;
  description: string;
}

export const TRIAGE_SHORTCUTS: TriageShortcutDef[] = [
  { key: "l", action: "label", description: "Toggle primary label on issue" },
  { key: "s", action: "severity", description: "Cycle issue severity" },
  { key: "n", action: "skip", description: "Skip to next issue" },
  { key: "o", action: "open-issue", description: "Focus / open issue details" },
  { key: "?", action: "help", description: "Toggle keyboard shortcuts help" },
  { key: "Escape", action: "close-help", description: "Close help overlay" },
];

export function isEditableTarget(target: EventTarget | null): boolean {
  if (!target || typeof target !== "object") return false;
  const el = target as { tagName?: string; isContentEditable?: boolean };
  const tag = el.tagName?.toUpperCase();
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
    return true;
  }
  return Boolean(el.isContentEditable);
}

export function resolveTriageShortcut(
  event: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "target">,
): TriageShortcutAction | null {
  if (event.ctrlKey || event.metaKey || event.altKey) {
    return null;
  }
  if (isEditableTarget(event.target)) {
    return null;
  }

  const key = event.key === "Escape" ? "Escape" : event.key.toLowerCase();
  const match = TRIAGE_SHORTCUTS.find((s) => s.key === key);
  return match ? match.action : null;
}
