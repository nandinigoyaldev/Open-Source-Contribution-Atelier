import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { MaintainerReplyToneCoach } from "../components/ui/MaintainerReplyToneCoach";
import { TONE_PRESETS } from "../lib/maintainerReplyToneCoach";

const progress = {
  syncProgress: vi.fn(),
  isLessonCompleted: () => false,
};

vi.mock("../hooks/useUserProgress", () => ({
  useUserProgress: () => progress,
}));

function renderCoach() {
  render(
    <MemoryRouter>
      <MaintainerReplyToneCoach enableXp={false} />
    </MemoryRouter>,
  );
  return {
    textarea: screen.getByLabelText("Reply draft") as HTMLTextAreaElement,
  };
}

const presetButton = (label: string) =>
  screen.getByRole("button", { name: label });

const byId = (id: string) => TONE_PRESETS.find((p) => p.id === id)!;

describe("MaintainerReplyToneCoach presets", () => {
  beforeEach(() => {
    // The component tries to load extra examples from /content; keep the
    // built-in examples so the test does not depend on the network.
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: false, json: async () => null }),
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("offers the welcoming, concise and firm presets", () => {
    renderCoach();
    for (const label of ["Welcoming", "Concise", "Firm"]) {
      expect(presetButton(label)).toBeDefined();
    }
  });

  it("describes the selected preset in visible text, not only a tooltip", () => {
    renderCoach();
    expect(screen.queryByTestId("tone-preset-description")).toBeNull();

    fireEvent.click(presetButton("Firm"));

    expect(screen.getByTestId("tone-preset-description").textContent).toContain(
      byId("firm").description,
    );
  });

  it("seeds the editor with each preset's own example reply", () => {
    const { textarea } = renderCoach();
    const seen = new Set<string>();

    for (const preset of TONE_PRESETS) {
      fireEvent.click(presetButton(preset.label));
      expect(textarea.value).toBe(preset.text);
      expect(presetButton(preset.label).getAttribute("aria-pressed")).toBe(
        "true",
      );
      seen.add(textarea.value);
    }

    expect(seen.size).toBe(TONE_PRESETS.length);
  });

  it("switches presets without a prompt while the draft is empty", () => {
    const { textarea } = renderCoach();

    fireEvent.click(presetButton("Concise"));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(textarea.value).toBe(byId("concise").text);
  });

  it("switches presets without a prompt while the seeded text is untouched", () => {
    const { textarea } = renderCoach();

    fireEvent.click(presetButton("Welcoming"));
    fireEvent.click(presetButton("Firm"));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(textarea.value).toBe(byId("firm").text);
  });

  it("asks before replacing a draft the learner typed from scratch", () => {
    const { textarea } = renderCoach();
    fireEvent.change(textarea, { target: { value: "my own reply" } });

    fireEvent.click(presetButton("Concise"));

    expect(screen.getByRole("dialog")).toBeDefined();
    expect(screen.getByText("Replace your draft?")).toBeDefined();
    expect(textarea.value).toBe("my own reply");
  });

  it("asks before replacing an edited preset, and Keep my draft keeps the edits", () => {
    const { textarea } = renderCoach();
    fireEvent.click(presetButton("Welcoming"));
    const edited = `${byId("welcoming").text} Also, thanks for the screenshots.`;
    fireEvent.change(textarea, { target: { value: edited } });

    fireEvent.click(presetButton("Firm"));
    expect(screen.getByRole("dialog")).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Keep my draft" }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(textarea.value).toBe(edited);
    expect(presetButton("Welcoming").getAttribute("aria-pressed")).toBe("true");
    expect(presetButton("Firm").getAttribute("aria-pressed")).toBe("false");
  });

  it("Replace draft swaps in the chosen preset after confirmation", () => {
    const { textarea } = renderCoach();
    fireEvent.change(textarea, { target: { value: "my own reply" } });
    fireEvent.click(presetButton("Firm"));

    fireEvent.click(screen.getByRole("button", { name: "Replace draft" }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(textarea.value).toBe(byId("firm").text);
    expect(presetButton("Firm").getAttribute("aria-pressed")).toBe("true");
  });

  it("closing the dialog with Escape keeps the draft", () => {
    const { textarea } = renderCoach();
    fireEvent.change(textarea, { target: { value: "my own reply" } });
    fireEvent.click(presetButton("Concise"));

    fireEvent.keyDown(document, { key: "Escape" });

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(textarea.value).toBe("my own reply");
  });
});
