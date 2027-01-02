import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchApi } from "../lib/api";
import { useLessonStepTracking } from "./useLessonStepTracking";

vi.mock("../lib/api", () => ({ fetchApi: vi.fn(() => Promise.resolve()) }));

const markdown = "Intro\n\n## One\n\nText\n\n## Two";

function heading(top: number, tag = "h2") {
  const element = document.createElement(tag);
  element.getBoundingClientRect = () => ({ top, height: 20 }) as DOMRect;
  return element;
}

const sent = () =>
  vi
    .mocked(fetchApi)
    .mock.calls.map((call) => JSON.parse(call[1]?.body as string));

describe("useLessonStepTracking", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.mocked(fetchApi).mockClear();
  });
  afterEach(() => vi.useRealTimers());

  it("reports only section numbers, and only when the learner gets further", () => {
    const container = document.createElement("article");
    container.append(heading(100), heading(5000));
    const containerRef = { current: container };

    renderHook(() =>
      useLessonStepTracking({
        slug: "intro",
        markdown,
        completed: false,
        containerRef,
      }),
    );
    document.dispatchEvent(new Event("scroll"));
    document.dispatchEvent(new Event("scroll"));

    const base = { lesson_slug: "intro", step_count: 3, completed: false };
    expect(sent()).toEqual([
      { ...base, step: 0 },
      { ...base, step: 1 },
    ]);
  });

  it("follows third-level sections in a lesson without second-level ones", () => {
    const container = document.createElement("article");
    container.append(heading(100, "h3"), heading(200, "h3"));
    const containerRef = { current: container };

    renderHook(() =>
      useLessonStepTracking({
        slug: "intro",
        markdown: "### One\n\nText\n\n### Two",
        completed: false,
        containerRef,
      }),
    );
    document.dispatchEvent(new Event("scroll"));

    expect(sent().at(-1)).toMatchObject({ step: 2, step_count: 3 });
  });

  it("stops sending heartbeats once the learner is idle", () => {
    const containerRef = { current: document.createElement("article") };
    renderHook(() =>
      useLessonStepTracking({
        slug: "intro",
        markdown,
        completed: false,
        containerRef,
      }),
    );

    vi.advanceTimersByTime(30 * 60 * 1000);

    // The first report, then one heartbeat for the activity of opening it.
    expect(sent()).toHaveLength(2);
  });
});
