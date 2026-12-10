import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { JournalEntryEditor } from "./JournalEntryEditor";
import { fetchApi } from "../../lib/api";
import { ApiError } from "../../lib/apiErrors";
import type { JournalEntry } from "../../lib/journalApi";

vi.mock("../../lib/api", () => ({ fetchApi: vi.fn() }));

const mockedFetch = vi.mocked(fetchApi);

const ENTRY_URL = "/learning-journal/entries/7/";

function entry(overrides: Partial<JournalEntry> = {}): JournalEntry {
  return {
    id: 7,
    date: "2026-12-01",
    title: "Rebasing",
    what_i_learned: "How rebase rewrites commits",
    challenges_faced: "",
    key_takeaways: "",
    tomorrow_goals: "",
    version: 3,
    updated_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

const theirs = entry({
  what_i_learned: "Saved from my phone",
  version: 4,
  updated_at: "2026-12-01T10:05:00Z",
});

const conflict409 = (server: JournalEntry) =>
  new ApiError("conflict", {
    status: 409,
    body: {
      error: "conflict",
      server_version: server.version,
      server_data: server,
    },
  });

// setup.ts keeps fake timers on, so let pending promises and React updates
// settle by moving the clock explicitly.
const flush = () =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });

/** The JSON body of the n-th PATCH the editor sent. */
function patchBody(n = 0) {
  const patches = mockedFetch.mock.calls.filter(
    ([, options]) => options?.method === "PATCH",
  );
  return JSON.parse(String(patches[n][1]?.body));
}

async function renderEditor() {
  render(<JournalEntryEditor entryId={7} />);
  await flush();
}

function typeLearned(text: string) {
  fireEvent.change(screen.getByLabelText("What I learned"), {
    target: { value: text },
  });
}

async function saveAndConflict() {
  mockedFetch.mockRejectedValueOnce(conflict409(theirs));
  typeLearned("Written in this tab");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await flush();
}

beforeEach(() => {
  mockedFetch.mockReset();
  mockedFetch.mockResolvedValueOnce(entry());
});
afterEach(cleanup);

describe("JournalEntryEditor", () => {
  it("saves with the version it loaded", async () => {
    await renderEditor();
    mockedFetch.mockResolvedValueOnce(
      entry({ what_i_learned: "Edited", version: 4 }),
    );

    typeLearned("Edited");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await flush();

    expect(mockedFetch).toHaveBeenCalledWith(
      ENTRY_URL,
      expect.objectContaining({ method: "PATCH" }),
    );
    expect(patchBody()).toMatchObject({ what_i_learned: "Edited", version: 3 });
    expect(screen.getByRole("status")).toHaveTextContent("Saved");
    expect(screen.getByText("Version 4")).toBeInTheDocument();
  });

  it("shows the conflict and the saved text instead of overwriting", async () => {
    await renderEditor();
    await saveAndConflict();

    const dialog = screen.getByRole("alertdialog", {
      name: "This entry was changed in another tab or device",
    });
    expect(dialog).toHaveFocus();
    expect(within(dialog).getByText("Saved from my phone")).toBeInTheDocument();
    expect(within(dialog).getByText(/Version 4 was saved/)).toBeInTheDocument();
    expect(screen.getByLabelText("What I learned")).toHaveValue(
      "Written in this tab",
    );
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("reload their version replaces the draft and saves on top of it", async () => {
    await renderEditor();
    await saveAndConflict();

    fireEvent.click(
      screen.getByRole("button", { name: "Reload their version" }),
    );
    await flush();

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("What I learned")).toHaveValue(
      "Saved from my phone",
    );
    expect(screen.getByText("Version 4")).toBeInTheDocument();

    mockedFetch.mockResolvedValueOnce(entry({ version: 5 }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await flush();
    expect(patchBody(1)).toMatchObject({
      what_i_learned: "Saved from my phone",
      version: 4,
    });
  });

  it("keep my changes saves the draft again with the server version", async () => {
    await renderEditor();
    await saveAndConflict();
    mockedFetch.mockResolvedValueOnce(
      entry({ what_i_learned: "Written in this tab", version: 5 }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Keep my changes" }));
    await flush();

    expect(patchBody(1)).toMatchObject({
      what_i_learned: "Written in this tab",
      version: 4,
    });
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("What I learned")).toHaveValue(
      "Written in this tab",
    );
    expect(screen.getByText("Version 5")).toBeInTheDocument();
  });

  it("asks again when someone saved once more before keep my changes", async () => {
    await renderEditor();
    await saveAndConflict();
    const newer = entry({ what_i_learned: "Third tab", version: 5 });
    mockedFetch.mockRejectedValueOnce(conflict409(newer));

    fireEvent.click(screen.getByRole("button", { name: "Keep my changes" }));
    await flush();

    const dialog = screen.getByRole("alertdialog");
    expect(within(dialog).getByText("Third tab")).toBeInTheDocument();
    expect(within(dialog).getByText(/Version 5 was saved/)).toBeInTheDocument();
  });

  it("keeps the draft when a save fails for another reason", async () => {
    await renderEditor();
    mockedFetch.mockRejectedValueOnce(
      new ApiError("Server error", { status: 500 }),
    );

    typeLearned("Unsaved words");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await flush();

    expect(screen.getByRole("alert")).toHaveTextContent("Saving failed");
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("What I learned")).toHaveValue(
      "Unsaved words",
    );
  });
});
