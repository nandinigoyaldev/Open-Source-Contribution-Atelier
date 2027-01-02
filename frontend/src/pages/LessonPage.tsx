import React, {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, Link } from "react-router-dom";
import {
  ChevronLeft,
  ChevronRight,
  BookOpen,
  CheckCircle2,
  Lock,
  Bookmark,
  AlertTriangle,
  History,
  ArrowRight,
  WifiOff,
  HardDrive,
  Flag,
  Keyboard,
} from "lucide-react";
import { toast } from "react-hot-toast";
import { ProgressAnnouncer } from "../components/ui/ProgressAnnouncer";
import { BookmarkAnnouncer } from "../components/ui/BookmarkAnnouncer";

import SkeletonLesson from "../components/ui/skeletons/SkeletonLesson";
import { useUserProgress } from "../hooks/useUserProgress";
import { useTerminalAutocomplete } from "../hooks/useTerminalAutocomplete";
import { ShellState } from "../hooks/useGitShell";
import { useBookmarks } from "../hooks/useBookmarks";
import { useQuizDraft } from "../hooks/useQuizDraft";
import { useCustomShortcuts } from "../features/shortcuts/useCustomShortcuts";
import { isTypingTarget } from "../lib/accessibility";
import { useUnsavedChanges } from "../hooks/useUnsavedChanges";
import { UnsavedChangesDialog } from "../components/ui/UnsavedChangesDialog";
import { useNotifications } from "../features/notifications/NotificationContext";
import { useOfflineLesson } from "../hooks/useOfflineLesson";
import { useLessonStepTracking } from "../hooks/useLessonStepTracking";
import { useOfflineReadyLessons } from "../hooks/useOfflineReadyLessons";
import { useNetworkStatus } from "../context/useNetworkStatus";
import { fetchApi } from "../lib/api";
import { eventBus } from "../core/events";
import { queueQuizSubmission } from "../services/offlineSync";
import { Lesson, fetchLessonsApiResult } from "../lib/lessons";
import { findCurriculumLesson, loadCurriculumCached } from "../lib/curriculum";
import {
  buildDriftReport,
  type CurriculumDriftReport,
} from "../lib/curriculumSlugDrift";
import { RecentlyViewedLessonsWidget } from "../components/ui/RecentlyViewedLessonsWidget";
import { AvailableOfflineBadge } from "../components/ui/AvailableOfflineBadge";
import { OfflineStatusBadge } from "../components/ui/OfflineStatusBadge";
import { OfflineBanner } from "../components/ui/OfflineBanner";
import { CurriculumDriftBanner } from "../components/ui/CurriculumDriftBanner";
import { AITutorFloatingPanel } from "../components/ui/AITutorPanel";
import { Breadcrumb, type BreadcrumbItem } from "../components/ui/Breadcrumb";

const SESSION_KEY_RECENT = "recentlyViewedLessonsV1";
const ZEN_MODE_STORAGE_KEY = "atelier:lesson-zen-mode";
const SIDEBAR_COLLAPSED_STORAGE_KEY = "atelier:lesson-sidebar-collapsed";

const MAX_RECENT_ITEMS = 3;

function safeParseRecentlyViewedLessons(
  raw: string | null,
): { slug: string; title: string }[] {
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (x) =>
          x &&
          typeof x === "object" &&
          typeof (x as any).slug === "string" &&
          typeof (x as any).title === "string",
      )
      .map((x) => ({ slug: (x as any).slug, title: (x as any).title }))
      .slice(0, MAX_RECENT_ITEMS);
  } catch {
    return [];
  }
}

const RichTextEditor = React.lazy(() =>
  import("../components/ui/RichTextEditor").then((mod) => ({
    default: mod.RichTextEditor,
  })),
);

const MarkdownRenderer = React.lazy(() =>
  import("../components/ui/MarkdownRenderer").then((module) => ({
    default: module.MarkdownRenderer,
  })),
);

const VirtualizedMarkdownRenderer = React.lazy(() =>
  import("../components/ui/VirtualizedMarkdownRenderer").then((module) => ({
    default: module.VirtualizedMarkdownRenderer,
  })),
);
import { LessonHistoryModal } from "../components/LessonHistoryModal";
import { GitGraph } from "../components/ui/GitGraph";
import { NotePanel } from "../components/ui/NotePanel";
import { CommitMessageCoach } from "../components/ui/CommitMessageCoach";
import { ContextualGitCheatSheet } from "../components/ui/ContextualGitCheatSheet";
import { moduleIdFromFilePath } from "../lib/contextualGitCheatSheet";
import { LessonFeedbackWidget } from "../components/ui/LessonFeedbackWidget";
import { PythonSandbox } from "../components/ui/PythonSandbox";
const CollabPythonSandbox = React.lazy(() =>
  import("../components/ui/CollabPythonSandbox").then((mod) => ({
    default: mod.CollabPythonSandbox,
  })),
);
import { JSSandbox } from "../components/ui/JSSandbox";
const InteractiveDebugger = React.lazy(() =>
  import("../components/ui/InteractiveDebugger").then((mod) => ({
    default: mod.InteractiveDebugger,
  })),
);
import { TextToSpeechControls } from "../components/ui/TextToSpeechControls";
import { LessonTopBar } from "../components/LessonTopBar";
import { LessonEstimateBadge } from "../components/LessonEstimateBadge";
import { countCodingChallenges, countMarkdownWords } from "../lib/readingTime";
import { ReadingProgressTracker } from "../components/ui/ReadingProgressTracker";
import { NotesWidget } from "../components/ui/NotesWidget";
import { lessonPluginRegistry } from "../plugins/LessonPluginRegistry";
import { ResponsiveSidebar } from "../components/layout/ResponsiveSidebar";

import {
  createInitialRepo,
  parseGitCommand,
  RepoState,
} from "../lib/gitSimulator";

function normalizeCommand(value: string) {
  return value.trim().replace(/\s+/g, " ").toLowerCase();
}

/** Match the bounds used by the backend curriculum importer. */
function validCompletionMinutes(value: unknown): number | undefined {
  return typeof value === "number" &&
    Number.isInteger(value) &&
    value >= 1 &&
    value <= 120
    ? value
    : undefined;
}

