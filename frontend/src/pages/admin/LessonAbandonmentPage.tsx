import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchApi } from "../../lib/api";
import {
  flattenCurriculumLessons,
  loadCurriculumCached,
} from "../../lib/curriculum";
import { lessonStepTitles } from "../../lib/lessonSteps";

interface AbandonmentSummary {
  min_group_size: number;
  inactivity_timeout_minutes: number;
  enough_data: boolean;
  learners: number | null;
  steps: { step: number; stopped: number | null; hidden: boolean }[];
}

interface DatabaseLesson {
  slug: string;
  title: string;
  content: string;
}

/** Lessons stored in the database, following the list's cursor to the end. */
async function loadDatabaseLessons() {
  const found: DatabaseLesson[] = [];
  let query = "";
  do {
    const page = await fetchApi<{
      results: DatabaseLesson[];
      next: string | null;
    }>(`/content/published-lessons/${query}`);
    found.push(...page.results);
    query = page.next ? new URL(page.next, window.location.origin).search : "";
  } while (query);
  return found;
}

export default function LessonAbandonmentPage() {
  const [slug, setSlug] = useState("");

  const curriculum = useQuery({
    queryKey: ["lesson_abandonment", "curriculum"],
    queryFn: loadCurriculumCached,
  });
  const database = useQuery({
    queryKey: ["lesson_abandonment", "database_lessons"],
    queryFn: loadDatabaseLessons,
  });
  const fileLessons = curriculum.data
    ? flattenCurriculumLessons(curriculum.data)
    : [];
  const databaseOnly = (database.data ?? []).filter(
    (item) => !fileLessons.some((file) => file.slug === item.slug),
  );
  const lessons = [...fileLessons, ...databaseOnly];
  const lesson = fileLessons.find((item) => item.slug === slug);
  const stored = databaseOnly.find((item) => item.slug === slug);

  const summary = useQuery<AbandonmentSummary>({
    queryKey: ["lesson_abandonment", slug],
    queryFn: () =>
      fetchApi(`/learning-analytics/lesson-abandonment/${slug}/`, {
        suppressErrorToast: true,
      }),
    enabled: Boolean(slug),
  });

  // Section names come from the lesson text; the server only stores numbers.
  const fileTitles = useQuery({
    queryKey: ["lesson_abandonment", "titles", lesson?.filePath],
    queryFn: async () => {
      const response = await fetch(`/content/${lesson?.filePath}`);
      if (!response.ok) throw new Error("Lesson file unavailable");
      return lessonStepTitles(await response.text());
    },
    enabled: Boolean(lesson?.filePath),
  });

  const titles = stored ? lessonStepTitles(stored.content) : fileTitles.data;
  const data = summary.data;
  const titlesMatch = titles?.length === data?.steps.length;

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 p-4">
      <header>
        <h1 className="text-2xl font-black">Where learners leave lessons</h1>
        <p className="text-sm font-bold text-muted">
          Anonymous totals for curriculum authors. Text typed into exercises is
          not collected.
        </p>
      </header>

      <label className="block font-black">
        Lesson
        <select
          className="mt-1 block w-full rounded-xl border-2 border-black bg-transparent p-2"
          value={slug}
          onChange={(event) => setSlug(event.target.value)}
        >
          <option value="">Choose a lesson</option>
          {lessons.map((item) => (
            <option key={item.slug} value={item.slug}>
              {item.title}
            </option>
          ))}
        </select>
      </label>

      {(curriculum.isError || database.isError) && (
        <p role="alert">Some lessons could not be loaded into the list.</p>
      )}
      {!slug && <p>Choose a lesson to see its report.</p>}
      {slug && summary.isLoading && <p role="status">Loading report…</p>}
      {summary.isError && (
        <p role="alert">
          The report could not be loaded. Only staff accounts can view it.
        </p>
      )}
      {data && !data.enough_data && (
        <p>
          Not enough data yet. A report appears once at least{" "}
          {data.min_group_size} learners have opened this lesson.
        </p>
      )}
      {data?.enough_data && (
        <section className="space-y-2">
          <p className="font-bold">
            {data.learners} learners. A learner counts as having left after{" "}
            {data.inactivity_timeout_minutes} minutes without activity in an
            unfinished lesson.
          </p>
          <table className="w-full text-left">
            <thead>
              <tr>
                <th scope="col">Section reached</th>
                <th scope="col">Learners who left there</th>
              </tr>
            </thead>
            <tbody>
              {data.steps.map(({ step, stopped, hidden }) => (
                <tr key={step} className="border-t">
                  <th scope="row">
                    {titlesMatch ? titles?.[step] : `Section ${step + 1}`}
                  </th>
                  <td>
                    {hidden ? `Fewer than ${data.min_group_size}` : stopped}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
