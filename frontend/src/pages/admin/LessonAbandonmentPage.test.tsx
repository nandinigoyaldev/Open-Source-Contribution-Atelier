import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fetchApi } from "../../lib/api";
import LessonAbandonmentPage from "./LessonAbandonmentPage";

vi.mock("../../lib/api", () => ({ fetchApi: vi.fn() }));
vi.mock("../../lib/curriculum", () => ({
  loadCurriculumCached: () => Promise.resolve({ modules: [] }),
  flattenCurriculumLessons: () => [{ slug: "intro", title: "Intro lesson" }],
}));

const base = { min_group_size: 5, inactivity_timeout_minutes: 30 };

const storedLesson = {
  slug: "stored",
  title: "Database lesson",
  content: "### Setup",
};

/** Answers the lesson list, then hands report requests to `report`. */
function mockApi(report: () => Promise<unknown>) {
  vi.mocked(fetchApi).mockImplementation((path: string) => {
    if (!path.startsWith("/content/published-lessons/")) return report();
    return Promise.resolve(
      path.includes("cursor=")
        ? { results: [storedLesson], next: null }
        : { results: [], next: "http://api.test/lessons/?cursor=two" },
    );
  });
}

async function choose(name = "Intro lesson", slug = "intro") {
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <LessonAbandonmentPage />
    </QueryClientProvider>,
  );
  await screen.findByRole("option", { name });
  fireEvent.change(screen.getByRole("combobox"), {
    target: { value: slug },
  });
}

describe("LessonAbandonmentPage", () => {
  beforeEach(() => {
    vi.mocked(fetchApi).mockReset();
  });

  it("shows the counts and marks small groups as hidden", async () => {
    mockApi(() =>
      Promise.resolve({
        ...base,
        enough_data: true,
        learners: 12,
        steps: [
          { step: 0, stopped: 7, hidden: false },
          { step: 1, stopped: null, hidden: true },
        ],
      }),
    );
    await choose();

    expect(await screen.findByText("Fewer than 5")).toBeTruthy();
    expect(screen.getByText("7")).toBeTruthy();
  });

  it("explains when there is not enough data", async () => {
    mockApi(() =>
      Promise.resolve({
        ...base,
        enough_data: false,
        learners: null,
        steps: [],
      }),
    );
    await choose();

    expect(await screen.findByText(/not enough data yet/i)).toBeTruthy();
  });

  it("says when the report cannot be loaded", async () => {
    mockApi(() => Promise.reject(new Error("403")));
    await choose();

    expect(await screen.findByRole("alert")).toBeTruthy();
  });

  it("lists database lessons and names their sections", async () => {
    mockApi(() =>
      Promise.resolve({
        ...base,
        enough_data: true,
        learners: 6,
        steps: [
          { step: 0, stopped: 0, hidden: false },
          { step: 1, stopped: 6, hidden: false },
        ],
      }),
    );
    await choose("Database lesson", "stored");

    expect(await screen.findByText("Setup")).toBeTruthy();
  });
});
