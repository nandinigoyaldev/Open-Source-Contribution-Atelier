import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  DEFAULT_JOURNAL_TAGS,
  listJournalEntries,
  type JournalEntry,
} from "../lib/journalApi";
import { LearningJournalEmptyState } from "../components/journal/LearningJournalEmptyState";

export function JournalPage() {
  const [entries, setEntries] = useState<JournalEntry[]>([]);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");

    listJournalEntries(selectedTags)
      .then((data) => {
        if (!active) return;
        setEntries(Array.isArray(data) ? data : []);
        setLoading(false);
      })
      .catch(() => {
        if (!active) return;
        setError("Failed to load learning journal entries.");
        setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [selectedTags]);

  const availableTags = useMemo(() => {
    const tagSet = new Set<string>(DEFAULT_JOURNAL_TAGS);
    for (const entry of entries) {
      for (const tag of entry.tags ?? []) {
        tagSet.add(tag);
      }
    }
    for (const tag of selectedTags) {
      tagSet.add(tag);
    }
    return Array.from(tagSet).sort();
  }, [entries, selectedTags]);

  const toggleTag = (tag: string) => {
    setSelectedTags((prev) =>
      prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag],
    );
  };

  return (
    <main className="mx-auto max-w-4xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Learning Journal</h1>
          <p className="text-sm text-gray-600 dark:text-gray-400">
            Filter reflections by one or more tags.
          </p>
        </div>
        {selectedTags.length > 0 && (
          <button
            type="button"
            onClick={() => setSelectedTags([])}
            className="rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium hover:bg-gray-100 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            Clear filters ({selectedTags.length})
          </button>
        )}
      </div>

      <section aria-label="Tag filters" className="flex flex-wrap gap-2">
        {availableTags.map((tag) => {
          const active = selectedTags.includes(tag);
          return (
            <button
              key={tag}
              type="button"
              aria-pressed={active}
              onClick={() => toggleTag(tag)}
              className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                active
                  ? "bg-blue-600 text-white"
                  : "bg-gray-100 text-gray-700 hover:bg-gray-200 dark:bg-gray-800 dark:text-gray-300 dark:hover:bg-gray-700"
              }`}
            >
              #{tag}
            </button>
          );
        })}
      </section>

      {error && (
        <p role="alert" className="text-sm font-semibold text-red-600">
          {error}
        </p>
      )}

      {loading ? (
        <div className="space-y-3 animate-pulse">
          <div className="h-24 rounded-xl bg-gray-200 dark:bg-gray-800" />
          <div className="h-24 rounded-xl bg-gray-200 dark:bg-gray-800" />
        </div>
      ) : entries.length === 0 ? (
        <LearningJournalEmptyState />
      ) : (
        <ul className="space-y-4">
          {entries.map((entry) => (
            <li
              key={entry.id}
              className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm dark:border-gray-800 dark:bg-gray-900"
            >
              <div className="flex items-start justify-between gap-2">
                <Link
                  to={`/journal/${entry.id}`}
                  className="text-lg font-semibold hover:underline"
                >
                  {entry.title || `Journal Entry — ${entry.date}`}
                </Link>
                <span className="text-xs text-gray-500">{entry.date}</span>
              </div>
              {entry.what_i_learned && (
                <p className="mt-2 line-clamp-2 text-sm text-gray-600 dark:text-gray-400">
                  {entry.what_i_learned}
                </p>
              )}
              {entry.tags && entry.tags.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {entry.tags.map((tag) => (
                    <span
                      key={tag}
                      className="rounded-full bg-gray-100 px-2.5 py-0.5 text-xs text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                    >
                      #{tag}
                    </span>
                  ))}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

export default JournalPage;
