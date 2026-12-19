import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nextProvider } from "react-i18next";
import i18n from "../lib/i18n";
import { OfflineBanner } from "../components/OfflineBanner";
import {
  getPendingQueueSummary,
  retryPendingActions,
  subscribePendingQueue,
} from "../lib/offlineQueueStatus";

vi.mock("../lib/offlineQueueStatus", () => ({
  getPendingQueueSummary: vi.fn(),
  retryPendingActions: vi.fn(),
  subscribePendingQueue: vi.fn(),
}));

let notify: () => void;
const unsubscribe = vi.fn();
const summary = (count: number, oldest: number | null = null) => ({
  count,
  oldest,
  quizCount: 0,
});
const renderBanner = () =>
  render(
    <I18nextProvider i18n={i18n}>
      <OfflineBanner />
    </I18nextProvider>,
  );

describe("offline queue banner", () => {
  beforeEach(() => {
    void i18n.changeLanguage("en");
    vi.mocked(getPendingQueueSummary)
      .mockReset()
      .mockResolvedValue(summary(2, 1609459200000));
    vi.mocked(retryPendingActions).mockReset();
    vi.mocked(subscribePendingQueue).mockImplementation((callback) => {
      notify = callback;
      return unsubscribe;
    });
    unsubscribe.mockClear();
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("loads the pending count and oldest timestamp and unsubscribes", async () => {
    renderBanner();
    expect(screen.queryByText(/actions pending/)).not.toBeInTheDocument();
    expect(await screen.findByText(/2 actions pending/)).toBeInTheDocument();
    expect(screen.getByText(/Oldest queued/)).toHaveTextContent(
      new Date(1609459200000).toLocaleString("en"),
    );
    cleanup();
    expect(unsubscribe).toHaveBeenCalledOnce();
  });

  it("updates when actions are added and flushed", async () => {
    renderBanner();
    await screen.findByText(/2 actions pending/);
    vi.mocked(getPendingQueueSummary).mockResolvedValueOnce(
      summary(3, 1609459200000),
    );
    act(() => notify());
    expect(await screen.findByText(/3 actions pending/)).toBeInTheDocument();
    vi.mocked(getPendingQueueSummary).mockResolvedValueOnce(summary(0));
    act(() => notify());
    expect(await screen.findByText(/0 actions pending/)).toBeInTheDocument();
    expect(screen.queryByText(/Oldest queued/)).not.toBeInTheDocument();
  });

  it.each([
    ["success", "Sync completed."],
    ["failed", "Some actions could not be synced."],
    ["unavailable", "Sync is unavailable right now."],
  ] as const)("reports %s retry", async (result, message) => {
    vi.mocked(retryPendingActions).mockResolvedValue(result);
    renderBanner();
    fireEvent.click(await screen.findByRole("button", { name: "Retry sync" }));
    expect(await screen.findByText(message)).toBeInTheDocument();
  });

  it("does not offer retry for an empty queue", async () => {
    vi.mocked(getPendingQueueSummary).mockResolvedValue(summary(0));
    renderBanner();
    await screen.findByText(/0 actions pending/);
    expect(
      screen.queryByRole("button", { name: "Retry sync" }),
    ).not.toBeInTheDocument();
  });

  it("prevents overlapping retries", async () => {
    let finish!: (value: "success") => void;
    vi.mocked(retryPendingActions).mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    renderBanner();
    const button = await screen.findByRole("button", { name: "Retry sync" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(retryPendingActions).toHaveBeenCalledTimes(1);
    expect(button).toBeDisabled();
    await act(async () => finish("success"));
    await waitFor(() =>
      expect(screen.getByText("Sync completed.")).toBeInTheDocument(),
    );
  });
});