export function LessonPage() {
  const { slug } = useParams<{ slug: string }>();
  const navigate = useNavigate();
  const { isLessonCompleted, syncProgress, announcement } = useUserProgress();
  const {
    isBookmarked,
    toggleBookmark,
    announcement: bookmarkAnnouncement,
    isPendingSlug,
  } = useBookmarks();
  const { triggerConfetti } = useNotifications();
  const queryClient = useQueryClient();

  const [lesson, setLesson] = useState<Lesson | undefined>(undefined);
  const [lessonsList, setLessonsList] = useState<Lesson[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [driftReport, setDriftReport] = useState<CurriculumDriftReport | null>(
    null,
  );
  const { isOnline } = useNetworkStatus();
  const { labels, matches } = useCustomShortcuts();

  // Curriculum modules list for sidebar
  const [modules, setModules] = useState<
    {
      id: string;
      title: string;
      sandbox?: boolean;
      lessons: {
        slug: string;
        title: string;
        difficulty?: string;
        estimatedMinutes?: number;
        filePath?: string;
      }[];
    }[]
  >([]);
  const completionMinutes = useMemo(
    () =>
      validCompletionMinutes(
        findCurriculumLesson({ modules }, slug)?.lesson.estimatedMinutes,
      ),
    [modules, slug],
  );
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);

  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(() => {
    try {
      return window.localStorage.getItem(SIDEBAR_COLLAPSED_STORAGE_KEY) === "true";
    } catch {
      return false;
    }
  });
  const [isZenMode, setIsZenMode] = useState(() => {
    try {
      return window.localStorage.getItem(ZEN_MODE_STORAGE_KEY) === "true";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    try {
      window.localStorage.setItem(
        SIDEBAR_COLLAPSED_STORAGE_KEY,
        String(isSidebarCollapsed),
      );
    } catch {
      // The sidebar remains usable when browser storage is unavailable.
    }
  }, [isSidebarCollapsed]);

  useEffect(() => {
    try {
      window.localStorage.setItem(ZEN_MODE_STORAGE_KEY, String(isZenMode));
    } catch {
      // Zen Mode remains usable when browser storage is unavailable.
    }
  }, [isZenMode]);

  // 1. Intercept Escape key to cleanly exit Zen reading mode
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" || event.key === "Esc") {
        setIsZenMode(false);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const curriculumLessonRefs = useMemo(
    () =>
      modules.flatMap((mod) =>
        mod.lessons.map((les) => ({
          slug: les.slug,
          filePath: les.filePath,
        })),
      ),
    [modules],
  );
  const breadcrumbItems: BreadcrumbItem[] = useMemo(() => {
    if (!lesson) return [];
    const activeModule = modules.find((mod) =>
      mod.lessons.some((les) => les.slug === lesson.slug),
    );

    const items: BreadcrumbItem[] = [
      { label: "Dashboard", href: "/dashboard" },
      { label: "Pathway", href: "/pathway" },
    ];

    if (activeModule) {
      items.push({
        label: activeModule.title,
        href: `/module/${activeModule.id}`,
      });
    }

    items.push({ label: lesson.title, isCurrent: true });
    return items;
  }, [lesson, modules]);

  const { isOfflineReady, refresh: refreshOfflineReady } =
    useOfflineReadyLessons(curriculumLessonRefs);

  const {
    markdown: markdownContent,
    source: contentSource,
    isLoading: contentLoading,
    refresh: refreshLessonContent,
    isCached,
  } = useOfflineLesson(lesson);

  const articleRef = useRef<HTMLElement>(null);
  useLessonStepTracking({
    // Waiting for the load avoids pairing a new slug with the old content.
    slug: contentLoading || lesson?.slug !== slug ? undefined : slug,
    markdown: markdownContent,
    completed: Boolean(slug && isLessonCompleted(slug)),
    containerRef: articleRef,
  });

  // After a lesson is cached (IDB), refresh list badges
  useEffect(() => {
    if (isCached) refreshOfflineReady();
  }, [isCached, lesson?.slug, refreshOfflineReady]);

  const sidebarRef = useRef<HTMLElement>(null);

  const closeSidebar = useCallback(() => setIsSidebarOpen(false), []);

  // Close sidebar on click-outside (mobile drawer)
  useEffect(() => {
    if (!isSidebarOpen) return;

    const handleClickOutside = (e: MouseEvent) => {
      if (
        sidebarRef.current &&
        !sidebarRef.current.contains(e.target as Node)
      ) {
        closeSidebar();
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [isSidebarOpen, closeSidebar]);

  // Command-based exercises
  const [isExecuting, setIsExecuting] = useState(false);
  const [input, setInput] = useState("");
  const [feedback, setFeedback] = useState<string>("");
  const [showHint, setShowHint] = useState(false);
  const [showHistory, setShowHistory] = useState(false);

  const dummyShellState = useMemo(
    () => ({ cwd: ["/"], fs: {} }) as unknown as ShellState,
    [],
  );
  const { suggestions, commonCompletionPrefix } = useTerminalAutocomplete(
    input,
    dummyShellState,
  );
  const [showConfetti, setShowConfetti] = useState(false);

  // For Interactive Terminal Lessons
  const [terminalOutput, setTerminalOutput] = useState("");
  const [repoState, setRepoState] = useState<RepoState>(createInitialRepo());
  const [conflictContent, setConflictContent] = useState<string>("");

  // Quiz-based exercises
  const [currentQuizIndex, setCurrentQuizIndex] = useState(0);
  const [selectedOption, setSelectedOption] = useState<number | null>(null);
  const [quizFeedback, setQuizFeedback] = useState<
    "correct" | "incorrect" | "timeout" | null
  >(null);
  // NEW: Cryptographic Nonce State
  const [quizNonce, setQuizNonce] = useState<string | null>(null);
  const [timeLeft, setTimeLeft] = useState<number | null>(null);

  // Quiz draft persistence
  const quizDraft = useQuizDraft(lesson?.slug);
  const [hasRestoredDraft, setHasRestoredDraft] = useState(false);

  // Warn before leaving with an unsubmitted command or an unsaved conflict edit
  const hasUnsavedWork =
    input.trim() !== "" ||
    (repoState.conflicts.length > 0 &&
      conflictContent !== (lesson?.conflictScenario?.fileContent || ""));
  const unsavedGuard = useUnsavedChanges({
    isDirty: hasUnsavedWork,
    message:
      "You have unsaved work in this lesson. Discard it and leave the page?",
    interceptLinks: true,
  });
  const { guardedNavigate } = unsavedGuard;

  // Help Request panel
  const [isHelpPanelOpen, setIsHelpPanelOpen] = useState(false);
  const [helpMessage, setHelpMessage] = useState("");
  const [helpSuccessMessage, setHelpSuccessMessage] = useState("");
  const MAX_HELP_CHARS = 500;

  const wordCount = useMemo(
    () => countMarkdownWords(markdownContent),
    [markdownContent],
  );
  const challengeCount = useMemo(() => countCodingChallenges(lesson), [lesson]);

  // Note Panel
  const [isNotePanelOpen, setIsNotePanelOpen] = useState(false);
  const [isCommitCoachOpen, setIsCommitCoachOpen] = useState(false);

  // Reading progress scroll ref
  const mainContentRef = useRef<HTMLDivElement>(null);
  const [scrollProgress, setScrollProgress] = useState(0);
  const [showBackToTop, setShowBackToTop] = useState(false);
  const helpRequestMutation = useMutation({
    mutationFn: (message: string) => {
      if (!lesson) {
        throw new Error("No lesson context available");
      }
      return fetchApi("/progress/help-requests/", {
        method: "POST",
        body: JSON.stringify({
          lesson_slug: lesson.slug,
          message,
        }),
      });
    },
    onSuccess: () => {
      setHelpSuccessMessage("Help request sent. A mentor will review it soon.");
      setHelpMessage("");
      queryClient.invalidateQueries({ queryKey: ["communityStats"] });
    },
  });

  const quizAttemptMutation = useMutation({
    mutationFn: (payload: {
      question_id: string;
      question_text: string;
      selected_answer: string;
      correct_answer: string;
      is_correct: boolean;
      nonce: string; // NEW: Added nonce to payload
    }) => {
      return fetchApi("/progress/quiz-attempts/", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    onError: (err: any, variables) => {
      // NEW: Intercept 403 Forbidden errors triggered by Replay Attacks
      if (err?.status === 403 || err?.message?.includes("403")) {
        alert(
          "Security Error: Replay attack detected or session expired. Please refresh.",
        );
        console.error("Failed to submit quiz attempt:", err);
        return;
      }

      const isNetworkFailure =
        !navigator.onLine ||
        err instanceof TypeError ||
        err?.name === "TypeError" ||
        err?.name === "AbortError";

      if (isNetworkFailure && variables) {
        queueQuizSubmission(variables).then((queued) => {
          if (queued) {
            toast.success(
              "You're offline — your answer was saved and will sync automatically.",
              { icon: "📴" },
            );
          }
        });
        console.warn(
          "Quiz attempt queued for background sync:",
          variables.question_id,
        );
        return;
      }

      console.error("Failed to submit quiz attempt:", err);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["userProgress"] });
    },
  });

  useEffect(() => {
    const onQuizSyncSuccess = () => {
      queryClient.invalidateQueries({ queryKey: ["userProgress"] });
      toast.success("Offline quiz answers synced.");
    };
    eventBus.on("quiz-sync:success", onQuizSyncSuccess);
    return () => {
      eventBus.off("quiz-sync:success", onQuizSyncSuccess);
    };
  }, [queryClient]);

  // 1. Fetch modules catalog & lessons
  useEffect(() => {
    setIsLoading(true);
    setError(null);

    const curriculumPromise = loadCurriculumCached().catch((err) => {
      console.warn("[LessonPage] Failed to load curriculum.json:", err);
      return null;
    });

    const lessonsPromise = fetchLessonsApiResult();

    Promise.all([curriculumPromise, lessonsPromise])
      .then(([curriculumJson, lessonsResult]) => {
        const lessonsData = lessonsResult.lessons;
        setLessonsList(lessonsData);
        setDriftReport(
          buildDriftReport({
            curriculum: curriculumJson,
            apiLessons: lessonsData,
            apiAvailable: lessonsResult.fromApi,
          }),
        );

        if (curriculumJson && curriculumJson.modules) {
          setModules(curriculumJson.modules);
        }

        let found = lessonsData.find((l) => l.slug === slug);

        const entry = !found
          ? findCurriculumLesson(curriculumJson, slug)
          : undefined;
        if (entry) {
          const { lesson: curriculumLesson, module: mod, index } = entry;
          found = {
            id: 0,
            slug: curriculumLesson.slug,
            title: curriculumLesson.title,
            description: curriculumLesson.description || "",
            explanation: "",
            expected: curriculumLesson.expected || "",
            hint: curriculumLesson.hint || "Read the lesson content carefully.",
            difficulty: curriculumLesson.difficulty || "beginner",
            points: curriculumLesson.points || 15,
            estimatedMinutes:
              validCompletionMinutes(curriculumLesson.estimatedMinutes) ?? 10,
            learningObjectives: [],
            tips: [],
            exercises: [],
            quizzes: curriculumLesson.quizzes || [],
            filePath: curriculumLesson.filePath,
            category: mod.id || "general",
            order: index,
          } as Lesson;
        }

        if (!found) {
          setError("Lesson not found. Please check the lesson URL.");
          setIsLoading(false);
          return;
        }

        setLesson(found);
      })
      .catch((err) => {
        console.error("[LessonPage] Unexpected error loading lesson:", err);
        setError(
          err?.message ||
            "Failed to load lesson. Please check your connection and try again.",
        );
      })
      .finally(() => {
        setIsLoading(false);
      });
  }, [slug, navigate]);

  // 2. Fetch markdown content and reset interactive state when lesson changes
  useEffect(() => {
    if (!lesson) return;

    // Update session-based "Recently Viewed Lessons".
    try {
      const nextItem = { slug: lesson.slug, title: lesson.title };
      const raw = window.sessionStorage.getItem(SESSION_KEY_RECENT);
      const current = safeParseRecentlyViewedLessons(raw);

      const deduped = current.filter((x) => x.slug !== nextItem.slug);
      const updated = [nextItem, ...deduped].slice(0, MAX_RECENT_ITEMS);

      window.sessionStorage.setItem(
        SESSION_KEY_RECENT,
        JSON.stringify(updated),
      );
    } catch {
      // Ignore storage errors (private mode / quota / unsupported browsers)
    }

    setFeedback("");
    setInput("");
    setShowHint(false);
    setTerminalOutput("");
    setRepoState(createInitialRepo());

    setCurrentQuizIndex(0);
    setSelectedOption(null);
    setQuizFeedback(null);
    setQuizNonce(null);
    setTimeLeft(null);

    // Check for saved draft and restore if available
    const draft = quizDraft.getDraft();
    if (
      draft &&
      draft.quizFeedback === null &&
      draft.currentQuizIndex < (found?.quizzes?.length || 0)
    ) {
      setCurrentQuizIndex(draft.currentQuizIndex);
      setSelectedOption(draft.selectedOption);
      setTimeLeft(draft.timeLeft);
      setHasRestoredDraft(true);
    } else {
      quizDraft.clearDraft();
    }

    // Markdown is loaded via useOfflineLesson (network + IndexedDB / SW cache)
    refreshOfflineReady();
  }, [lesson, refreshOfflineReady]);

  // NEW: Fetch Cryptographic Nonce for the current quiz question
  useEffect(() => {
    if (!lesson || !lesson.quizzes || lesson.quizzes.length === 0) return;

    const fetchNonce = async () => {
      try {
        const question_id = `${lesson.slug}-q${currentQuizIndex}`;
        const data: any = await fetchApi(
          `/progress/quiz-nonce/?question_id=${question_id}`,
        );
        setQuizNonce(data.nonce);
      } catch (err) {
        console.error("Failed to fetch secure nonce", err);
      }
    };

    fetchNonce();
  }, [lesson, currentQuizIndex]);

  // Quiz Timer Effects
  useEffect(() => {
    if (lesson?.quizzes && lesson.quizzes.length > currentQuizIndex) {
      const currentQuiz = lesson.quizzes[currentQuizIndex];
      if (currentQuiz.timeLimitSeconds) {
        setTimeLeft(currentQuiz.timeLimitSeconds);
      } else {
        setTimeLeft(null);
      }
    } else {
      setTimeLeft(null);
    }
  }, [lesson, currentQuizIndex]);

  // Save quiz draft whenever quiz state changes
  useEffect(() => {
    if (selectedOption === null || quizFeedback !== null) return;
    quizDraft.saveDraft(
      currentQuizIndex,
      selectedOption,
      quizFeedback,
      timeLeft,
    );
  }, [currentQuizIndex, selectedOption, quizFeedback, timeLeft, quizDraft]);

  useEffect(() => {
    if (timeLeft === null || timeLeft <= 0 || quizFeedback !== null) return;
    const timer = setInterval(() => {
      setTimeLeft((prev) => {
        if (prev === null || prev <= 1) {
          clearInterval(timer);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, [timeLeft, quizFeedback]);

  const handleTimeout = useCallback(() => {
    if (!lesson || !lesson.quizzes || !quizNonce || quizFeedback !== null)
      return;
    const currentQuiz = lesson.quizzes[currentQuizIndex];

    quizAttemptMutation.mutate({
      question_id: `${lesson.slug}-q${currentQuizIndex}`,
      question_text: currentQuiz.question,
      selected_answer: "Timeout",
      correct_answer: currentQuiz.options[currentQuiz.answer] || "",
      is_correct: false,
      nonce: quizNonce,
    });
    setQuizFeedback("timeout");
    quizDraft.clearDraft();
  }, [
    lesson,
    currentQuizIndex,
    quizNonce,
    quizFeedback,
    quizAttemptMutation,
    quizDraft,
  ]);

  useEffect(() => {
    if (timeLeft === 0 && quizFeedback === null) {
      handleTimeout();
    }
  }, [timeLeft, quizFeedback, handleTimeout]);

  // 3. Scroll tracking for reading progress + back to top
  useEffect(() => {
    const element = mainContentRef.current;

    if (!element) return;

    const handleScroll = () => {
      const totalHeight = element.scrollHeight - element.clientHeight;

      if (totalHeight <= 0) {
        setScrollProgress(100);
      } else {
        const scrollPercent = (element.scrollTop / totalHeight) * 100;

        setScrollProgress(
          Math.min(100, Math.max(0, Math.round(scrollPercent))),
        );
      }

      setShowBackToTop(element.scrollTop > 300);
    };

    element.addEventListener("scroll", handleScroll);

    return () => {
      element.removeEventListener("scroll", handleScroll);
    };
  }, [markdownContent]);

  // 3b. Prefetch next lesson content when user scrolls past 80%
  useEffect(() => {
    const element = mainContentRef.current;
    if (!element || !lesson || lessonsList.length === 0) return;

    let prefetched = false;

    const handleScroll = () => {
      if (prefetched) return;

      const totalHeight = element.scrollHeight - element.clientHeight;
      if (totalHeight <= 0) return;

      const scrollPercent = (element.scrollTop / totalHeight) * 100;

      if (scrollPercent >= 80) {
        prefetched = true;
        const currentIdx = lessonsList.findIndex((l) => l.slug === lesson.slug);
        const next = lessonsList[currentIdx + 1];
        if (next?.filePath) {
          const cachePath = `/content/${next.filePath}`;
          caches
            .open("content-runtime-cache")
            .then((cache) => {
              cache.match(cachePath).then((cached) => {
                if (!cached) {
                  fetch(cachePath)
                    .then((res) => {
                      if (res.ok) cache.put(cachePath, res);
                    })
                    .catch(() => {});
                }
              });
            })
            .catch(() => {});
        }
      }
    };

    element.addEventListener("scroll", handleScroll);
    return () => {
      element.removeEventListener("scroll", handleScroll);
    };
  }, [lesson?.slug, lessonsList, markdownContent]);

  // These are read by the shortcut effect below, so they must be declared
  // before it (they used to sit after the early returns, which crashed the
  // page with "Cannot access 'nextLesson' before initialization").
  const currentLessonIndex = lessonsList.findIndex(
    (l) => l.slug === lesson?.slug,
  );
  const previousLesson = lessonsList[currentLessonIndex - 1];
  const nextLesson = lessonsList[currentLessonIndex + 1];
  const isCompleted = lesson ? isLessonCompleted(lesson.slug) : false;

  // 4. Keyboard Shortcuts for Lesson Navigation
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // A shortcut can be remapped to a bare letter, so never take typing.
      if (isTypingTarget(e)) return;

      if (matches(e, "lesson.next")) {
        e.preventDefault();
        if (nextLesson) {
          if (isCompleted) {
            guardedNavigate(`/lessons/${nextLesson.slug}`);
          } else {
            toast.error(
              "Complete the current lesson first to unlock the next module!",
            );
          }
        }
      } else if (matches(e, "lesson.previous")) {
        e.preventDefault();
        if (previousLesson) {
          guardedNavigate(`/lessons/${previousLesson.slug}`);
        }
      } else if (matches(e, "lesson.toggleSidebar")) {
        e.preventDefault();
        setIsSidebarOpen((prev) => !prev);
      } else if (matches(e, "lesson.toggleBookmark")) {
        e.preventDefault();
        if (lesson && !isPendingSlug(lesson.slug)) {
          toggleBookmark.mutate({
            slug: lesson.slug,
            isBookmarked: isBookmarked(lesson.slug),
            lesson,
          });
        }
      } else if (matches(e, "lesson.toggleNotes")) {
        e.preventDefault();
        setIsNotePanelOpen((prev) => !prev);
      } else if (matches(e, "lesson.toggleHelp")) {
        e.preventDefault();
        setIsHelpPanelOpen((prev) => !prev);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [
    guardedNavigate,
    nextLesson,
    previousLesson,
    isCompleted,
    lesson,
    toggleBookmark,
    isBookmarked,
    isPendingSlug,
    matches,
  ]);

  const handleCommandSubmit = async (
    e: React.FormEvent | React.KeyboardEvent,
  ) => {
    e.preventDefault();
    if (!lesson || isExecuting) return;

    setIsExecuting(true);
    await new Promise((resolve) => setTimeout(resolve, 800));

    const result = parseGitCommand(input, repoState);
    if (result.error && result.newState.conflicts.length === 0) {
      setTerminalOutput(result.error);
      setFeedback("error");
      setShowHint(true);
      return;
    } else {
      setTerminalOutput(result.error || result.output || "");
      setRepoState(result.newState);
      if (result.newState.conflicts.length > 0 && lesson.conflictScenario) {
        setConflictContent(lesson.conflictScenario.fileContent || "");
      }
    }

    const expected = lesson.expected;
    let isCorrect;

    if (typeof expected === "string") {
      isCorrect = normalizeCommand(input) === normalizeCommand(expected);
    } else {
      try {
        isCorrect = expected.test(input.trim());
      } catch {
        isCorrect = input.trim() === String(expected);
      }
    }

    if (isCorrect) {
      setFeedback("correct");

      const wasCompleted = isLessonCompleted(lesson.slug);

      syncProgress({
        lesson_slug: lesson.slug,
        score: lesson.points || 20,
        completed: true,
      });

      if (!wasCompleted) {
        triggerConfetti();
      }
    } else {
      setFeedback("error");
      setShowHint(true);
    }

    setInput("");
    setIsExecuting(false);
  };

  const handleQuizOptionCheck = () => {
    if (selectedOption === null || !lesson || !lesson.quizzes) return;

    // NEW: Block submission if nonce hasn't loaded yet
    if (!quizNonce) {
      alert(
        "Security Check: Quiz session is initializing, please wait a second and try again.",
      );
      return;
    }

    const currentQuiz = lesson.quizzes[currentQuizIndex];
    const isCorrect = selectedOption === currentQuiz.answer;

    // Send attempt to backend with the injected nonce
    quizAttemptMutation.mutate({
      question_id: `${lesson.slug}-q${currentQuizIndex}`,
      question_text: currentQuiz.question,
      selected_answer: currentQuiz.options[selectedOption] || "",
      correct_answer: currentQuiz.options[currentQuiz.answer] || "",
      is_correct: isCorrect,
      nonce: quizNonce, // NEW: Appended
    });

    if (isCorrect) {
      setQuizFeedback("correct");
      quizDraft.clearDraft();
      if (lesson.slug) {
        syncProgress({
          lesson_slug: lesson.slug,
          score: lesson.points || 15,
          completed: true,
        });
      }
      const wasCompleted = isLessonCompleted(lesson.slug);
      syncProgress({
        lesson_slug: lesson.slug,
        score: lesson.points || 20,
        completed: true,
      });
      if (!wasCompleted) {
        triggerConfetti();
      }
    } else {
      setQuizFeedback("incorrect");
    }
  };

  const handleNextQuizQuestion = () => {
    setSelectedOption(null);
    setQuizFeedback(null);
    setQuizNonce(null); // Clear old nonce so the useEffect can fetch a new one
    setTimeLeft(null);
    setCurrentQuizIndex((prev) => prev + 1);
  };

  const handleHelpRequestSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!lesson || !helpMessage.trim()) return;
    helpRequestMutation.mutate(helpMessage.trim());
  };

  if (isLoading) {
    return (
      <div
        className="pt-20 h-screen w-full flex items-center justify-center"
        aria-busy="true"
        role="status"
      >
        <div className="w-full max-w-3xl">
          <SkeletonLesson />
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div
        className="pt-20 h-screen w-full flex items-center justify-center p-6"
        role="alert"
        aria-live="assertive"
      >
        <div className="w-full max-w-md rounded-2xl border-4 border-black bg-white dark:bg-[#1f1c18] dark:border-[#2e2924] p-8 shadow-[6px_6px_0px_#000] flex flex-col items-center gap-6 text-center">
          <div className="flex items-center justify-center w-16 h-16 rounded-full bg-red-100 border-4 border-red-600">
            <AlertTriangle size={32} className="text-red-600" />
          </div>
          <div>
            <h2 className="text-2xl font-black text-text dark:text-[#f0ebe2] mb-2">
              Failed to Load Lesson
            </h2>
            <p className="text-sm font-bold text-muted dark:text-[#c4bbae] break-words">
              {error}
            </p>
          </div>
          <div className="flex flex-col sm:flex-row gap-3 w-full">
            <button
              onClick={() => {
                setError(null);
                setIsLoading(true);
                // Re-trigger by bumping slug-based effect via navigate
                navigate(0);
              }}
              className="flex-1 px-5 py-3 bg-primary text-black font-black text-sm rounded-xl border-4 border-black shadow-[3px_3px_0px_#000] hover:-translate-y-0.5 active:translate-y-0.5 transition-all"
            >
              Retry
            </button>
            <Link
              to="/dashboard"
              className="flex-1 px-5 py-3 bg-surface-low text-text dark:text-[#f0ebe2] font-black text-sm rounded-xl border-4 border-black shadow-[3px_3px_0px_#000] hover:-translate-y-0.5 active:translate-y-0.5 transition-all text-center"
            >
              Go Back
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (!lesson) return null;

  const hasQuiz = lesson.quizzes && lesson.quizzes.length > 0;
  const hasConflict = !!lesson.conflictScenario;
  const activeModuleId = modules.find((mod) =>
    mod.lessons.some((les) => les.slug === lesson.slug),
  )?.id;

  return (
    <div className="w-full h-screen flex flex-col overflow-hidden bg-white dark:bg-[#0a0a0f]">
      <OfflineBanner />
      <ProgressAnnouncer announcement={announcement} />
      <BookmarkAnnouncer announcement={bookmarkAnnouncement} />
      {/* Immersive Lesson Top Header Bar */}
      <LessonTopBar
        points={lesson.points || 15}
        isSidebarOpen={isSidebarOpen}
        isZenMode={isZenMode}
        wordCount={wordCount}
        challengeCount={challengeCount}
        onToggleSidebar={() => setIsSidebarOpen((prev) => !prev)}
      />

      {/* Main split-screen panel (Sidebar + Content Workspace) */}
      <div className="flex-1 flex flex-row overflow-hidden relative">
        <aside
          className={`transition-all duration-300 ${
            isZenMode
              ? "-translate-x-full w-0 p-0 me-0 opacity-0 hidden"
              : "translate-x-0"
          }`}
        >
          <ResponsiveSidebar
            isOpen={isSidebarOpen}
            onClose={closeSidebar}
            isSidebarCollapsed={isSidebarCollapsed}
            title={
              <>
                <BookOpen size={18} className="text-primary" />
                Curriculum
              </>
            }
          >
            <div className="space-y-6">
              {!isSidebarCollapsed && (
                <div className="pt-2">
                  <RecentlyViewedLessonsWidget />
                </div>
              )}

              {modules.map((mod, modIdx) => (
                <div key={mod.id} className="space-y-2">
                  {mod.sandbox && !isSidebarCollapsed && (
                    <div className="pt-4 mt-2 border-t-2 border-dashed border-black/15 dark:border-[#2e2924]">
                      <span className="text-[9px] uppercase tracking-widest font-bold text-muted dark:text-[#c4bbae] px-2">
                        Practice
                      </span>
                    </div>
                  )}
                  <h3
                    className={`font-mono text-[10px] uppercase tracking-wider font-bold px-2 py-1.5 rounded-lg border-2 transition-all
                             ${
                               mod.id === activeModuleId
                                 ? "bg-yellow-300 text-black border-black shadow-[2px_2px_0px_#000]"
                                 : "text-muted dark:text-[#c4bbae] border-transparent"
                             }`}
                  >
                    {isSidebarCollapsed
                      ? mod.sandbox
                        ? "P"
                        : `M${modIdx + 1}`
                      : `${mod.title}`}
                  </h3>
                  <div className="space-y-1">
                    {mod.lessons.map(
                      (les: {
                        slug: string;
                        title: string;
                        difficulty?: string;
                      }) => {
                        const active = les.slug === lesson.slug;
                        const completed = isLessonCompleted(les.slug);
                        return (
                          <Link
                            key={les.slug}
                            to={`/lessons/${les.slug}`}
                            onClick={closeSidebar}
                            aria-label={
                              isSidebarCollapsed ? les.title : undefined
                            }
                            title={isSidebarCollapsed ? les.title : undefined}
                            className={`w-full flex items-center justify-between p-2.5 rounded-lg border-2 transition-all text-xs font-bold ${
                              active
                                ? "bg-surface-low border-black shadow-card-sm text-text"
                                : "border-transparent hover:bg-surface-lowest hover:border-black/10 dark:text-[#c4bbae]"
                            }`}
                          >
                            <div className="flex items-center gap-2 truncate">
                              {completed ? (
                                <CheckCircle2
                                  size={14}
                                  className="text-green-600 flex-shrink-0"
                                />
                              ) : (
                                <div className="w-3.5 h-3.5 rounded-full border-2 border-black/35 flex-shrink-0" />
                              )}
                              {!isSidebarCollapsed && (
                                <span className="truncate">{les.title}</span>
                              )}
                            </div>
                            {les.difficulty === "advanced" && (
                              <span className="text-[8px] bg-red-100 text-red-700 px-1 py-0.5 rounded border border-red-700">
                                ADV
                              </span>
                            )}
                          </Link>
                        );
                      },
                    )}
                  </div>
                </div>
              ))}
            </div>
          </ResponsiveSidebar>
        </aside>

        <div
          className={`flex-1 flex flex-col h-full overflow-hidden transition-all duration-300 ${
            isZenMode ? "w-full" : ""
          }`}
        >
          <div className="h-2 w-full bg-surface-low border-b-2 border-black dark:bg-[#151411] dark:border-[#2e2924] relative flex-shrink-0">
            <div
              className="h-full bg-primary transition-all duration-150"
              style={{ width: `${scrollProgress}%` }}
            />
          </div>
          <ReadingProgressTracker
            lessonSlug={lesson.slug}
            containerSelector=".prose"
          />

          <div
            ref={mainContentRef}
            className="flex-1 overflow-y-auto p-6 sm:p-10 space-y-8"
          >
            <div
              className={`mx-auto space-y-6 transition-all duration-300 ${
                isZenMode ? "max-w-4xl" : "max-w-3xl"
              }`}
            >
              <Breadcrumb items={breadcrumbItems} className="mb-2" />
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[10px] font-mono font-black bg-accent text-black px-3 py-1 rounded-full border-2 border-black rotate-[-1deg] inline-block shadow-card-sm uppercase">
                      {lesson.difficulty || "beginner"}
                    </span>
                    <LessonEstimateBadge
                      markdown={markdownContent}
                      wordCount={wordCount}
                      challengeCount={challengeCount}
                      authorMinutes={completionMinutes}
                    />
                    <span className="text-[10px] font-mono font-black bg-surface-low text-muted px-3 py-1 rounded-full border-2 border-black rotate-[-0.5deg] inline-block shadow-card-sm uppercase dark:bg-[#1f1c18] dark:border-[#2e2924] dark:text-[#c4bbae]">
                      📅 Updated:{" "}
                      {new Date(
                        (lesson as any).updatedAt ||
                          (lesson as any).updated_at ||
                          new Date(),
                      ).toLocaleDateString()}
                    </span>
                    {isCached && <AvailableOfflineBadge />}
                    <OfflineStatusBadge
                      source={contentSource}
                      onRefresh={() => {
                        refreshLessonContent();
                        refreshOfflineReady();
                      }}
                      isRefreshing={contentLoading}
                    />
                  </div>
                  <h1 className="learning-page-title break-words text-text dark:text-[#f0ebe2] drop-shadow-[2.5px_2.5px_0_#FF3B30] mt-3">
                    {lesson.title}
                  </h1>
                </div>
                {isCompleted && (
                  <div className="self-start sm:self-center bg-green-100 text-green-700 px-4 py-1.5 rounded-2xl text-xs font-black border-4 border-black shadow-card-sm">
                    COMPLETED ✅
                  </div>
                )}
                <div className="self-start sm:self-center sm:ms-auto flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    aria-label="Zen Mode"
                    aria-pressed={isZenMode}
                    onClick={() => setIsZenMode((enabled) => !enabled)}
                    className={`px-3 py-1.5 text-xs font-semibold rounded-lg border transition-all ${
                      isZenMode
                        ? "bg-blue-600/10 border-blue-500/30 text-blue-400 hover:bg-blue-600/20"
                        : "bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700"
                    }`}
                    title={
                      isZenMode
                        ? "Exit Zen Mode (Esc)"
                        : "Enter distraction-free Zen reading mode"
                    }
                  >
                    {isZenMode ? "🧘 Exit Zen Mode" : "🧘 Zen Mode"}
                  </button>
                  <button
                    onClick={() => setShowHistory(true)}
                    className="flex items-center justify-center p-2 rounded-xl border-4 border-black bg-surface-low hover:-translate-y-1 hover:shadow-card-sm transition-all"
                    title="View History"
                  >
                    <History className="text-text h-6 w-6" />
                  </button>
                  <button
                    onClick={() =>
                      toggleBookmark.mutate({
                        slug: lesson.slug,
                        isBookmarked: isBookmarked(lesson.slug),
                        lesson,
                      })
                    }
                    disabled={
                      toggleBookmark.isPending || isPendingSlug(lesson.slug)
                    }
                    className="flex items-center justify-center p-2 rounded-xl border-4 border-black bg-surface-low hover:-translate-y-1 hover:shadow-card-sm transition-all"
                    title={
                      isBookmarked(lesson.slug)
                        ? "Remove from Read Later"
                        : "Save for later"
                    }
                  >
                    <Bookmark
                      className={
                        isBookmarked(lesson.slug)
                          ? "fill-accent text-accent h-6 w-6"
                          : "text-text h-6 w-6"
                      }
                    />
                  </button>
                </div>
              </div>

              {driftReport && (
                <CurriculumDriftBanner
                  slug={lesson.slug}
                  report={driftReport}
                />
              )}

              <p className="text-xl font-bold text-muted dark:text-[#c4bbae]">
                {lesson.description}
              </p>

              <hr className="border-2 border-black/10 dark:border-[#2e2924]/40" />

              <TextToSpeechControls content={markdownContent} />

              {!isOnline && !isCached ? (
                <div className="flex flex-col items-center justify-center p-8 bg-red-100 dark:bg-red-950/20 border-4 border-black rounded-2xl shadow-card-sm text-center my-6">
                  <WifiOff className="w-12 h-12 text-red-500 mb-4 animate-pulse" />
                  <h3 className="text-xl font-black text-black dark:text-[#f0ebe2] mb-2 uppercase">
                    Lesson Unavailable Offline
                  </h3>
                  <p className="text-sm font-bold text-muted dark:text-[#9b8f80] max-w-md">
                    "{lesson.title}" is not cached on your device. Please
                    connect to the internet to download and view this lesson.
                  </p>
                </div>
              ) : (
                <>
                  {!isOnline && isCached && (
                    <div className="flex items-center gap-3 p-4 bg-amber-100 dark:bg-amber-950/20 border-4 border-black rounded-2xl shadow-card-sm my-6">
                      <HardDrive className="w-6 h-6 text-amber-600 shrink-0 animate-pulse" />
                      <div>
                        <h4 className="text-sm font-black text-black dark:text-[#f0ebe2] uppercase">
                          Viewing Offline Cached Copy
                        </h4>
                        <p className="text-xs font-bold text-muted dark:text-[#9b8f80]">
                          You are currently offline. Serving a locally cached
                          version of "{lesson.title}".
                        </p>
                      </div>
                    </div>
                  )}
                  <article ref={articleRef} className="prose max-w-none">
                    <React.Suspense
                      fallback={
                        <div className="w-full h-64 animate-pulse rounded-2xl border-4 border-black/20 bg-surface-low dark:border-[#2e2924]/50 dark:bg-[#151411]" />
                      }
                    >
                      {markdownContent.length > 102400 ? (
                        <VirtualizedMarkdownRenderer
                          content={markdownContent}
                        />
                      ) : (
                        <MarkdownRenderer content={markdownContent} />
                      )}
                      {lesson?.updatedAt && (
                        <div className="mt-8 border-t pt-4 text-sm text-muted-foreground">
                          <strong>Last updated:</strong>{" "}
                          {new Date(lesson.updatedAt).toLocaleDateString()}
                        </div>
                      )}
                    </React.Suspense>
                  </article>
                </>
              )}
              <div className="mt-6 flex justify-end">
                {(() => {
                  const currentUrl = window.location.href;
                  const lessonTitle = lesson?.title || "Lesson";
                  const issueTitle = encodeURIComponent(
                    `[Lesson Issue]: ${lessonTitle}`,
                  );
                  const issueBody = encodeURIComponent(
                    `**Lesson Title:** ${lessonTitle}\n` +
                      `**Lesson URL:** ${currentUrl}\n\n` +
                      `### What's wrong?\n` +
                      `Please describe the typo, broken link, or incorrect information in this lesson.`,
                  );
                  const githubIssueUrl = `https://github.com/Babin123456/Open-Source-Contribution-Atelier/issues/new?title=${issueTitle}&body=${issueBody}&labels=bug,documentation`;

                  return (
                    <a
                      href={githubIssueUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-2 px-4 py-2 bg-red-50 text-red-700 font-bold border-2 border-red-300 rounded-xl hover:bg-red-100 hover:border-red-500 transition-all text-xs shadow-sm dark:bg-red-950/20 dark:border-red-800 dark:text-red-300 dark:hover:bg-red-900/30"
                    >
                      <Flag className="w-4 h-4 text-red-600 dark:text-red-400" />
                      Report a problem
                    </a>
                  );
                })()}
              </div>

              <div className="pt-8 space-y-6">
                {(() => {
                  const plugin =
                    lessonPluginRegistry.getPluginForLesson(lesson);
                  if (plugin) {
                    const PluginComponent = plugin.component;
                    return (
                      <div className="mt-8">
                        <PluginComponent
                          lesson={lesson}
                          onSuccess={(score) => {
                            const wasCompleted = isCompleted;
                            syncProgress({
                              lesson_slug: lesson.slug,
                              score: score || lesson.points || 20,
                              completed: true,
                            });
                            if (!wasCompleted) {
                              triggerConfetti();
                            }
                          }}
                        />
                      </div>
                    );
                  }

                  return lesson.pythonExercise ? (
                    <div className="mt-8">
                      {new URLSearchParams(window.location.search).get(
                        "session",
                      ) ? (
                        <CollabPythonSandbox
                          exercise={lesson.pythonExercise}
                          roomId={
                            new URLSearchParams(window.location.search).get(
                              "session",
                            )!
                          }
                          onSuccess={() => {
                            const wasCompleted = isCompleted;
                            syncProgress({
                              lesson_slug: lesson.slug,
                              score: lesson.points || 20,
                              completed: true,
                            });
                            if (!wasCompleted) {
                              triggerConfetti();
                            }
                          }}
                        />
                      ) : (
                        <PythonSandbox
                          exercise={lesson.pythonExercise}
                          onSuccess={() => {
                            const wasCompleted = isCompleted;
                            syncProgress({
                              lesson_slug: lesson.slug,
                              score: lesson.points || 20,
                              completed: true,
                            });
                            if (!wasCompleted) {
                              triggerConfetti();
                            }
                          }}
                        />
                      )}
                    </div>
                  ) : lesson.jsExercise ? (
                    <div className="mt-8">
                      <JSSandbox
                        exercise={lesson.jsExercise}
                        onSuccess={() => {
                          const wasCompleted = isCompleted;
                          syncProgress({
                            lesson_slug: lesson.slug,
                            score: lesson.points || 20,
                            completed: true,
                          });
                          if (!wasCompleted) {
                            triggerConfetti();
                          }
                        }}
                      />
                    </div>
                  ) : lesson.debugExercise ? (
                    <div className="mt-8">
                      <InteractiveDebugger
                        exercise={lesson.debugExercise}
                        onSuccess={() => {
                          const wasCompleted = isCompleted;
                          syncProgress({
                            lesson_slug: lesson.slug,
                            score: lesson.points || 30,
                            completed: true,
                          });
                          if (!wasCompleted) {
                            triggerConfetti();
                          }
                        }}
                      />
                    </div>
                  ) : hasQuiz ? (
                    <div className="rounded-2xl border-4 border-black bg-white p-6 shadow-card dark:bg-[#1f1c18] dark:border-[#2e2924]">
                      <div className="flex items-center justify-between mb-4">
                        <span className="font-mono text-xs text-primary uppercase tracking-widest font-black">
                          Knowledge Check: Question {currentQuizIndex + 1} of{" "}
                          {lesson.quizzes!.length}
                        </span>
                        <div className="flex items-center gap-3">
                          {hasRestoredDraft && quizFeedback === null && (
                            <button
                              onClick={() => {
                                quizDraft.clearDraft();
                                setCurrentQuizIndex(0);
                                setSelectedOption(null);
                                setQuizFeedback(null);
                                setQuizNonce(null);
                                setTimeLeft(null);
                                setHasRestoredDraft(false);
                              }}
                              className="text-[10px] font-black text-red-600 bg-red-50 px-2 py-0.5 rounded-full border border-red-300 hover:bg-red-100 transition-all"
                            >
                              Clear draft &amp; restart
                            </button>
                          )}
                          {timeLeft !== null && (
                            <div
                              className={`text-xs font-black px-2 py-0.5 rounded-full border-2 ${
                                timeLeft <= 5
                                  ? "bg-red-100 text-red-600 border-red-600 animate-pulse"
                                  : "bg-surface text-text border-black dark:border-[#2e2924] dark:text-[#f0ebe2]"
                              }`}
                            >
                              ⏱{" "}
                              {Math.floor(timeLeft / 60)
                                .toString()
                                .padStart(2, "0")}
                              :{(timeLeft % 60).toString().padStart(2, "0")}
                            </div>
                          )}
                          <span className="text-xs font-black text-accent bg-black text-white px-2 py-0.5 rounded-full dark:bg-[#2e2924]">
                            {lesson.points || 15} XP
                          </span>
                        </div>
                      </div>

                      <h3 className="learning-section-title mb-4 text-text dark:text-[#f0ebe2]">
                        {lesson.quizzes![currentQuizIndex].question}
                      </h3>

                      <div className="space-y-3">
                        {lesson.quizzes![currentQuizIndex].options.map(
                          (option, idx) => {
                            const isSelected = selectedOption === idx;
                            const currentQuiz =
                              lesson.quizzes![currentQuizIndex];
                            const isCorrectOption = idx === currentQuiz.answer;

                            // Determine background color based on quiz state
                            let bgColor = "";
                            if (quizFeedback !== null) {
                              // After answer submitted: show green for correct, red for incorrect
                              if (isCorrectOption) {
                                bgColor =
                                  "bg-green-600 border-green-800 text-white";
                              } else if (
                                isSelected &&
                                quizFeedback === "incorrect"
                              ) {
                                bgColor =
                                  "bg-red-600 border-red-800 text-white";
                              }
                            }

                            if (!bgColor) {
                              bgColor = isSelected
                                ? "bg-accent shadow-card-sm -translate-y-0.5"
                                : "bg-surface hover:bg-surface-low dark:bg-[#151411]";
                            }

                            return (
                              <button
                                key={idx}
                                onClick={() => {
                                  if (quizFeedback !== null) return;
                                  setSelectedOption(idx);
                                }}
                                disabled={quizFeedback !== null}
                                className={`w-full text-start p-4 rounded-lg border-4 border-black font-bold text-sm transition-all flex items-center justify-between ${bgColor}`}
                              >
                                <span>{option}</span>
                                <div
                                  className={`w-4 h-4 rounded-full border-2 border-black flex items-center justify-center ${
                                    isSelected ? "bg-black" : ""
                                  }`}
                                />
                              </button>
                            );
                          },
                        )}
                      </div>

                      {quizFeedback === "correct" && (
                        <div
                          role="alert"
                          aria-live="assertive"
                          className="mt-4 p-4 bg-green-50 text-green-800 border-4 border-green-600 rounded-lg font-bold text-sm"
                        >
                          🎉 Correct!{" "}
                          {lesson.quizzes![currentQuizIndex].explanation}
                        </div>
                      )}

                      {quizFeedback === "incorrect" && (
                        <div
                          role="alert"
                          aria-live="assertive"
                          className="mt-4 p-4 bg-red-50 text-red-800 border-4 border-red-600 rounded-lg font-bold text-sm"
                        >
                          ❌ Incorrect. Try reviewing the lesson material again.
                        </div>
                      )}

                      {quizFeedback === "timeout" && (
                        <div
                          role="alert"
                          aria-live="assertive"
                          className="mt-4 p-4 bg-orange-50 text-orange-800 border-4 border-orange-600 rounded-lg font-bold text-sm"
                        >
                          ⏳ Time's Up! You ran out of time for this question.
                        </div>
                      )}

                      <div className="mt-6 flex justify-end">
                        {quizFeedback === "correct" ? (
                          currentQuizIndex < lesson.quizzes!.length - 1 ? (
                            <button
                              onClick={handleNextQuizQuestion}
                              className="px-5 py-2.5 bg-accent text-black font-black text-sm rounded-lg border-4 border-black shadow-card-sm hover:-translate-y-0.5 transition-all cursor-pointer"
                            >
                              Next Question
                            </button>
                          ) : (
                            <button
                              onClick={() => {
                                const wasCompleted = isCompleted;
                                syncProgress({
                                  lesson_slug: lesson.slug,
                                  score: lesson.points || 15,
                                  completed: true,
                                });
                                if (!wasCompleted) {
                                  triggerConfetti();
                                }
                              }}
                              className="px-6 py-2 bg-black text-white font-bold rounded-lg border-2 border-black shadow-brutal transition-transform active:translate-y-0.5"
                            >
                              Finish Lesson
                            </button>
                          )
                        ) : (
                          <button
                            onClick={handleQuizOptionCheck}
                            disabled={selectedOption === null}
                            className="px-5 py-2.5 bg-primary text-black font-black text-sm rounded-lg border-4 border-black shadow-card-sm hover:-translate-y-0.5 active:translate-y-0.5 active:shadow-card-sm disabled:opacity-50 transition-all cursor-pointer"
                          >
                            Submit Answer
                          </button>
                        )}
                      </div>
                    </div>
                  ) : repoState.conflicts.length !== 0 ? (
                    <div className="rounded-2xl border-4 bg-surface-low p-6 shadow-card dark:bg-[#1f1c18] dark:border-[#2e2924] border-black mt-8">
                      <h3 className="learning-section-title mb-4 flex items-center gap-2 text-text dark:text-[#f0ebe2]">
                        <span>📝</span> Resolve Merge Conflict
                      </h3>
                      <p className="text-sm text-muted mb-4 dark:text-[#c4bbae]">
                        Edit the file below to resolve the conflict markers,
                        then save your changes.
                      </p>
                      <textarea
                        value={conflictContent}
                        onChange={(e) => setConflictContent(e.target.value)}
                        className="w-full h-64 p-4 font-mono text-sm bg-surface-lowest text-text border-2 border-black rounded-lg outline-none mb-4 whitespace-pre"
                        spellCheck={false}
                      />
                      <div className="flex justify-end">
                        <button
                          onClick={() => {
                            if (
                              conflictContent.includes("<<<<<<<") ||
                              conflictContent.includes("=======") ||
                              conflictContent.includes(">>>>>>>")
                            ) {
                              setFeedback("error");
                              return;
                            }
                            setRepoState((prev) => ({
                              ...prev,
                              conflicts: [],
                            }));
                            setFeedback("correct");
                          }}
                          className="px-5 py-2.5 bg-primary text-black font-black text-sm rounded-lg border-4 border-black shadow-card-sm hover:-translate-y-0.5 active:translate-y-0.5 active:shadow-card-sm transition-all cursor-pointer"
                        >
                          Save & Mark Resolved
                        </button>
                      </div>
                      {feedback === "error" && (
                        <div className="mt-4 text-red-700 font-bold bg-red-50 p-3 rounded-lg border-2 border-red-600">
                          ❌ Please remove all conflict markers
                          (&lt;&lt;&lt;&lt;&lt;&lt;&lt;, =======,
                          &gt;&gt;&gt;&gt;&gt;&gt;&gt;).
                        </div>
                      )}
                    </div>
                  ) : hasConflict && feedback === "correct" ? (
                    <div className="mt-8">
                      <div
                        role="status"
                        className="mt-6 text-green-700 font-bold bg-green-50 p-4 rounded-lg border-4 border-green-600 animate-bounce"
                      >
                        ✅ Correct! You successfully resolved the merge
                        conflict.
                      </div>
                    </div>
                  ) : (
                    <div
                      className={`rounded-2xl border-4 bg-surface-low p-6 shadow-card dark:bg-[#1f1c18] dark:border-[#2e2924]
                    ${
                      feedback === "error"
                        ? "border-red-600 shake-error"
                        : "border-black"
                    }`}
                    >
                      <h3 className="learning-section-title mb-4 flex items-center gap-2 text-text dark:text-[#f0ebe2]">
                        <span>💻</span> Sandbox terminal check
                        <span className="ms-auto">
                          <ContextualGitCheatSheet
                            lessonSlug={lesson.slug}
                            moduleId={
                              moduleIdFromFilePath(lesson.filePath) ||
                              (lesson.category?.startsWith("module-")
                                ? lesson.category
                                : undefined)
                            }
                            onInsertCommand={(command) => setInput(command)}
                          />
                        </span>
                      </h3>

                      <GitGraph state={repoState} />

                      <p className="text-xs text-muted mb-4 dark:text-[#c4bbae]">
                        Solve the drill by executing the appropriate git command
                        below:
                      </p>

                      <form
                        onSubmit={handleCommandSubmit}
                        className="space-y-4"
                      >
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-primary font-black">
                            $
                          </span>
                          <input
                            className="flex-1 min-w-0 rounded-lg border-4 border-black bg-surface-lowest px-4 py-2.5 text-text font-bold outline-none placeholder:text-muted/40 dark:bg-[#151411] dark:border-[#2e2924]"
                            placeholder={
                              lesson.hint || "Type your git command here"
                            }
                            value={input}
                            onChange={(e) => setInput(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Tab") {
                                e.preventDefault();
                                if (suggestions.length === 1) {
                                  setInput(suggestions[0].completionText);
                                } else if (
                                  commonCompletionPrefix &&
                                  commonCompletionPrefix.length > input.length
                                ) {
                                  setInput(commonCompletionPrefix);
                                }
                              }
                              if (matches(e, "lesson.runCommand")) {
                                e.preventDefault();
                                handleCommandSubmit(
                                  e as unknown as React.FormEvent,
                                );
                              }
                            }}
                            disabled={feedback === "correct" || isExecuting}
                            autoFocus
                          />
                          <button
                            type="submit"
                            className="px-5 py-2.5 bg-primary text-black font-black text-sm rounded-lg border-4 border-black shadow-card-sm hover:-translate-y-0.5 active:translate-y-0.5 active:shadow-card-sm disabled:opacity-50 transition-all cursor-pointer flex items-center justify-center gap-2 min-w-[72px]"
                            disabled={
                              feedback === "correct" ||
                              !input.trim() ||
                              isExecuting
                            }
                          >
                            {isExecuting ? (
                              <span
                                className="flex items-center gap-1 inline-flex"
                                aria-hidden="true"
                              >
                                <span className="w-1.5 h-1.5 bg-current rounded-full animate-bounce [animation-delay:-0.3s]" />
                                <span className="w-1.5 h-1.5 bg-current rounded-full animate-bounce [animation-delay:-0.15s]" />
                                <span className="w-1.5 h-1.5 bg-current rounded-full animate-bounce" />
                              </span>
                            ) : (
                              "Run"
                            )}
                          </button>
                        </div>

                        {terminalOutput && (
                          <pre className="p-4 bg-[#151411] text-[#f0ebe2] font-mono text-xs rounded-lg border-4 border-black whitespace-pre-wrap overflow-x-auto shadow-inner">
                            {terminalOutput}
                          </pre>
                        )}

                        {feedback === "correct" && (
                          <div
                            role="status"
                            aria-live="assertive"
                            className="text-green-700 font-bold bg-green-50 p-4 rounded-lg border-4 border-green-600 animate-bounce"
                          >
                            ✅ Correct! Progress synchronized to the Atelier
                            server.
                          </div>
                        )}

                        {feedback === "error" && (
                          <div
                            role="alert"
                            aria-live="assertive"
                            className="text-red-700 font-bold bg-red-50 p-4 rounded-lg border-4 border-red-600"
                          >
                            ❌ Not quite. Command output did not match sandbox
                            expectations.
                          </div>
                        )}

                        <button
                          type="button"
                          onClick={() => setShowHint(!showHint)}
                          className="text-xs underline text-muted font-black dark:text-[#c4bbae] block"
                        >
                          {showHint ? "Hide Hints" : "Need a hint?"}
                        </button>

                        {showHint && (
                          <div className="p-4 bg-white rounded-lg border-4 border-black italic text-xs font-bold dark:bg-[#151411] dark:border-[#2e2924] shadow-card-sm">
                            💡 {lesson.hint}
                          </div>
                        )}
                      </form>
                    </div>
                  );
                })()}
              </div>

              {/* Course Navigation Footer */}
              <div className="flex flex-col items-center gap-4 sm:flex-row sm:justify-between sm:gap-0 pt-10 pb-12">
                {previousLesson ? (
                  <Link
                    to={`/lessons/${previousLesson.slug}`}
                    className="flex items-center gap-1 font-black text-sm uppercase px-4 py-2 bg-white border-4 border-black rounded-lg shadow-card-sm hover:-translate-y-0.5 transition-all"
                  >
                    <ChevronLeft size={16} />
                    Prev: {previousLesson.title}
                  </Link>
                ) : (
                  <div className="hidden sm:block" />
                )}

                {nextLesson ? (
                  <Link
                    to={`/lessons/${nextLesson.slug}`}
                    className={`flex items-center gap-1 font-black text-sm uppercase px-4 py-2 border-4 border-black rounded-lg shadow-card-sm hover:-translate-y-0.5 transition-all ${
                      isCompleted
                        ? "bg-accent text-black"
                        : "bg-[#e2e8f0] text-black/50 border-black/35 cursor-not-allowed opacity-75"
                    }`}
                    aria-disabled={!isCompleted}
                    onClick={(e) => {
                      if (!isCompleted) {
                        e.preventDefault();
                        alert(
                          "Complete the current lesson first to unlock the next module!",
                        );
                      }
                    }}
                  >
                    Next: {nextLesson.title}
                    {isCompleted ? (
                      <ChevronRight size={16} />
                    ) : (
                      <Lock size={14} className="ms-1" />
                    )}
                  </Link>
                ) : (
                  <Link
                    to="/dashboard"
                    className="flex items-center gap-1 font-black text-sm uppercase px-4 py-2 bg-green-500 text-white border-4 border-black rounded-lg shadow-card-sm hover:-translate-y-0.5 transition-all"
                  >
                    Graduate to Dashboard 🎓
                  </Link>
                )}
              </div>
            </div>
          </div>

          {/* Mentor Help Trigger Row */}
          <div className="border-t-4 border-black p-4 bg-white dark:bg-[#151411] dark:border-[#2e2924] flex justify-end gap-4 flex-shrink-0 flex-wrap">
            <button
              onClick={() => {
                window.dispatchEvent(
                  new CustomEvent("toggle-keyboard-shortcuts"),
                );
              }}
              className="px-4 py-2 bg-white text-text dark:bg-[#151411] dark:text-[#f0ebe2] font-black text-xs rounded-lg border-4 border-black shadow-card-sm hover:-translate-y-0.5 cursor-pointer flex items-center gap-1.5"
              title={`Press '${labels("help.toggle").join(" / ")}' for keyboard shortcuts cheat sheet`}
            >
              <Keyboard className="w-3.5 h-3.5 text-[#FFCC00]" />
              Shortcuts ⌨️
            </button>
            <button
              onClick={() => {
                setIsCommitCoachOpen(!isCommitCoachOpen);
                if (!isCommitCoachOpen) setIsNotePanelOpen(false);
              }}
              className="px-4 py-2 bg-white text-text dark:bg-[#151411] dark:text-[#f0ebe2] font-black text-xs rounded-lg border-4 border-black shadow-card-sm hover:-translate-y-0.5 cursor-pointer"
            >
              {isCommitCoachOpen ? "Close Commit Coach" : "Commit Coach"}
            </button>
            <button
              onClick={() => {
                setIsNotePanelOpen(!isNotePanelOpen);
                if (!isNotePanelOpen) setIsCommitCoachOpen(false);
              }}
              className="px-4 py-2 bg-white text-text dark:bg-[#151411] dark:text-[#f0ebe2] font-black text-xs rounded-lg border-4 border-black shadow-card-sm hover:-translate-y-0.5 cursor-pointer"
            >
              {isNotePanelOpen ? "Close Notes 📝" : "Notes 📝"}
            </button>
            <button
              onClick={() => {
                setIsHelpPanelOpen(true);
                setHelpSuccessMessage("");
              }}
              className="px-4 py-2 bg-white text-text dark:bg-[#151411] dark:text-[#f0ebe2] font-black text-xs rounded-lg border-4 border-black shadow-card-sm hover:-translate-y-0.5 cursor-pointer"
            >
              Request Mentor Support 📬
            </button>
          </div>
        </div>

        {isNotePanelOpen && lesson && (
          <NotePanel
            lessonSlug={lesson.slug}
            onClose={() => setIsNotePanelOpen(false)}
          />
        )}

        {isCommitCoachOpen && (
          <div className="fixed inset-0 z-50 flex justify-end bg-black/40">
            <button
              type="button"
              aria-label="Close commit message coach"
              className="flex-1 cursor-default"
              onClick={() => setIsCommitCoachOpen(false)}
            />
            <aside className="h-full w-full max-w-md overflow-y-auto bg-surface-lowest border-s-4 border-black p-6 shadow-card space-y-4 dark:bg-[#0f0e0c] dark:border-[#2e2924]">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <h2 className="learning-section-title text-text dark:text-[#f0ebe2]">
                    Practice your commit
                  </h2>
                  <p className="text-xs text-muted mt-1 dark:text-[#c4bbae]">
                    Draft a Conventional Commit while you learn — then copy it
                    into your real PR.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setIsCommitCoachOpen(false)}
                  className="px-3 py-1 border-2 border-black rounded-lg font-black text-xs hover:bg-surface-low dark:border-[#2e2924] dark:text-[#f0ebe2]"
                >
                  Close
                </button>
              </div>
              <CommitMessageCoach />
            </aside>
          </div>
        )}

        {isHelpPanelOpen && (
          <div className="fixed inset-0 z-50 flex justify-end bg-black/40">
            <button
              type="button"
              aria-label="Close help request panel"
              className="flex-1 cursor-default"
              onClick={() => setIsHelpPanelOpen(false)}
            />
            <aside className="h-full w-full max-w-md bg-surface-lowest border-s-4 border-black p-6 shadow-card space-y-4 dark:bg-[#0f0e0c] dark:border-[#2e2924]">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <h2 className="learning-section-title">
                    Need assistance on this issue?
                  </h2>
                  <p className="text-xs text-muted mt-1 dark:text-[#c4bbae]">
                    Submit details to core maintainers, and we&apos;ll look at
                    your local repo staging problems.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setIsHelpPanelOpen(false)}
                  className="text-xs font-black underline"
                >
                  Close
                </button>
              </div>

              <form className="space-y-3" onSubmit={handleHelpRequestSubmit}>
                <label
                  htmlFor="help-message"
                  className="block text-xs font-black"
                >
                  Describe the conflict or checkout issue:
                </label>
                <RichTextEditor
                  id="help-message"
                  className="w-full rounded-lg border-4 border-black bg-white px-3 py-2 text-xs outline-none min-h-36 dark:bg-[#151411] dark:border-[#2e2924]"
                  placeholder="Example: I'm stuck trying to stage feat/add-readme-badges, git status throws pathspec errors."
                  value={helpMessage}
                  onChange={setHelpMessage}
                  disabled={helpRequestMutation.isPending}
                  maxLength={MAX_HELP_CHARS}
                />

                {helpRequestMutation.isError && (
                  <div
                    role="alert"
                    aria-live="assertive"
                    className="text-red-700 text-xs font-black bg-red-50 p-2 rounded-lg border-2 border-red-700"
                  >
                    Couldn&apos;t submit request. Re-run backend server checks.
                  </div>
                )}

                {helpSuccessMessage && (
                  <div
                    role="status"
                    className="text-green-700 text-xs font-black bg-green-50 p-2 rounded-lg border-2 border-green-700"
                  >
                    {helpSuccessMessage}
                  </div>
                )}

                <button
                  type="submit"
                  className="w-full px-4 py-2 bg-primary text-black font-bold rounded-lg border-4 border-black shadow-card hover:-translate-y-0.5 active:translate-y-0.5 active:shadow-card-sm transition-all disabled:opacity-60"
                  disabled={
                    !helpMessage.trim() || helpRequestMutation.isPending
                  }
                >
                  {helpRequestMutation.isPending
                    ? "Connecting..."
                    : "Submit to cohort queue"}
                </button>
              </form>
            </aside>
          </div>
        )}

        {/* Lesson Feedback Widget */}
        {lesson && isCompleted && (
          <LessonFeedbackWidget lessonSlug={lesson.slug} />
        )}

        {showHistory && (
          <LessonHistoryModal
            lessonSlug={lesson.slug}
            currentContent={markdownContent}
            onClose={() => setShowHistory(false)}
          />
        )}
      </div>

      <AITutorFloatingPanel
        lessonSlug={lesson.slug}
        lessonTitle={lesson.title}
      />

      <UnsavedChangesDialog
        open={unsavedGuard.isBlocked}
        message={unsavedGuard.message}
        onStay={unsavedGuard.stay}
        onDiscard={unsavedGuard.discard}
      />
    </div>
  );
}

export default LessonPage;
