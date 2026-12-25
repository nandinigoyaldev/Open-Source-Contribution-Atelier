import { Suspense, lazy } from "react";
import type { GlossaryEntry } from "../../lib/glossary";
import type { LessonBlockRegistry } from "./lessonBlocks";

export interface MarkdownRendererProps {
  content: string;
  /** For testing purposes, allows overriding the glossary loading function. */
  loadGlossaryFn?: () => Promise<GlossaryEntry[]>;
  glossarySearchQuery?: string;
  /** Block handlers to use instead of the shared `lessonBlockRegistry` (for tests and previews). */
  registry?: LessonBlockRegistry;
  /** Use `"comment"` for user-submitted comments to enforce strict DOMPurify + block rules. */
  variant?: "curriculum" | "comment";
}

const LazyMarkdownRenderer = lazy(() =>
  import("./MarkdownRendererImpl").then((module) => ({
    default: module.MarkdownRenderer,
  })),
);

export function MarkdownSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading content"
      className="space-y-3 animate-pulse py-2"
    >
      <div className="h-6 w-2/5 rounded bg-gray-200 dark:bg-gray-800" />
      <div className="h-4 w-full rounded bg-gray-200 dark:bg-gray-800" />
      <div className="h-4 w-11/12 rounded bg-gray-200 dark:bg-gray-800" />
      <div className="h-4 w-4/5 rounded bg-gray-200 dark:bg-gray-800" />
    </div>
  );
}

export function MarkdownRenderer(props: MarkdownRendererProps) {
  return (
    <Suspense fallback={<MarkdownSkeleton />}>
      <LazyMarkdownRenderer {...props} />
    </Suspense>
  );
}
