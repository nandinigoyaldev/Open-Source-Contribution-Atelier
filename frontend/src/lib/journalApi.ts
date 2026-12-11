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
export type JournalEntryDraft = Pick<JournalEntry, JournalTextField>;

export function draftFromEntry(entry: JournalEntry): JournalEntryDraft {
  const draft = {} as JournalEntryDraft;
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
