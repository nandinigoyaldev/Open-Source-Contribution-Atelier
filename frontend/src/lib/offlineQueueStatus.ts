import { eventBus } from "../core/events";
import { openDB, QUIZ_SYNC_STORE, SYNC_STORE } from "./offlineDB";
import { syncOfflineQueue } from "./offlineQueue";

export interface PendingQueueSummary {
  count: number;
  oldest: number | null;
  quizCount: number;
}

export async function getPendingQueueSummary(): Promise<PendingQueueSummary> {
  const db = await openDB();
  try {
    const tx = db.transaction([SYNC_STORE, QUIZ_SYNC_STORE], "readonly");
    const read = (store: string) =>
      new Promise<Record<string, unknown>[]>((resolve, reject) => {
        const request = tx.objectStore(store).getAll();
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    const [actions, quizzes] = await Promise.all([
      read(SYNC_STORE),
      read(QUIZ_SYNC_STORE),
    ]);
    const times = [
      ...actions.map((a) => a.timestamp),
      ...quizzes.map((q) => q.queuedAt),
    ].filter(
      (time): time is number =>
        typeof time === "number" && Number.isFinite(time),
    );
    return {
      count: actions.length + quizzes.length,
      oldest: times.length
        ? times.reduce((oldest, time) => Math.min(oldest, time))
        : null,
      quizCount: quizzes.length,
    };
  } finally {
    db.close();
  }
}

export function subscribePendingQueue(callback: () => void): () => void {
  eventBus.on("offline-queue:changed", callback);
  const onStorage = (event: StorageEvent) => {
    if (event.key === "atelier_pending_sync") callback();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    eventBus.off("offline-queue:changed", callback);
    window.removeEventListener("storage", onStorage);
  };
}

type RetryOutcome = "success" | "failed" | "unavailable";
let retryInFlight: Promise<RetryOutcome> | null = null;

function retryQuizQueue(): Promise<"success" | "failed" | "unavailable"> {
  const worker = navigator.serviceWorker?.controller;
  if (!worker || typeof MessageChannel === "undefined")
    return Promise.resolve("unavailable");
  return new Promise((resolve) => {
    const channel = new MessageChannel();
    const timer = window.setTimeout(() => finish("unavailable"), 15000);
    const finish = (result: RetryOutcome) => {
      window.clearTimeout(timer);
      channel.port1.close();
      resolve(result);
    };
    channel.port1.onmessage = (event) =>
      finish(event.data?.failed ? "failed" : "success");
    try {
      worker.postMessage({ type: "TRIGGER_QUIZ_SYNC", preserveFailed: true }, [
        channel.port2,
      ]);
    } catch {
      finish("unavailable");
    }
  });
}

export function retryPendingActions(): Promise<RetryOutcome> {
  if (!navigator.onLine) return Promise.resolve("unavailable");
  if (!retryInFlight) {
    retryInFlight = (async () => {
      try {
        const before = await getPendingQueueSummary();
        if (!before.count) return "success";
        const [results, quizResult] = await Promise.all([
          syncOfflineQueue({ preserveFailed: true }),
          before.quizCount
            ? retryQuizQueue()
            : Promise.resolve("success" as const),
        ]);
        const after = await getPendingQueueSummary();
        if (
          results.some(
            (result) =>
              result.status === "failed" || result.status === "conflict",
          ) ||
          quizResult === "failed"
        )
          return "failed";
        if (quizResult === "unavailable" || after.count > 0)
          return "unavailable";
        return "success";
      } catch {
        return "unavailable";
      }
    })().finally(() => {
      retryInFlight = null;
    });
  }
  return retryInFlight;
}
