import { readFileSync } from "node:fs";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MarkdownRenderer } from "../components/ui/MarkdownRendererImpl";
import quizzes from "../../public/content/quizzes.json";

vi.mock("@tanstack/react-query", () => ({
  useQuery: ({ queryKey }: { queryKey: [string, keyof typeof quizzes] }) => ({
    data: quizzes[queryKey[1]],
  }),
}));
vi.mock("../hooks/useUserProgress", () => ({
  useUserProgress: () => ({ syncProgress: vi.fn() }),
}));
vi.mock("../hooks/useQuizDraft", () => ({
  useQuizDraft: () => ({
    getDraft: () => null,
    saveDraft: vi.fn(),
    clearDraft: vi.fn(),
  }),
}));

afterEach(cleanup);

it("lets learners choose minimal steps and get feedback on unsafe details", async () => {
  const lesson = readFileSync("public/content/module-3/issues.md", "utf8");
  render(<MarkdownRenderer content={lesson} loadGlossaryFn={async () => []} />);

  const [steps, privacy] = await screen.findAllByRole("radiogroup");
  const checks = screen.getAllByRole("button", { name: "Check Answer" });
  expect(checks[0]).toBeDisabled();
  fireEvent.click(within(steps).getByRole("radio", { name: /search for oak/ }));
  fireEvent.click(checks[0]);
  expect(
    screen.getByText(/The bug needs an active search/),
  ).toBeInTheDocument();

  fireEvent.click(
    within(privacy).getByRole("radio", { name: /session cookie/ }),
  );
  fireEvent.click(checks[1]);
  expect(
    screen.getByText(/leave out email addresses, cookies and tokens/),
  ).toBeInTheDocument();
});

it("uses the same answers in the API and offline quiz bank", () => {
  const online = JSON.parse(
    readFileSync("../backend/data/quizzes.json", "utf8"),
  );
  for (const id of ["quiz-minimal-steps", "quiz-safe-report"] as const) {
    expect(online[id]).toEqual(quizzes[id]);
  }
  const steps = quizzes["quiz-minimal-steps"];
  expect(steps.options[steps.answer]).toMatch(/search for oak/);
  const privacy = quizzes["quiz-safe-report"];
  expect(privacy.options[privacy.answer]).toMatch(/app and browser versions/);
});
