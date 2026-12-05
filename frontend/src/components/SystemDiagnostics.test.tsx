import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { version } from "../../package.json";
import { SystemDiagnostics } from "./SystemDiagnostics";
import { copyText, ClipboardError } from "../lib/clipboard";

vi.mock("../lib/clipboard", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../lib/clipboard")>()),
  copyText: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("SystemDiagnostics", () => {
  it("displays browser values and copies them as Markdown", async () => {
    vi.stubGlobal("navigator", {
      userAgent: "Test browser",
      storage: {
        estimate: vi.fn().mockResolvedValue({ quota: 2 * 1024 ** 3 }),
      },
    });
    vi.mocked(copyText).mockResolvedValue({
      ok: true,
      method: "clipboard-api",
    });
    render(<SystemDiagnostics />);
    expect(await screen.findByText("2.00 GiB")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copy System Info" }));
    await waitFor(() =>
      expect(copyText).toHaveBeenCalledWith(
        `### System information\n- **App version:** ${version}\n- **User agent:** Test browser\n- **Viewport:** ${window.innerWidth} × ${window.innerHeight} px\n- **Storage quota:** 2.00 GiB`,
      ),
    );
    expect(
      await screen.findByText("System information copied."),
    ).toBeInTheDocument();
    vi.stubGlobal("innerWidth", 375);
    fireEvent.resize(window);
    expect(
      screen.getByText(`${window.innerWidth} × ${window.innerHeight} px`),
    ).toBeInTheDocument();
  });

  it("handles unavailable storage and failed copying", async () => {
    vi.stubGlobal("navigator", { userAgent: "" });
    vi.mocked(copyText).mockResolvedValue({
      ok: false,
      method: "unavailable",
      error: new ClipboardError("COPY_FAILED", "Unavailable"),
    });
    render(<SystemDiagnostics />);
    expect(screen.getAllByText("Unavailable")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Copy System Info" }));
    expect(
      await screen.findByText(/Could not copy system information/),
    ).toBeInTheDocument();
  });

  it("handles a rejected storage estimate", async () => {
    vi.stubGlobal("navigator", {
      userAgent: "Test browser",
      storage: { estimate: vi.fn().mockRejectedValue(new Error("denied")) },
    });
    render(<SystemDiagnostics />);
    expect(await screen.findByText("Unavailable")).toBeInTheDocument();
  });
});
