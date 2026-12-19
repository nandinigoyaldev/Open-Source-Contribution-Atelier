import { openDB, QUIZ_SYNC_STORE } from "../lib/offlineDB";
import { eventBus } from "../core/events";
import { getAccessToken } from "../lib/authToken";

export const QUIZ_SYNC_TAG = "sync-quiz-progress";
const QUIZ_ATTEMPTS_ENDPOINT = "/progress/quiz-attempts/";
export const PROGRESS_BULK_ENDPOINT = "/progress/me/bulk/";
export const MAX_BULK_PROGRESS_BATCH_SIZE = 50;

const API_BASE =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api";

export interface BulkProgressItem {
  lesson_slug: string;
  score?: number;
  completed?: boolean;
  client_timestamp?: number;
  expected_version?: number | null;
  idempotency_key?: string;
}

export type BulkProgressItemStatus =
  | "created"
  | "updated"
  | "duplicate"
  | "conflict"
  | "error";

export interface BulkProgressSnapshot {
  id: number;
  user: number;
  lesson: number;
  lesson_slug: string;
  completed: boolean;
  score: number;
  attempt_count: number;
  version: number;
  updated_at: string;
}

export interface BulkProgressItemResult {
  index: number;
  lesson_slug: string | null;
  status: BulkProgressItemStatus;
  ok: boolean;
  http_status: number;
  idempotency_key?: string | null;
  idempotency_replay?: boolean;
  progress?: BulkProgressSnapshot | null;
  code?: string;
  error?: string;
  errors?: Record<string, unknown>;
  current?: unknown;
}

export interface BulkProgressSummary {
  total: number;
  succeeded: number;
  created: number;
  updated: number;
  duplicate: number;
  failed: number;
  conflicts: number;
}

export interface BulkProgressResponse {
  results: BulkProgressItemResult[];
  summary: BulkProgressSummary;
}

export interface BulkProgressSyncOptions {
  token?: string | null;
  idempotencyKey?: string;
  batchSize?: number;
}

/**
 * Sync a batch of lesson progress updates in bounded chunks via
 * `POST /api/progress/me/bulk/`, returning per-item outcomes in input order.
 */
export async function syncProgressBatch(
  items: BulkProgressItem[],
  options: BulkProgressSyncOptions = {},
): Promise<BulkProgressResponse> {
  if (items.length === 0) {
    return {
      results: [],
      summary: {
        total: 0,
        succeeded: 0,
        created: 0,
        updated: 0,
        duplicate: 0,
        failed: 0,
        conflicts: 0,
      },
    };
  }

  const chunkSize = Math.max(
    1,
    Math.min(
      options.batchSize ?? MAX_BULK_PROGRESS_BATCH_SIZE,
      MAX_BULK_PROGRESS_BATCH_SIZE,
    ),
  );
  const token = options.token === undefined ? getAccessToken() : options.token;
  const allResults: BulkProgressItemResult[] = [];
  const totalChunks = Math.ceil(items.length / chunkSize);

  for (
    let offset = 0, chunkIdx = 0;
    offset < items.length;
    offset += chunkSize, chunkIdx++
  ) {
    const chunk = items.slice(offset, offset + chunkSize);
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    if (options.idempotencyKey) {
      headers["Idempotency-Key"] =
        totalChunks === 1
          ? options.idempotencyKey
          : `${options.idempotencyKey}:${chunkIdx}`;
    }

    const response = await fetch(`${API_BASE}${PROGRESS_BULK_ENDPOINT}`, {
      method: "POST",
      headers,
      body: JSON.stringify({ items: chunk }),
    });

    if (!response.ok) {
      throw new Error(
        `Bulk progress sync failed with status ${response.status}`,
      );
    }

    const data = (await response.json()) as BulkProgressResponse;
    for (const itemResult of data.results) {
      allResults.push({
        ...itemResult,
        index: offset + itemResult.index,
      });
    }
  }

  const counts = {
    created: 0,
    updated: 0,
    duplicate: 0,
    conflict: 0,
    error: 0,
  };
  for (const r of allResults) {
    counts[r.status] += 1;
  }

  return {
    results: allResults,
    summary: {
      total: allResults.length,
      succeeded: counts.created + counts.updated + counts.duplicate,
      created: counts.created,
      updated: counts.updated,
      duplicate: counts.duplicate,
      failed: counts.conflict + counts.error,
      conflicts: counts.conflict,
    },
  };
}

