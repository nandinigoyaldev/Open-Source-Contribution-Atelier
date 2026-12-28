import { useCallback, useEffect, useRef } from "react";
import { QueryClient, useQueryClient } from "@tanstack/react-query";
import { useNetworkStatus } from "../context/useNetworkStatus";
import { fetchLessonContent } from "../lib/lessons";

export const DEFAULT_PREFETCH_DELAY_MS = 120;
export const LESSON_CONTENT_STALE_TIME_MS = 5 * 60 * 1000;

export const lessonContentQueryKey = (slug: string) =>
  ["lessonContent", slug] as const;

// Tracks active in-flight prefetches by slug to guarantee zero duplicate
// requests under rapid hovering or concurrent link instances.
const inFlightPrefetches = new Map<string, Promise<void>>();

export function resetLessonPrefetchState() {
  inFlightPrefetches.clear();
}

export async function prefetchLessonContent(
  slug: string,
  queryClient: QueryClient,
  options?: { filePath?: string; isOnline?: boolean },
): Promise<void> {
  if (!slug) return;

  const online =
    options?.isOnline ??
    (typeof navigator !== "undefined" ? navigator.onLine !== false : true);
  if (!online) return;

  const queryKey = lessonContentQueryKey(slug);
  const existingState = queryClient.getQueryState(queryKey);
  if (
    existingState?.data !== undefined &&
    !existingState.isInvalidated &&
    Date.now() - (existingState.dataUpdatedAt || 0) < LESSON_CONTENT_STALE_TIME_MS
  ) {
    return;
  }

  const existingPromise = inFlightPrefetches.get(slug);
  if (existingPromise) {
    return existingPromise;
  }

  const targetPath = options?.filePath || `${slug}.md`;

  const promise = queryClient
    .prefetchQuery({
      queryKey,
      staleTime: LESSON_CONTENT_STALE_TIME_MS,
      queryFn: async () => {
        const content = await fetchLessonContent(targetPath);
        if (typeof caches !== "undefined" && content) {
          try {
            const cache = await caches.open("content-runtime-cache");
            await cache.put(
              `/content/${targetPath}`,
              new Response(content, {
                headers: { "Content-Type": "text/markdown; charset=utf-8" },
              }),
            );
          } catch {
            // Cache Storage unavailable; React Query cache still holds content.
          }
        }
        return content;
      },
    })
    .catch(() => {
      // Prefetch failures are non-fatal; LessonPage will handle normal fetch/fallback.
    })
    .finally(() => {
      inFlightPrefetches.delete(slug);
    });

  inFlightPrefetches.set(slug, promise);
  return promise;
}

export function useLessonPrefetch(delayMs: number = DEFAULT_PREFETCH_DELAY_MS) {
  const queryClient = useQueryClient();
  const { isOnline } = useNetworkStatus();
  const timersRef = useRef<Map<string, ReturnType<typeof setTimeout>>>(
    new Map(),
  );

  const cancelPrefetch = useCallback((slug: string) => {
    const timer = timersRef.current.get(slug);
    if (timer !== undefined) {
      clearTimeout(timer);
      timersRef.current.delete(slug);
    }
  }, []);

  const schedulePrefetch = useCallback(
    (slug: string, filePath?: string) => {
      if (!slug || !isOnline) return;

      // Skip scheduling if already cached in React Query
      const existingState = queryClient.getQueryState(
        lessonContentQueryKey(slug),
      );
      if (
        existingState?.data !== undefined &&
        !existingState.isInvalidated &&
        Date.now() - (existingState.dataUpdatedAt || 0) <
          LESSON_CONTENT_STALE_TIME_MS
      ) {
        return;
      }

      if (timersRef.current.has(slug) || inFlightPrefetches.has(slug)) {
        return;
      }

      const timer = setTimeout(() => {
        timersRef.current.delete(slug);
        void prefetchLessonContent(slug, queryClient, {
          filePath,
          isOnline,
        });
      }, delayMs);

      timersRef.current.set(slug, timer);
    },
    [delayMs, isOnline, queryClient],
  );

  const getPrefetchProps = useCallback(
    (slug: string, filePath?: string) => ({
      onMouseEnter: () => schedulePrefetch(slug, filePath),
      onFocus: () => schedulePrefetch(slug, filePath),
      onMouseLeave: () => cancelPrefetch(slug),
      onBlur: () => cancelPrefetch(slug),
    }),
    [cancelPrefetch, schedulePrefetch],
  );

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers.values()) {
        clearTimeout(timer);
      }
      timers.clear();
    };
  }, []);

  return {
    schedulePrefetch,
    cancelPrefetch,
    getPrefetchProps,
  };
}
