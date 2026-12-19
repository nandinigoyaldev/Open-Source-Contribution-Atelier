import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { eventBus } from "../core/events";
import {
  getPendingQueueSummary,
  retryPendingActions,
  subscribePendingQueue,
} from "../lib/offlineQueueStatus";
import { openDB } from "../lib/offlineDB";
import { syncOfflineQueue } from "../lib/offlineQueue";

vi.mock("../lib/offlineDB", () => ({
  openDB: vi.fn(),
  SYNC_STORE: "sync-queue",
  QUIZ_SYNC_STORE: "pending_quiz_sync",
}));
vi.mock("../lib/offlineQueue", () => ({ syncOfflineQueue: vi.fn() }));

let actions: unknown[];
let quizzes: unknown[];
function database() {
  return {
    close: vi.fn(),
    transaction: () => ({
      objectStore: (name: string) => ({
        getAll: () => {
          const request = {
            result: name === "sync-queue" ? [...actions] : [...quizzes],
            onsuccess: null as (() => void) | null,
            onerror: null,
            error: null,
          };
          queueMicrotask(() => request.onsuccess?.());
          return request;
        },
      }),
    }),
  } as unknown as IDBDatabase;
}

describe("offline queue summary and retry", () => {
  beforeEach(() => {
    actions = [{ timestamp: 30 }, { timestamp: 10 }];
    quizzes = [{ queuedAt: 20 }];
    vi.mocked(openDB).mockImplementation(async () => database());
    vi.mocked(syncOfflineQueue).mockReset();
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(true);
  });
  afterEach(() => vi.restoreAllMocks());

  it("reads both persistent stores, including the oldest timestamp", async () => {
    expect(await getPendingQueueSummary()).toEqual({
      count: 3,
      oldest: 10,
      quizCount: 1,
    });
  });

  it("subscribes to changes and cleans up", () => {
    const changed = vi.fn();
    const unsubscribe = subscribePendingQueue(changed);
    eventBus.emit("offline-queue:changed");
    unsubscribe();
    eventBus.emit("offline-queue:changed");
    expect(changed).toHaveBeenCalledOnce();
  });

  it("reports partial failures and preserves remaining records", async () => {
    quizzes = [];
    vi.mocked(syncOfflineQueue).mockResolvedValue([
      { id: "a", lesson_slug: "a", status: "failed", retryable: true },
    ]);
    expect(await retryPendingActions()).toBe("failed");
    expect((await getPendingQueueSummary()).count).toBe(2);
  });

  it("reports unavailable when offline", async () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    expect(await retryPendingActions()).toBe("unavailable");
    expect(syncOfflineQueue).not.toHaveBeenCalled();
  });

  it("reports an unavailable quiz worker without deleting queued records", async () => {
    vi.stubGlobal("navigator", { onLine: true });
    vi.mocked(syncOfflineQueue).mockResolvedValue([]);
    expect(await retryPendingActions()).toBe("unavailable");
    expect((await getPendingQueueSummary()).count).toBe(3);
    vi.unstubAllGlobals();
  });

  it("shares an in-flight retry and reports success after draining", async () => {
    quizzes = [];
    let finish!: () => void;
    vi.mocked(syncOfflineQueue).mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = () => {
            actions = [];
            resolve([{ id: "a", lesson_slug: "a", status: "synced" }]);
          };
        }),
    );
    const first = retryPendingActions();
    const second = retryPendingActions();
    await vi.waitFor(() => expect(syncOfflineQueue).toHaveBeenCalledOnce());
    finish();
    expect(await Promise.all([first, second])).toEqual(["success", "success"]);
  });
});
