import { fetchApi } from "./api";
import { ApiError } from "./apiErrors";

/** A learning journal entry as the API returns it (only the fields the editor uses). */
export interface JournalEntry {
  id: number;
  date: string;
  title: string;
  what_i_learned: string;
  challenges_faced: string;
  key_takeaways: string;
  tomorrow_goals: string;
  tags: string[];
  /** Bumped by the server on every save; send it back to prove you saw the latest. */
  version: number;
  updated_at: string;
}

export const JOURNAL_TEXT_FIELDS = [
  "title",
  "what_i_learned",
  "challenges_faced",
  "key_takeaways",
  "tomorrow_goals",
] as const;

export type JournalTextField = (typeof JOURNAL_TEXT_FIELDS)[number];
export type JournalEntryDraft = Pick<JournalEntry, JournalTextField> & {
  tags: string[];
};

export const DEFAULT_JOURNAL_TAGS = [
  "python",
  "typescript",
  "react",
  "django",
  "debugging",
  "git",
  "testing",
  "architecture",
  "algorithms",
  "devops",
] as const;

export function draftFromEntry(entry: JournalEntry): JournalEntryDraft {
  const draft = { tags: entry.tags ?? [] } as JournalEntryDraft;
  for (const field of JOURNAL_TEXT_FIELDS) draft[field] = entry[field] ?? "";
  return draft;
}

/** Someone saved a newer version of the entry; `server` is that version. */
export class JournalConflictError extends Error {
  readonly server: JournalEntry;

  constructor(server: JournalEntry) {
    super("This journal entry was changed in another tab or device.");
    this.name = "JournalConflictError";
    this.server = server;
  }
}

const entryPath = (id: number) => `/learning-journal/entries/${id}/`;

export function getJournalEntry(id: number): Promise<JournalEntry> {
  return fetchApi<JournalEntry>(entryPath(id));
}

export function listJournalEntries(tags?: string[]): Promise<JournalEntry[]> {
  const params = new URLSearchParams();
  if (tags && tags.length > 0) {
    params.set("tags", tags.join(","));
  }
  const query = params.toString();
  const url = query
    ? `/learning-journal/entries/?${query}`
    : "/learning-journal/entries/";
  return fetchApi<JournalEntry[]>(url);
}

/**
 * Save the draft on top of `version`, the version the editor last read.
 *
 * The server refuses the save with 409 when the entry changed since then; that
 * is thrown as a JournalConflictError carrying the server's entry.
 */
export async function saveJournalEntry(
  id: number,
  draft: JournalEntryDraft,
  version: number,
): Promise<JournalEntry> {
  try {
    return await fetchApi<JournalEntry>(entryPath(id), {
      method: "PATCH",
      body: JSON.stringify({ ...draft, version }),
      suppressErrorToast: true,
    });
  } catch (error) {
    const server = conflictingEntry(error);
    if (server) throw new JournalConflictError(server);
    throw error;
  }
}

function conflictingEntry(error: unknown): JournalEntry | null {
  if (!(error instanceof ApiError) || error.status !== 409) return null;
  const body = error.body as { server_data?: JournalEntry } | undefined;
  return body?.server_data ?? null;
}
