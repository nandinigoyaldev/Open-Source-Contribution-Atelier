import { useEffect, type RefObject } from "react";
import { fetchApi } from "../lib/api";
import { lessonSections } from "../lib/lessonSteps";

const HEARTBEAT_MS = 5 * 60 * 1000;
const MAX_STEPS = 100;

interface Options {
  slug: string | undefined;
  markdown: string;
  completed: boolean;
  containerRef: RefObject<HTMLElement | null>;
}

/**
 * Reports the furthest lesson section the learner has scrolled to. Only the
 * section number is sent, never anything typed into the lesson.
 */
export function useLessonStepTracking({
  slug,
  markdown,
  completed,
  containerRef,
}: Options) {
  useEffect(() => {
    if (!slug || !markdown) return;
    const { level, titles } = lessonSections(markdown);
    const stepCount = Math.min(titles.length, MAX_STEPS);
    let furthest = 0;
    let active = true;

    const report = () => {
      fetchApi("/learning-analytics/lesson-reach/", {
        method: "POST",
        body: JSON.stringify({
          lesson_slug: slug,
          step: furthest,
          step_count: stepCount,
          completed,
        }),
        suppressErrorToast: true,
      }).catch(() => {
        // Analytics must never get in the way of reading the lesson.
      });
    };

    const onScroll = () => {
      active = true;
      const headings =
        containerRef.current?.querySelectorAll(`h${level}`) ?? [];
      let reached = 0;
      headings.forEach((heading, index) => {
        const { top, height } = heading.getBoundingClientRect();
        // A heading with no height is not laid out, so it has not been seen.
        if (height > 0 && top < window.innerHeight * 0.75) reached = index + 1;
      });
      reached = Math.min(reached, stepCount - 1);
      if (reached > furthest) {
        furthest = reached;
        report();
      }
    };
    const onInput = () => {
      active = true;
    };

    report();
    // An idle tab stops counting as activity, so it can time out.
    const heartbeat = window.setInterval(() => {
      if (active && document.visibilityState === "visible") report();
      active = false;
    }, HEARTBEAT_MS);
    document.addEventListener("scroll", onScroll, true);
    document.addEventListener("keydown", onInput);
    document.addEventListener("pointerdown", onInput);

    return () => {
      window.clearInterval(heartbeat);
      document.removeEventListener("scroll", onScroll, true);
      document.removeEventListener("keydown", onInput);
      document.removeEventListener("pointerdown", onInput);
    };
  }, [slug, markdown, completed, containerRef]);
}
