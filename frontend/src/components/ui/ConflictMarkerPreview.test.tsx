import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import {
  ConflictMarkerPreview,
  classifyConflictLines,
} from "./ConflictMarkerPreview";

const OPEN = "<".repeat(7);
const SEP = "=".repeat(7);
const CLOSE = ">".repeat(7);

const NESTED_FIXTURE = [
  "shared start",
  `${OPEN} HEAD`,
  "our line",
  `${OPEN} feature/nested`,
  "nested our line",
  SEP,
  "nested their line",
  `${CLOSE} feature/nested`,
  SEP,
  "their line",
  `${CLOSE} feature/login`,
  "shared end",
].join("\n");

describe("classifyConflictLines", () => {
  it("classifies markers, labels and both sides of a nested conflict", () => {
    const lines = classifyConflictLines(NESTED_FIXTURE);
    expect(lines.map((l) => l.kind)).toEqual([
      "normal",
      "current-marker",
      "current",
      "current-marker",
      "current",
      "separator",
      "incoming",
      "incoming-marker",
      "separator",
      "incoming",
      "incoming-marker",
      "normal",
    ]);
    expect(lines[1].label).toBe("HEAD");
    expect(lines[3].label).toBe("feature/nested");
    expect(lines[10].label).toBe("feature/login");
  });

  it("treats a separator outside a conflict as normal text", () => {
    const lines = classifyConflictLines(`title\n${SEP}\nbody`);
    expect(lines.map((l) => l.kind)).toEqual([
      "normal",
      "normal",
      "normal",
    ]);
  });

  it("keeps highlighting an unterminated conflict to end of file", () => {
    const lines = classifyConflictLines(`${OPEN} HEAD\nour line`);
    expect(lines.map((l) => l.kind)).toEqual(["current-marker", "current"]);
  });
});

describe("ConflictMarkerPreview", () => {
  it("renders distinct marker, label and side styling (nested fixture)", () => {
    const { container } = render(
      <ConflictMarkerPreview content={NESTED_FIXTURE} />,
    );
    expect(container.firstChild).toMatchSnapshot();

    const labels = screen.getAllByTestId("conflict-branch-label");
    expect(labels.map((l) => l.textContent)).toEqual([
      "HEAD",
      "feature/nested",
      "feature/nested",
      "feature/login",
    ]);

    const kinds = Array.from(container.querySelectorAll("[data-kind]")).map(
      (el) => el.getAttribute("data-kind"),
    );
    expect(kinds).toContain("separator");
    expect(kinds).toContain("current");
    expect(kinds).toContain("incoming");
  });

  it("updates highlighting live when the content changes", () => {
    const { rerender, container } = render(
      <ConflictMarkerPreview content="plain line" />,
    );
    expect(
      container.querySelector('[data-kind="current-marker"]'),
    ).toBeNull();

    rerender(
      <ConflictMarkerPreview
        content={`${OPEN} HEAD\nours\n${SEP}\ntheirs\n${CLOSE} feature`}
      />,
    );
    expect(
      container.querySelector('[data-kind="current-marker"]'),
    ).not.toBeNull();
    expect(screen.getByText("ours")).toHaveAttribute("data-kind", "current");
    expect(screen.getByText("theirs")).toHaveAttribute(
      "data-kind",
      "incoming",
    );
  });
});
