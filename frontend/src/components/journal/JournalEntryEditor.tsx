import { useEffect, useId, useRef, useState } from "react";
import {
  JOURNAL_TEXT_FIELDS,
  JournalConflictError,
  draftFromEntry,
  getJournalEntry,
  saveJournalEntry,
  type JournalEntry,
  type JournalEntryDraft,
  type JournalTextField,
} from "../../lib/journalApi";

const FIELD_LABELS: Record<JournalTextField, string> = {
  title: "Title",
  what_i_learned: "What I learned",
  challenges_faced: "Challenges faced",
  key_takeaways: "Key takeaways",
  tomorrow_goals: "Goals for tomorrow",
};

type Status = "loading" | "ready" | "saving" | "saved" | "error";

interface JournalEntryEditorProps {
  entryId: number;
}

/**
 * Edits one journal entry with optimistic concurrency (issue #3734).
 *
 * Every save carries the version the editor last read. When another tab or
 * device saved in between, the server answers 409 with its entry and the editor
 * asks: reload their version (dropping these edits) or keep mine (save again on
 * top of their version).
 */
export function JournalEntryEditor({ entryId }: JournalEntryEditorProps) {
  const [entry, setEntry] = useState<JournalEntry | null>(null);
  const [draft, setDraft] = useState<JournalEntryDraft | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState<JournalEntry | null>(null);
  const conflictRef = useRef<HTMLElement>(null);
  const conflictTitleId = useId();
  const conflictTextId = useId();

  useEffect(() => {
    let active = true;
    setStatus("loading");
    getJournalEntry(entryId).then(
      (loaded) => {
        if (!active) return;
        setEntry(loaded);
        setDraft(draftFromEntry(loaded));
        setStatus("ready");
      },
      () => {
        if (!active) return;
        setError("This journal entry could not be loaded.");
        setStatus("error");
      },
    );
    return () => {
      active = false;
    };
  }, [entryId]);

  useEffect(() => {
    if (conflict) conflictRef.current?.focus();
  }, [conflict]);

  const save = async (version: number) => {
    if (!draft) return;
    setStatus("saving");
    setError("");
    try {
      const saved = await saveJournalEntry(entryId, draft, version);
      setEntry(saved);
      setDraft(draftFromEntry(saved));
      setConflict(null);
      setStatus("saved");
    } catch (failure) {
      if (failure instanceof JournalConflictError) {
        setConflict(failure.server);
        setStatus("ready");
        return;
      }
      setError("Saving failed. Your changes are still here, so try again.");
      setStatus("error");
    }
  };

  const reloadTheirs = () => {
    if (!conflict) return;
    setEntry(conflict);
    setDraft(draftFromEntry(conflict));
    setConflict(null);
    setStatus("ready");
  };

  if (!entry || !draft) {
    return status === "error" ? (
      <p role="alert" className="font-bold text-red-600">
        {error}
      </p>
    ) : (
      <p role="status" className="text-muted">
        Loading journal entry…
      </p>
    );
  }

  const saving = status === "saving";
  const changedFields = conflict
    ? JOURNAL_TEXT_FIELDS.filter((field) => draft[field] !== conflict[field])
    : [];

  return (
    <form
      className="space-y-4 max-w-2xl w-full"
      onSubmit={(event) => {
        event.preventDefault();
        void save(entry.version);
      }}
    >
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="text-2xl font-black">Journal entry · {entry.date}</h2>
        <span className="text-xs text-muted">Version {entry.version}</span>
      </div>

      {conflict && (
        <section
          ref={conflictRef}
          tabIndex={-1}
          role="alertdialog"
          aria-labelledby={conflictTitleId}
          aria-describedby={conflictTextId}
          className="rounded-xl border-4 border-amber-500 bg-amber-50 p-4 space-y-3 dark:bg-amber-950/40"
        >
          <h3 id={conflictTitleId} className="font-black">
            This entry was changed in another tab or device
          </h3>
          <p id={conflictTextId} className="text-sm">
            Version {conflict.version} was saved after you opened this one.
            Reload it to see those changes (your unsaved edits are dropped), or
            keep your changes and save them over it.
          </p>
          {changedFields.length > 0 && (
            <dl className="text-sm space-y-1">
              {changedFields.map((field) => (
                <div key={field}>
                  <dt className="font-bold">{FIELD_LABELS[field]} (saved)</dt>
                  <dd className="whitespace-pre-wrap">
                    {conflict[field] || "(empty)"}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={reloadTheirs}
              disabled={saving}
              className="px-3 py-2 rounded-lg border-2 border-black font-bold"
            >
              Reload their version
            </button>
            <button
              type="button"
              onClick={() => void save(conflict.version)}
              disabled={saving}
              className="px-3 py-2 rounded-lg bg-black text-white font-bold"
            >
              Keep my changes
            </button>
          </div>
        </section>
      )}

      {JOURNAL_TEXT_FIELDS.map((field) => {
        const inputId = `journal-${entryId}-${field}`;
        const value = draft[field];
        const update = (next: string) =>
          setDraft((current) =>
            current ? { ...current, [field]: next } : current,
          );
        return (
          <div key={field} className="flex flex-col gap-1">
            <label htmlFor={inputId} className="font-bold">
              {FIELD_LABELS[field]}
            </label>
            {field === "title" ? (
              <input
                id={inputId}
                value={value}
                disabled={saving}
                onChange={(event) => update(event.target.value)}
                className="rounded-lg border-2 border-black/20 p-2"
              />
            ) : (
              <textarea
                id={inputId}
                value={value}
                disabled={saving}
                rows={field === "what_i_learned" ? 5 : 3}
                onChange={(event) => update(event.target.value)}
                className="rounded-lg border-2 border-black/20 p-2"
              />
            )}
          </div>
        );
      })}

      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={saving || conflict !== null}
          className="px-4 py-2 rounded-lg bg-black text-white font-bold disabled:opacity-50"
        >
          {saving ? "Saving…" : "Save"}
        </button>
        {status === "saved" && (
          <span role="status" className="text-sm text-green-700">
            Saved
          </span>
        )}
        {status === "error" && (
          <span role="alert" className="text-sm font-bold text-red-600">
            {error}
          </span>
        )}
      </div>
    </form>
  );
}
