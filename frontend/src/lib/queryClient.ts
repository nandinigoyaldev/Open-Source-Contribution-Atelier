import { QueryClient } from "@tanstack/react-query";
import { eventBus } from "../core/events";
import { calculateBackoffDelay } from "./api";
import { wereRetriesHandled } from "./apiErrors";

const MAX_QUERY_RETRIES = 3;

/**
 * Retry rule for queries (reads). Mutations are never retried: React Query
 * leaves them at 0 unless a mutation asks for more.
 */
export function shouldRetryQuery(
  failureCount: number,
  error: unknown,
): boolean {
  // fetchApi has already retried this request with backoff and jitter.
  if (wereRetriesHandled(error)) return false;

  // A 4xx answer will not change by asking again.
  const status = (error as { status?: unknown } | null)?.status;
  if (typeof status === "number" && status >= 400 && status < 500) return false;

  if (error instanceof Error) {
    const message = error.message.toLowerCase();
    if (
      message.includes("unauthorized") ||
      message.includes("forbidden") ||
      message.includes("not found")
    ) {
      return false;
    }
  }

  return failureCount < MAX_QUERY_RETRIES;
}

/** Capped exponential backoff with jitter: at most 1s, 2s, then 4s. */
export function queryRetryDelay(failureCount: number): number {
  return calculateBackoffDelay(failureCount + 1, 1_000, 10_000);
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 5, // 5 min — data is "fresh" for this long
      gcTime: 1000 * 60 * 30, // 30 min — keep cached data in memory
      retry: shouldRetryQuery,
      retryDelay: queryRetryDelay,
      refetchOnWindowFocus: false, // Avoid slow HF round-trips on tab switch
      networkMode: "offlineFirst", // Serve cache instantly, revalidate in background
    },
  },
});

// Listen for offline queue background syncs to update the UI
eventBus.on("sync:success", (payload?: { kind?: string }) => {
  queryClient.invalidateQueries({
    queryKey: payload?.kind === "bookmark" ? ["bookmarks"] : ["userProgress"],
  });
});
