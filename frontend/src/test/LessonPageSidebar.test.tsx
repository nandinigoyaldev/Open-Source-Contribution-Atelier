import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { LessonPage } from "../pages/LessonPage";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import * as useUserProgressModule from "../hooks/useUserProgress";
import * as lessonsModule from "../lib/lessons";
import * as curriculumModule from "../lib/curriculum";

// Mock TextToSpeechControls and GitGraph so they don't break
vi.mock("../components/ui/TextToSpeechControls", () => ({
  TextToSpeechControls: () => <div data-testid="tts" />,
}));
vi.mock("../components/ui/GitGraph", () => ({
  GitGraph: () => <div data-testid="git-graph" />,
}));
vi.mock("../features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: 1, username: "testuser" },
    isAuthenticated: true,
  }),
}));
vi.mock("../features/ui/ToastContext", () => ({
  useToast: () => ({ addToast: vi.fn() }),
}));

vi.mock("../features/notifications/NotificationContext", () => ({
  useNotifications: () => ({
    triggerConfetti: vi.fn(),
    notifications: [],
    unreadCount: 0,
  }),
}));

// Mock Monaco editor and its CSS imports
vi.mock("@monaco-editor/react", () => ({
  __esModule: true,
  default: () => <div data-testid="monaco-editor" />,
  useMonaco: () => null,
}));

// Mock InteractiveDebugger to avoid Monaco dependency
vi.mock("../components/ui/InteractiveDebugger", () => ({
  InteractiveDebugger: () => <div data-testid="interactive-debugger" />,
}));

// Mock CollabPythonSandbox and JSSandbox to avoid heavy deps
vi.mock("../components/ui/CollabPythonSandbox", () => ({
  CollabPythonSandbox: () => <div data-testid="collab-python-sandbox" />,
}));
vi.mock("../components/ui/JSSandbox", () => ({
  JSSandbox: () => <div data-testid="js-sandbox" />,
}));
vi.mock("../components/ui/PythonSandbox", () => ({
  PythonSandbox: () => <div data-testid="python-sandbox" />,
}));
vi.mock("../components/ui/RichTextEditor", () => ({
  RichTextEditor: () => <div data-testid="rich-text-editor" />,
}));
vi.mock("../components/ui/NotePanel", () => ({
  NotePanel: () => <div data-testid="note-panel" />,
}));

const KEY = "atelier:lesson-sidebar-collapsed";

// Provide our own mock data
const sidebarLesson = {
  id: 0,
  slug: "test-lesson-sidebar",
  title: "Sidebar Test Lesson",
  category: "test",
  difficulty: "beginner",
  description: "Testing the lesson sidebar collapsed state",
  explanation: "Some content",
  expected: 'git commit -m "fix"',
  hint: "Use git commit",
  estimatedMinutes: 15,
  learningObjectives: [],
  tips: [],
  order: 0,
  points: 40,
  exercises: [],
  quizzes: [],
} satisfies lessonsModule.Lesson & { points: number };

function renderWithProviders(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/lessons/test-lesson-sidebar"]}>
        <Routes>
          <Route path="/lessons/:slug" element={ui} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("LessonPage sidebar collapsed state", () => {
  const mockSyncProgress = vi.fn();

  beforeEach(() => {
    cleanup();
    vi.clearAllMocks();
    window.localStorage.clear();
    // The LessonPage and Testing Library waits use browser timers.
    // eslint-disable-next-line no-restricted-syntax -- wait for async page rendering
    vi.useRealTimers();

    vi.spyOn(useUserProgressModule, "useUserProgress").mockReturnValue({
      syncProgress: mockSyncProgress,
      isLessonCompleted: () => false,
      isLoading: false,
    } as any);

    vi.spyOn(curriculumModule, "loadCurriculumCached").mockResolvedValue({
      modules: [
        {
          id: "test",
          title: "Test module",
          lessons: [sidebarLesson],
        },
      ],
    });

    vi.spyOn(lessonsModule, "fetchLessonsApiResult").mockResolvedValue({
      lessons: [sidebarLesson],
      fromApi: true,
    });
    vi.spyOn(lessonsModule, "fetchLessonContent").mockResolvedValue(
      "Mock markdown",
    );
  });

  afterEach(cleanup);

  it("applies the stored collapsed preference on load", async () => {
    window.localStorage.setItem(KEY, "true");
    renderWithProviders(<LessonPage />);

    // The stored choice is applied before first paint: the toggle
    // already offers to expand, and the rail keeps the lesson
    // reachable by its title.
    expect(
      await screen.findByRole("button", { name: "Expand sidebar" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Sidebar Test Lesson" }),
    ).toBeInTheDocument();
  });

  it("stores the collapsed choice when toggled and keeps it across remounts", async () => {
    const first = renderWithProviders(<LessonPage />);
    const toggle = await screen.findByRole("button", {
      name: "Collapse sidebar",
    });
    expect(window.localStorage.getItem(KEY)).toBe("false");

    fireEvent.click(toggle);
    expect(window.localStorage.getItem(KEY)).toBe("true");
    expect(
      screen.getByRole("button", { name: "Expand sidebar" }),
    ).toBeInTheDocument();
    first.unmount();

    // A fresh mount (navigation / reload) restores the stored choice.
    renderWithProviders(<LessonPage />);
    expect(
      await screen.findByRole("button", { name: "Expand sidebar" }),
    ).toBeInTheDocument();
    expect(window.localStorage.getItem(KEY)).toBe("true");
  });
});
