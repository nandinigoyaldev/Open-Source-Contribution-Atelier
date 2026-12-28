import { useEffect, useId, useRef, useState } from "react";
import {
  DEFAULT_JOURNAL_TAGS,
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
  const [tagInput, setTagInput] = useState("");
  const [tagAutocomplete, setTagAutocomplete] = useState<{
    field: JournalTextField;
    query: string;
    startIndex: number;
    endIndex: number;
  } | null>(null);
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

        const handleTextareaChange = (
          event: React.ChangeEvent<HTMLTextAreaElement>,
        ) => {
          const next = event.target.value;
          update(next);
          const cursor = event.target.selectionStart ?? next.length;
          const textBeforeCursor = next.slice(0, cursor);
          const match = textBeforeCursor.match(/#([a-zA-Z0-9_-]*)$/);
          if (match) {
            setTagAutocomplete({
              field,
              query: match[1].toLowerCase(),
              startIndex: cursor - match[0].length,
              endIndex: cursor,
            });
          } else if (tagAutocomplete?.field === field) {
            setTagAutocomplete(null);
          }
        };

        const applyTagSuggestion = (tag: string) => {
          if (!tagAutocomplete) return;
          const before = value.slice(0, tagAutocomplete.startIndex);
          const after = value.slice(tagAutocomplete.endIndex);
          const nextText = `${before}#${tag} ${after}`;
          setDraft((current) => {
            if (!current) return current;
            const nextTags = current.tags.includes(tag)
              ? current.tags
              : [...current.tags, tag];
            return { ...current, [field]: nextText, tags: nextTags };
          });
          setTagAutocomplete(null);
        };

        const availableSuggestions =
          tagAutocomplete?.field === field
            ? Array.from(new Set([...DEFAULT_JOURNAL_TAGS, ...draft.tags]))
                .filter((t) => t.includes(tagAutocomplete.query))
                .slice(0, 6)
            : [];

        return (
          <div key={field} className="relative flex flex-col gap-1">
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
              <>
                <textarea
                  id={inputId}
                  value={value}
                  disabled={saving}
                  rows={field === "what_i_learned" ? 5 : 3}
                  onChange={handleTextareaChange}
                  className="rounded-lg border-2 border-black/20 p-2"
                />
                {availableSuggestions.length > 0 && (
                  <ul
                    role="listbox"
                    aria-label="Tag suggestions"
                    className="z-10 mt-1 max-h-40 overflow-y-auto rounded-lg border border-black/20 bg-white shadow-md dark:border-gray-700 dark:bg-gray-900"
                  >
                    {availableSuggestions.map((tag) => (
                      <li key={tag}>
                        <button
                          type="button"
                          onClick={() => applyTagSuggestion(tag)}
                          className="w-full px-3 py-1.5 text-left text-sm hover:bg-gray-100 dark:hover:bg-gray-800"
                        >
                          #{tag}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </div>
        );
      })}

      <div className="flex flex-col gap-2">
        <span className="font-bold">Tags</span>
        <div className="flex flex-wrap gap-2">
          {draft.tags.map((tag) => (
            <span
              key={tag}
              className="inline-flex items-center gap-1 rounded-full bg-gray-100 px-3 py-1 text-xs font-medium text-gray-800 dark:bg-gray-800 dark:text-gray-200"
            >
              #{tag}
              <button
                type="button"
                aria-label={`Remove tag ${tag}`}
                disabled={saving}
                onClick={() =>
                  setDraft((current) =>
                    current
                      ? {
                          ...current,
                          tags: current.tags.filter((t) => t !== tag),
                        }
                      : current,
                  )
                }
                className="ml-1 text-gray-500 hover:text-gray-900 dark:hover:text-white"
              >
                ×
              </button>
            </span>
          ))}
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            value={tagInput}
            disabled={saving}
            placeholder="Add a tag (e.g. python)"
            onChange={(event) => setTagInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                const normalized = tagInput.trim().replace(/^#/, "").toLowerCase();
                if (normalized && !draft.tags.includes(normalized)) {
                  setDraft((current) =>
                    current
                      ? { ...current, tags: [...current.tags, normalized] }
                      : current,
                  );
                }
                setTagInput("");
              }
            }}
            className="rounded-lg border-2 border-black/20 px-3 py-1.5 text-sm"
          />
          <button
            type="button"
            disabled={saving}
            onClick={() => {
              const normalized = tagInput.trim().replace(/^#/, "").toLowerCase();
              if (normalized && !draft.tags.includes(normalized)) {
                setDraft((current) =>
                  current
                    ? { ...current, tags: [...current.tags, normalized] }
                    : current,
                );
              }
              setTagInput("");
            }}
            className="rounded-lg border-2 border-black/20 px-3 py-1.5 text-sm font-bold"
          >
            Add tag
          </button>
        </div>
      </div>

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