export interface QuizAttemptPayload {
  question_id: string;
  question_text: string;
  selected_answer: string;
  correct_answer: string;
  is_correct: boolean;
  nonce: string;
}

export interface PendingQuizSubmission {
  id: string;
  url: string;
  method: string;
  headers: Record<string, string>;
  body: string;
  question_id: string;
  queuedAt: number;
}

/**
 * Persist a quiz attempt that could not reach the backend (offline / network
 * failure) and schedule a Service Worker background sync to flush it once the
 * network is restored.
 *
 * Returns true when the submission was safely persisted for replay.
 */
export async function queueQuizSubmission(
  payload: QuizAttemptPayload,
): Promise<boolean> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  const token = getAccessToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const submission: PendingQuizSubmission = {
    id: `quiz-sync-${payload.question_id}-${Date.now()}`,
    url: `${API_BASE}${QUIZ_ATTEMPTS_ENDPOINT}`,
    method: "POST",
    headers,
    body: JSON.stringify(payload),
    question_id: payload.question_id,
    queuedAt: Date.now(),
  };

  try {
    const db = await openDB();
    const tx = db.transaction(QUIZ_SYNC_STORE, "readwrite");
    const store = tx.objectStore(QUIZ_SYNC_STORE);
    await new Promise<void>((resolve, reject) => {
      const req = store.put(submission);
      tx.oncomplete = () => resolve();
      req.onerror = () => reject(req.error);
      tx.onabort = () => reject(tx.error);
    });
    eventBus.emit("offline-queue:changed");
    console.log(
      `[OfflineQuizSync] Queued quiz attempt ${submission.id} in IndexedDB`,
    );
  } catch (err) {
    console.error("[OfflineQuizSync] Failed to persist quiz submission:", err);
    return false;
  }

  if ("serviceWorker" in navigator) {
    try {
      const reg = await navigator.serviceWorker.ready;
      const regWithSync = reg as ServiceWorkerRegistration & {
        sync?: { register: (tag: string) => Promise<void> };
      };
      if (regWithSync.sync) {
        await regWithSync.sync.register(QUIZ_SYNC_TAG);
        console.log(
          `[OfflineQuizSync] Registered background sync tag '${QUIZ_SYNC_TAG}'`,
        );
      }
      if (navigator.serviceWorker.controller) {
        navigator.serviceWorker.controller.postMessage({
          type: "TRIGGER_QUIZ_SYNC",
        });
      }
    } catch (err) {
      console.warn(
        "[OfflineQuizSync] Background sync registration failed/unsupported:",
        err,
      );
    }
  }

  return true;
}

/** Number of quiz submissions waiting in the offline queue. */
export async function getPendingQuizCount(): Promise<number> {
  try {
    const db = await openDB();
    const tx = db.transaction(QUIZ_SYNC_STORE, "readonly");
    const store = tx.objectStore(QUIZ_SYNC_STORE);
    return await new Promise<number>((resolve, reject) => {
      const req = store.count();
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  } catch (err) {
    console.error("[OfflineQuizSync] Failed to read pending quiz count:", err);
    return 0;
  }
}

if (typeof window !== "undefined" && "serviceWorker" in navigator) {
  navigator.serviceWorker.addEventListener("message", (event) => {
    const data = event.data;
    if (!data || typeof data.type !== "string") return;

    if (data.type === "QUIZ_SYNC_SUCCESS") {
      eventBus.emit("quiz-sync:success", {
        id: data.id,
        question_id: data.question_id,
      });
    } else if (data.type === "QUIZ_SYNC_FAILED") {
      eventBus.emit("quiz-sync:failed", {
        id: data.id,
        question_id: data.question_id,
        status: data.status,
      });
    }
  });
}
