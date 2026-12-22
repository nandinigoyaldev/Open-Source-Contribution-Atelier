import { useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  Filter,
  HelpCircle,
  Lightbulb,
  MessageSquare,
  RotateCcw,
  SearchCode,
  ShieldAlert,
  Sparkles,
  Tag,
  ThumbsUp,
} from "lucide-react";
import toast from "react-hot-toast";

interface TriageScenario {
  id: number;
  title: string;
  author: string;
  body: string;
  correctType: "bug" | "feature" | "documentation" | "security";
  correctSeverity: "low" | "medium" | "high" | "critical";
  needsReproInfo: boolean;
  correctLabels: string[];
  explanation: string;
  recommendedReply: string;
}

const TRIAGE_SCENARIOS: TriageScenario[] = [
  {
    id: 1,
    title: "App crashes when clicking settings without logging in",
    author: "frontend-explorer",
    body: "Hi! I visited the site, clicked on settings immediately from the navbar, and the whole page went blank with a React error. I'm on Chrome macOS.",
    correctType: "bug",
    correctSeverity: "medium",
    needsReproInfo: false,
    correctLabels: ["bug", "good first issue", "needs-pr"],
    explanation:
      "This is a straightforward bug caused by accessing unauthenticated state without null-checks. It has clear reproduction steps and is scoped well enough to be labeled 'good first issue'.",
    recommendedReply:
      "Thanks for reporting @frontend-explorer! This looks like a missing null-check on the current user in SettingsPage. Marking as bug and good-first-issue.",
  },
  {
    id: 2,
    title: "Update installation docs for Node 22 and Apple Silicon",
    author: "mac-dev-22",
    body: "The README says node >= 18 is required, but python node-gyp builds fail on macOS M3 with Node 22 unless you pass `--legacy-peer-deps`. I can document this in docs/setup.md.",
    correctType: "documentation",
    correctSeverity: "low",
    needsReproInfo: false,
    correctLabels: ["documentation", "help wanted"],
    explanation:
      "This is a documentation contribution. The author has already identified the fix and offered to submit a PR.",
    recommendedReply:
      "Great catch @mac-dev-22! Please feel free to open a PR against docs/setup.md.",
  },
  {
    id: 3,
    title: "Login doesn't work",
    author: "newbie123",
    body: "It gives an error. Please fix asap.",
    correctType: "bug",
    correctSeverity: "low",
    needsReproInfo: true,
    correctLabels: ["needs-repro", "needs-info"],
    explanation:
      "This report lacks reproduction steps, error messages, environment details, or credentials context. Maintainers must ask for more information before work can begin.",
    recommendedReply:
      "Hi @newbie123, could you please provide your browser/OS version and the exact error message or screenshot so we can reproduce this?",
  },
];

export function IssueTriagePage() {
  const [scenarioIndex, setScenarioIndex] = useState(0);
  const scenario = TRIAGE_SCENARIOS[scenarioIndex];

  const [selectedType, setSelectedType] = useState<string>("");
  const [selectedSeverity, setSelectedSeverity] = useState<string>("");
  const [needsInfoCheck, setNeedsInfoCheck] = useState<boolean>(false);
  const [feedbackSubmitted, setFeedbackSubmitted] = useState<boolean>(false);
  const [score, setScore] = useState<number>(0);

  const handleSubmitTriage = () => {
    if (!selectedType || !selectedSeverity) {
      toast.error("Please select both an Issue Type and a Severity level.");
      return;
    }

    setFeedbackSubmitted(true);

    const isTypeCorrect = selectedType === scenario.correctType;
    const isSeverityCorrect = selectedSeverity === scenario.correctSeverity;
    const isNeedsInfoCorrect = needsInfoCheck === scenario.needsReproInfo;

    if (isTypeCorrect && isSeverityCorrect && isNeedsInfoCorrect) {
      toast.success("🎯 Perfect triage diagnosis! +25 XP");
      setScore((s) => s + 25);
    } else {
      toast.error("Review the maintainer feedback to see differences.");
    }
  };

  const handleNextScenario = () => {
    if (scenarioIndex < TRIAGE_SCENARIOS.length - 1) {
      setScenarioIndex((i) => i + 1);
      setSelectedType("");
      setSelectedSeverity("");
      setNeedsInfoCheck(false);
      setFeedbackSubmitted(false);
    } else {
      toast.success("🏆 You completed all triage practice scenarios!");
    }
  };

  return (
    <div className="min-h-screen bg-[#FDFBF7] dark:bg-[#0E0D0B] text-slate-900 dark:text-[#F0EBE2] flex flex-col font-sans">
      {/* Top Header */}
      <header className="border-b-2 border-black/10 dark:border-[#2E2924] bg-white dark:bg-[#151411] px-4 sm:px-8 py-4 sticky top-0 z-30 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Link
            to="/dashboard"
            className="flex items-center gap-1.5 text-xs font-bold text-slate-600 dark:text-slate-400 hover:text-black dark:hover:text-white transition-colors"
          >
            <ChevronLeft className="w-4 h-4" />
            Dashboard
          </Link>
          <span className="text-slate-300 dark:text-slate-700">/</span>
          <div className="flex items-center gap-2">
            <SearchCode className="w-4 h-4 text-amber-500" />
            <h1 className="text-sm font-black uppercase tracking-wider">
              Issue Triage Practice Sandbox
            </h1>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs font-bold bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300 px-3 py-1 rounded-full border border-amber-300">
          Score: {score} XP
        </div>
      </header>

      {/* Main Workspace */}
      <main className="flex-1 max-w-4xl w-full mx-auto p-4 sm:p-8 space-y-6">
        {/* Scenario Progress */}
        <div className="flex items-center justify-between">
          <span className="text-xs font-black uppercase tracking-wider text-slate-400">
            Scenario {scenarioIndex + 1} of {TRIAGE_SCENARIOS.length}
          </span>
        </div>

        {/* Scenario Card */}
        <div className="bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2E2924] rounded-xl p-6 space-y-6 shadow-sm">
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-slate-500 bg-slate-100 dark:bg-slate-800 px-2.5 py-1 rounded">
                Opened by @{scenario.author}
              </span>
              <span className="text-xs font-medium text-slate-400">
                ID: #{scenario.id}
              </span>
            </div>
            <h2 className="text-lg font-black">{scenario.title}</h2>
            <p className="text-sm text-slate-600 dark:text-slate-300 bg-slate-50 dark:bg-[#1E1C18] p-4 rounded-lg border border-black/5">
              {scenario.body}
            </p>
          </div>

          {!feedbackSubmitted ? (
            <div className="space-y-4 pt-4 border-t border-black/10 dark:border-[#2E2924]">
              <h3 className="text-xs font-black uppercase tracking-wider text-slate-400">
                Your Triage Diagnosis
              </h3>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-bold mb-1.5">
                    Issue Type
                  </label>
                  <select
                    value={selectedType}
                    onChange={(e) => setSelectedType(e.target.value)}
                    className="w-full bg-[#FDFBF7] dark:bg-[#0E0D0B] border-2 border-black/10 dark:border-[#2E2924] rounded-lg px-3 py-2 text-sm font-bold"
                  >
                    <option value="">Select type...</option>
                    <option value="bug">Bug</option>
                    <option value="feature">Feature</option>
                    <option value="documentation">Documentation</option>
                    <option value="security">Security</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-bold mb-1.5">
                    Severity Level
                  </label>
                  <select
                    value={selectedSeverity}
                    onChange={(e) => setSelectedSeverity(e.target.value)}
                    className="w-full bg-[#FDFBF7] dark:bg-[#0E0D0B] border-2 border-black/10 dark:border-[#2E2924] rounded-lg px-3 py-2 text-sm font-bold"
                  >
                    <option value="">Select severity...</option>
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="critical">Critical</option>
                  </select>
                </div>
              </div>

              <div className="flex items-center gap-2 pt-2">
                <input
                  type="checkbox"
                  id="needsInfo"
                  checked={needsInfoCheck}
                  onChange={(e) => setNeedsInfoCheck(e.target.checked)}
                  className="w-4 h-4 accent-amber-500 rounded"
                />
                <label htmlFor="needsInfo" className="text-xs font-bold">
                  Needs more reproduction info / clarification from author
                </label>
              </div>

              <button
                onClick={handleSubmitTriage}
                className="w-full py-3 bg-black dark:bg-white text-white dark:text-black font-black text-xs uppercase tracking-wider rounded-xl hover:opacity-90 transition-opacity flex items-center justify-center gap-2"
              >
                Submit Triage Diagnosis
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          ) : (
            <div className="space-y-4 pt-4 border-t border-black/10 dark:border-[#2E2924] animate-fadeIn">
              <div className="p-4 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900 space-y-3">
                <div className="flex items-center gap-2 font-black text-xs uppercase tracking-wider text-amber-800 dark:text-amber-300">
                  <Lightbulb className="w-4 h-4" />
                  Maintainer Feedback & Explanation
                </div>
                <p className="text-xs text-slate-700 dark:text-slate-300">
                  {scenario.explanation}
                </p>
                <div className="text-xs font-bold space-y-1 pt-2 border-t border-amber-200/50 dark:border-amber-900/50">
                  <div>Expected Type: <span className="uppercase text-amber-600">{scenario.correctType}</span></div>
                  <div>Expected Severity: <span className="uppercase text-amber-600">{scenario.correctSeverity}</span></div>
                  <div>Labels to add: <span className="font-mono text-xs">{scenario.correctLabels.join(", ")}</span></div>
                </div>
              </div>

              <div className="space-y-2">
                <span className="text-xs font-black uppercase tracking-wider text-slate-400">
                  Recommended Maintainer Reply
                </span>
                <div className="bg-slate-50 dark:bg-[#1E1C18] p-3 rounded-lg border border-black/5 text-xs font-mono text-slate-700 dark:text-slate-300">
                  {scenario.recommendedReply}
                </div>
              </div>

              <button
                onClick={handleNextScenario}
                className="w-full py-3 bg-amber-500 hover:bg-amber-600 text-black font-black text-xs uppercase tracking-wider rounded-xl transition-colors flex items-center justify-center gap-2"
              >
                Next Scenario
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}    </div>

        <div className="bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2E2924] rounded-2xl p-6 sm:p-8 space-y-6 shadow-sm">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <span className="text-xs font-bold px-2.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                @{scenario.author}
              </span>
            </div>
            <h2 className="text-xl font-black mb-2">{scenario.title}</h2>
            <p className="text-sm text-slate-600 dark:text-slate-400 bg-[#FDFBF7] dark:bg-[#0E0D0B] p-4 rounded-xl border border-black/5">
              {scenario.body}
            </p>
          </div>

          <div className="space-y-4 pt-4 border-t border-black/5 dark:border-[#2E2924]">
            <h3 className="text-xs font-black uppercase tracking-wider text-slate-500">
              Your Triage Diagnosis
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-bold mb-1.5">Issue Type</label>
                <select
                  value={selectedType}
                  onChange={(e) => setSelectedType(e.target.value)}
                  disabled={feedbackSubmitted}
                  className="w-full text-sm font-medium bg-[#FDFBF7] dark:bg-[#0E0D0B] border-2 border-black/10 dark:border-[#2E2924] rounded-xl p-2.5"
                >
                  <option value="">Select type...</option>
                  <option value="bug">Bug</option>
                  <option value="feature">Feature</option>
                  <option value="documentation">Documentation</option>
                  <option value="security">Security</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold mb-1.5">Severity</label>
                <select
                  value={selectedSeverity}
                  onChange={(e) => setSelectedSeverity(e.target.value)}
                  disabled={feedbackSubmitted}
                  className="w-full text-sm font-medium bg-[#FDFBF7] dark:bg-[#0E0D0B] border-2 border-black/10 dark:border-[#2E2924] rounded-xl p-2.5"
                >
                  <option value="">Select severity...</option>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="critical">Critical</option>
                </select>
              </div>
            </div>

            <div className="flex items-center gap-2 pt-2">
              <input
                type="checkbox"
                id="needsInfo"
                checked={needsInfoCheck}
                onChange={(e) => setNeedsInfoCheck(e.target.checked)}
                disabled={feedbackSubmitted}
                className="w-4 h-4 rounded border-black/20"
              />
              <label htmlFor="needsInfo" className="text-xs font-bold">
                Needs more reproduction info / clarification from author
              </label>
            </div>

            {!feedbackSubmitted ? (
              <button
                onClick={handleSubmitTriage}
                className="w-full mt-4 bg-black dark:bg-white text-white dark:text-black font-bold text-sm py-3 rounded-xl flex items-center justify-center gap-2 hover:opacity-90 transition-opacity"
              >
                <CheckCircle2 className="w-4 h-4" />
                Submit Triage
              </button>
            ) : (
              <div className="mt-6 space-y-4 p-4 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-900">
                <div className="flex items-center gap-2 font-bold text-sm text-amber-900 dark:text-amber-300">
                  <Lightbulb className="w-4 h-4" />
                  Maintainer Explanation
                </div>
                <p className="text-xs text-amber-800 dark:text-amber-400">
                  {scenario.explanation}
                </p>
                <div className="pt-2">
                  <span className="text-xs font-bold text-slate-500 uppercase">Recommended Reply:</span>
                  <p className="text-xs font-mono bg-white dark:bg-[#151411] p-3 rounded-lg border border-amber-200 mt-1">
                    {scenario.recommendedReply}
                  </p>
                </div>
                <button
                  onClick={handleNextScenario}
                  className="w-full mt-4 bg-amber-600 hover:bg-amber-700 text-white font-bold text-sm py-3 rounded-xl flex items-center justify-center gap-2 transition-colors"
                >
                  Next Scenario <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}    </div>

        {/* Issue Card */}
        <div className="bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2E2924] rounded-xl p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span className="text-xs font-bold px-2.5 py-1 rounded bg-slate-100 dark:bg-slate-800">
                #{scenario.id}
              </span>
              <h2 className="text-lg font-black">{scenario.title}</h2>
            </div>
            <span className="text-xs text-slate-500">By @{scenario.author}</span>
          </div>

          <p className="text-sm text-slate-600 dark:text-slate-300 bg-slate-50 dark:bg-[#1A1916] p-4 rounded-lg border border-slate-200 dark:border-[#2E2924]">
            {scenario.body}
          </p>

          {/* Triage Form Controls */}
          <div className="space-y-4 pt-4 border-t border-slate-200 dark:border-[#2E2924]">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-black uppercase tracking-wider mb-2">
                  Issue Type
                </label>
                <select
                  value={selectedType}
                  onChange={(e) => setSelectedType(e.target.value)}
                  disabled={feedbackSubmitted}
                  className="w-full bg-slate-50 dark:bg-[#1A1916] border-2 border-slate-200 dark:border-[#2E2924] rounded-lg p-2.5 text-sm font-bold"
                >
                  <option value="">Select type...</option>
                  <option value="bug">Bug</option>
                  <option value="feature">Feature</option>
                  <option value="documentation">Documentation</option>
                  <option value="security">Security</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-black uppercase tracking-wider mb-2">
                  Severity Level
                </label>
                <select
                  value={selectedSeverity}
                  onChange={(e) => setSelectedSeverity(e.target.value)}
                  disabled={feedbackSubmitted}
                  className="w-full bg-slate-50 dark:bg-[#1A1916] border-2 border-slate-200 dark:border-[#2E2924] rounded-lg p-2.5 text-sm font-bold"
                >
                  <option value="">Select severity...</option>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="critical">Critical</option>
                </select>
              </div>
            </div>

            <div className="flex items-center gap-2 pt-2">
              <input
                type="checkbox"
                id="needs-info"
                checked={needsInfoCheck}
                onChange={(e) => setNeedsInfoCheck(e.target.checked)}
                disabled={feedbackSubmitted}
                className="w-4 h-4 rounded border-slate-300"
              />
              <label htmlFor="needs-info" className="text-xs font-bold">
                Needs more reproduction info / clarification from author
              </label>
            </div>

            {!feedbackSubmitted ? (
              <button
                onClick={handleSubmitTriage}
                className="w-full mt-4 bg-amber-500 hover:bg-amber-600 text-black font-black py-3 px-4 rounded-xl transition-colors flex items-center justify-center gap-2"
              >
                Submit Triage Diagnosis
                <ArrowRight className="w-4 h-4" />
              </button>
            ) : (
              <div className="space-y-4 pt-4 border-t border-slate-200 dark:border-[#2E2924]">
                <div className="bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-800 p-4 rounded-xl space-y-2">
                  <div className="flex items-center gap-2 text-amber-800 dark:text-amber-300 font-black text-sm">
                    <Lightbulb className="w-4 h-4" />
                    Maintainer Explanation
                  </div>
                  <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">
                    {scenario.explanation}
                  </p>
                  <div className="pt-2">
                    <span className="text-xs font-black text-slate-500 uppercase tracking-wider">
                      Recommended Reply:
                    </span>
                    <p className="text-xs font-mono bg-white dark:bg-black/40 p-2.5 rounded border border-slate-200 dark:border-[#2E2924] mt-1">
                      {scenario.recommendedReply}
                    </p>
                  </div>
                </div>

                <button
                  onClick={handleNextScenario}
                  className="w-full bg-black dark:bg-white text-white dark:text-black font-black py-3 px-4 rounded-xl hover:opacity-90 transition-opacity flex items-center justify-center gap-2"
                >
                  {scenarioIndex < TRIAGE_SCENARIOS.length - 1
                    ? "Next Scenario"
                    : "Complete Triage Practice"}
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
        </div>

        {/* Issue Card */}
        <div className="bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2E2924] rounded-2xl p-6 space-y-6 shadow-sm">
          <div className="flex items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2 mb-2">
                <span className="text-xs font-bold px-2.5 py-1 rounded-md bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                  #{scenario.id}
                </span>
                <span className="text-xs font-medium text-slate-500">
                  opened by @{scenario.author}
                </span>
              </div>
              <h2 className="text-lg font-black tracking-tight">
                {scenario.title}
              </h2>
            </div>
          </div>

          <div className="p-4 rounded-xl bg-[#FDFBF7] dark:bg-[#0E0D0B] border border-black/5 dark:border-white/5 text-sm leading-relaxed">
            {scenario.body}
          </div>

          {!feedbackSubmitted ? (
            <div className="space-y-4 pt-4 border-t border-black/10 dark:border-[#2E2924]">
              <h3 className="text-xs font-black uppercase tracking-wider">
                Your Triage Assessment
              </h3>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-bold mb-1.5">
                    Issue Type
                  </label>
                  <select
                    value={selectedType}
                    onChange={(e) => setSelectedType(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-black/10 dark:border-white/10 text-sm font-medium"
                  >
                    <option value="">Select type...</option>
                    <option value="bug">Bug</option>
                    <option value="feature">Feature</option>
                    <option value="documentation">Documentation</option>
                    <option value="security">Security</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-bold mb-1.5">
                    Severity
                  </label>
                  <select
                    value={selectedSeverity}
                    onChange={(e) => setSelectedSeverity(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-black/10 dark:border-white/10 text-sm font-medium"
                  >
                    <option value="">Select severity...</option>
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="critical">Critical</option>
                  </select>
                </div>
              </div>

              <div className="flex items-center gap-2 pt-2">
                <input
                  type="checkbox"
                  id="needs-info"
                  checked={needsInfoCheck}
                  onChange={(e) => setNeedsInfoCheck(e.target.checked)}
                  className="w-4 h-4 rounded border-black/20"
                />
                <label htmlFor="needs-info" className="text-xs font-bold">
                  Needs more reproduction info / clarification from author
                </label>
              </div>

              <button
                onClick={handleSubmitTriage}
                className="w-full py-3 px-4 bg-black dark:bg-white text-white dark:text-black rounded-xl font-bold text-sm hover:opacity-90 transition-opacity flex items-center justify-center gap-2"
              >
                <CheckCircle2 className="w-4 h-4" />
                Submit Diagnosis
              </button>
            </div>
          ) : (
            <div className="space-y-4 pt-4 border-t border-black/10 dark:border-[#2E2924]">
              <div className="p-4 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-900 space-y-3">
                <div className="flex items-center gap-2 text-amber-800 dark:text-amber-300 font-black text-xs uppercase tracking-wider">
                  <Lightbulb className="w-4 h-4" />
                  Maintainer Explanation
                </div>
                <p className="text-xs leading-relaxed">
                  {scenario.explanation}
                </p>
                <div className="pt-2 border-t border-amber-200/50 dark:border-amber-900/50">
                  <span className="text-[10px] font-bold uppercase tracking-wider block mb-1 text-amber-700 dark:text-amber-400">
                    Recommended Reply:
                  </span>
                  <p className="text-xs italic bg-white dark:bg-black/40 p-2.5 rounded-lg border border-amber-200/50 dark:border-amber-900/50">
                    "{scenario.recommendedReply}"
                  </p>
                </div>
              </div>

              <button
                onClick={handleNextScenario}
                className="w-full py-3 px-4 bg-amber-500 hover:bg-amber-600 text-white rounded-xl font-bold text-sm transition-colors flex items-center justify-center gap-2"
              >
                Next Scenario
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}    </div>
      </main>
    </div>
  );
}    </div>

        {/* Issue Card */}
        <div className="bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2E2924] rounded-2xl p-6 sm:p-8 space-y-6 shadow-sm">
          <div className="flex items-start justify-between gap-4">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2 text-xs font-bold text-slate-500">
                <span className="bg-slate-100 dark:bg-slate-800 px-2.5 py-1 rounded-md text-slate-700 dark:text-slate-300">
                  #{scenario.id}
                </span>
                <span>opened by @{scenario.author}</span>
              </div>
              <h2 className="text-lg sm:text-xl font-black">{scenario.title}</h2>
            </div>
          </div>

          <div className="bg-[#FDFBF7] dark:bg-[#0E0D0B] border border-black/10 dark:border-[#2E2924] rounded-xl p-4 text-sm leading-relaxed text-slate-700 dark:text-slate-300">
            {scenario.body}
          </div>

          {/* Triage Form */}
          <div className="space-y-4 pt-4 border-t border-black/10 dark:border-[#2E2924]">
            <h3 className="text-xs font-black uppercase tracking-wider text-slate-500">
              Triage Assessment
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-bold text-slate-600 dark:text-slate-400 mb-1.5">
                  Issue Type
                </label>
                <select
                  value={selectedType}
                  onChange={(e) => setSelectedType(e.target.value)}
                  disabled={feedbackSubmitted}
                  className="w-full bg-[#FDFBF7] dark:bg-[#0E0D0B] border-2 border-black/10 dark:border-[#2E2924] rounded-xl px-3 py-2 text-sm font-bold focus:outline-none focus:border-amber-500 transition-colors"
                >
                  <option value="">-- Select type --</option>
                  <option value="bug">Bug</option>
                  <option value="feature">Feature</option>
                  <option value="documentation">Documentation</option>
                  <option value="security">Security</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-600 dark:text-slate-400 mb-1.5">
                  Severity Level
                </label>
                <select
                  value={selectedSeverity}
                  onChange={(e) => setSelectedSeverity(e.target.value)}
                  disabled={feedbackSubmitted}
                  className="w-full bg-[#FDFBF7] dark:bg-[#0E0D0B] border-2 border-black/10 dark:border-[#2E2924] rounded-xl px-3 py-2 text-sm font-bold focus:outline-none focus:border-amber-500 transition-colors"
                >
                  <option value="">-- Select severity --</option>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="critical">Critical</option>
                </select>
              </div>
            </div>

            <div className="flex items-center gap-3 pt-2">
              <input
                type="checkbox"
                id="needsInfo"
                checked={needsInfoCheck}
                onChange={(e) => setNeedsInfoCheck(e.target.checked)}
                disabled={feedbackSubmitted}
                className="w-4 h-4 rounded border-slate-300 text-amber-500 focus:ring-amber-500"
              />
              <label htmlFor="needsInfo" className="text-xs font-bold text-slate-700 dark:text-slate-300 cursor-pointer">
                Needs more info / reproduction steps before work can start
              </label>
            </div>

            {!feedbackSubmitted ? (
              <button
                onClick={handleSubmitTriage}
                className="w-full bg-black dark:bg-white text-white dark:text-black font-bold py-3 rounded-xl hover:bg-slate-800 dark:hover:bg-slate-200 transition-colors text-sm shadow-sm"
              >
                Submit Triage Diagnosis
              </button>
            ) : (
              <div className="space-y-4 pt-4 border-t border-black/10 dark:border-[#2E2924] animate-fadeIn">
                <div className="bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-900/50 rounded-xl p-4 space-y-2">
                  <div className="flex items-center gap-2 text-amber-800 dark:text-amber-300 font-bold text-xs uppercase tracking-wider">
                    <Lightbulb className="w-4 h-4" />
                    Maintainer Explanation
                  </div>
                  <p className="text-sm text-slate-700 dark:text-slate-300 leading-relaxed">
                    {scenario.explanation}
                  </p>
                  <div className="pt-2">
                    <span className="text-xs font-bold text-slate-500 block mb-1">Recommended Maintainer Response:</span>
                    <div className="bg-white dark:bg-[#151411] border border-amber-200 dark:border-amber-900/30 rounded-lg p-3 text-xs font-mono text-slate-800 dark:text-slate-200">
                      {scenario.recommendedReply}
                    </div>
                  </div>
                </div>

                <button
                  onClick={handleNextScenario}
                  className="w-full bg-amber-500 hover:bg-amber-600 text-white font-bold py-3 rounded-xl transition-colors text-sm flex items-center justify-center gap-2 shadow-sm"
                >
                  Next Scenario <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            )}
          </div>
        </div>
          <div className="w-48 bg-slate-200 dark:bg-slate-800 h-2 rounded-full overflow-hidden">
            <div
              className="bg-amber-500 h-full transition-all duration-300"
              style={{
                width: `${((scenarioIndex + 1) / TRIAGE_SCENARIOS.length) * 100}%`,
              }}
            />
          </div>
        </div>

        {/* Scenario Card */}
        <div className="bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2E2924] rounded-2xl p-6 sm:p-8 space-y-6 shadow-sm">
          <div className="flex items-start justify-between gap-4">
            <div>
              <span className="inline-flex items-center gap-1 text-[11px] font-black uppercase tracking-wider bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 px-2.5 py-1 rounded-md mb-2">
                <Tag className="w-3 h-3 text-amber-500" />
                Issue #{scenario.id}
              </span>
              <h2 className="text-lg sm:text-xl font-black">
                {scenario.title}
              </h2>
            </div>
            <span className="text-xs font-bold text-slate-500 dark:text-slate-400 bg-slate-100 dark:bg-slate-800 px-3 py-1 rounded-lg">
              Opened by @{scenario.author}
            </span>
          </div>

          <div className="bg-slate-50 dark:bg-[#0E0D0B] p-4 rounded-xl border border-black/5 dark:border-[#2E2924] text-sm text-slate-700 dark:text-slate-300">
            {scenario.body}
          </div>

          {!feedbackSubmitted ? (
            <div className="space-y-6 pt-2">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-black uppercase tracking-wider mb-2 text-slate-600 dark:text-slate-400">
                    Issue Type
                  </label>
                  <select
                    value={selectedType}
                    onChange={(e) => setSelectedType(e.target.value)}
                    className="w-full bg-slate-50 dark:bg-[#0E0D0B] border-2 border-black/10 dark:border-[#2E2924] rounded-xl px-3 py-2.5 text-sm font-bold focus:outline-none focus:border-amber-500"
                  >
                    <option value="">Select type...</option>
                    <option value="bug">Bug</option>
                    <option value="feature">Feature Request</option>
                    <option value="documentation">Documentation</option>
                    <option value="security">Security</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-black uppercase tracking-wider mb-2 text-slate-600 dark:text-slate-400">
                    Severity
                  </label>
                  <select
                    value={selectedSeverity}
                    onChange={(e) => setSelectedSeverity(e.target.value)}
                    className="w-full bg-slate-50 dark:bg-[#0E0D0B] border-2 border-black/10 dark:border-[#2E2924] rounded-xl px-3 py-2.5 text-sm font-bold focus:outline-none focus:border-amber-500"
                  >
                    <option value="">Select severity...</option>
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="critical">Critical</option>
                  </select>
                </div>
              </div>

              <div className="flex items-center gap-3 pt-2">
                <input
                  type="checkbox"
                  id="needs-info"
                  checked={needsInfoCheck}
                  onChange={(e) => setNeedsInfoCheck(e.target.checked)}
                  className="w-4 h-4 text-amber-500 rounded border-slate-300 focus:ring-amber-500"
                />
                <label
                  htmlFor="needs-info"
                  className="text-xs font-bold text-slate-700 dark:text-slate-300 cursor-pointer"
                >
                  This issue lacks enough reproduction info and needs clarification
                </label>
              </div>

              <button
                onClick={handleSubmitTriage}
                className="w-full bg-amber-500 hover:bg-amber-600 text-black font-black uppercase tracking-wider py-3 rounded-xl transition-colors shadow-sm flex items-center justify-center gap-2"
              >
                Submit Triage Assessment
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          ) : (
            <div className="space-y-6 pt-2 border-t border-black/10 dark:border-[#2E2924]">
              <div className="bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-800/60 rounded-xl p-4 space-y-3">
                <div className="flex items-center gap-2 text-amber-800 dark:text-amber-300 font-black text-xs uppercase tracking-wider">
                  <Lightbulb className="w-4 h-4" />
                  Maintainer Feedback & Explanation
                </div>
                <p className="text-sm text-slate-700 dark:text-slate-300">
                  {scenario.explanation}
                </p>
                <div className="text-xs font-bold text-slate-600 dark:text-slate-400 space-y-1 pt-2 border-t border-amber-200 dark:border-amber-900">
                  <div>
                    Expected Type: <span className="font-black uppercase text-amber-700 dark:text-amber-400">{scenario.correctType}</span> (You chose: {selectedType})
                  </div>
                  <div>
                    Expected Severity: <span className="font-black uppercase text-amber-700 dark:text-amber-400">{scenario.correctSeverity}</span> (You chose: {selectedSeverity})
                  </div>
                </div>
              </div>

              <div className="bg-slate-50 dark:bg-[#0E0D0B] border border-black/5 dark:border-[#2E2924] rounded-xl p-4 space-y-2">
                <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-500">
                  <MessageSquare className="w-4 h-4" />
                  Recommended Maintainer Reply
                </div>
                <div className="bg-white dark:bg-[#151411] p-3 rounded-lg border border-black/5 dark:border-[#2E2924] text-xs font-mono text-slate-800 dark:text-slate-200">
                  {scenario.recommendedReply}
                </div>
              </div>

              <button
                onClick={handleNextScenario}
                className="w-full bg-black hover:bg-slate-800 dark:bg-white dark:hover:bg-slate-200 text-white dark:text-black font-black uppercase tracking-wider py-3 rounded-xl transition-colors shadow-sm flex items-center justify-center gap-2"
              >
                {scenarioIndex < TRIAGE_SCENARIOS.length - 1 ? (
                  <>
                    Next Scenario
                    <ArrowRight className="w-4 h-4" />
                  </>
                ) : (
                  <>
                    Complete Practice
                    <CheckCircle2 className="w-4 h-4 text-green-500" />
                  </>
                )}
              </button>
            </div>
          )}
        </div>      <div className="flex gap-1">
            {TRIAGE_SCENARIOS.map((_, i) => (
              <div
                key={i}
                className={`w-6 h-2 rounded-full transition-colors ${
                  i === scenarioIndex
                    ? "bg-amber-500"
                    : i < scenarioIndex
                      ? "bg-slate-300 dark:bg-slate-700"
                      : "bg-slate-100 dark:bg-slate-800"
                }`}
              />
            ))}
          </div>
        </div>

        {/* Issue Card */}
        <div className="bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2E2924] rounded-2xl p-6 shadow-sm space-y-4">
          <div className="flex items-start justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2 text-xs font-bold text-slate-500">
                <span className="bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded font-mono">
                  #{scenario.id}
                </span>
                <span>opened by @{scenario.author}</span>
              </div>
              <h2 className="text-lg font-black text-slate-900 dark:text-white">
                {scenario.title}
              </h2>
            </div>
          </div>
          <p className="text-sm text-slate-700 dark:text-slate-300 bg-[#FDFBF7] dark:bg-[#0E0D0B] p-4 rounded-xl border border-black/5 dark:border-white/5">
            {scenario.body}
          </p>
        </div>

        {/* Triage Decision Form */}
        <div className="bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2E2924] rounded-2xl p-6 shadow-sm space-y-6">
          <h3 className="text-sm font-black uppercase tracking-wider text-slate-900 dark:text-white flex items-center gap-2">
            <Filter className="w-4 h-4 text-amber-500" />
            Your Triage Decision
          </h3>

          <div className="grid sm:grid-cols-2 gap-6">
            {/* Issue Type */}
            <div className="space-y-2">
              <label className="text-xs font-bold uppercase tracking-wider text-slate-600 dark:text-slate-400 block">
                1. Issue Type
              </label>
              <div className="grid grid-cols-2 gap-2">
                {(['bug', 'feature', 'documentation', 'security'] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    disabled={feedbackSubmitted}
                    onClick={() => setSelectedType(t)}
                    className={`px-3 py-2 text-xs font-bold rounded-xl border-2 text-left capitalize transition-all ${
                      selectedType === t
                        ? "border-amber-500 bg-amber-50 dark:bg-amber-950/40 text-amber-900 dark:text-amber-200"
                        : "border-slate-200 dark:border-slate-800 hover:border-slate-300"
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>

            {/* Severity */}
            <div className="space-y-2">
              <label className="text-xs font-bold uppercase tracking-wider text-slate-600 dark:text-slate-400 block">
                2. Severity Level
              </label>
              <div className="grid grid-cols-2 gap-2">
                {(['low', 'medium', 'high', 'critical'] as const).map((s) => (
                  <button
                    key={s}
                    type="button"
                    disabled={feedbackSubmitted}
                    onClick={() => setSelectedSeverity(s)}
                    className={`px-3 py-2 text-xs font-bold rounded-xl border-2 text-left capitalize transition-all ${
                      selectedSeverity === s
                        ? "border-amber-500 bg-amber-50 dark:bg-amber-950/40 text-amber-900 dark:text-amber-200"
                        : "border-slate-200 dark:border-slate-800 hover:border-slate-300"
                    }`}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Needs Repro Checkbox */}
          <div className="pt-2">
            <label className="flex items-center gap-3 cursor-pointer select-none">
              <input
                type="checkbox"
                disabled={feedbackSubmitted}
                checked={needsInfoCheck}
                onChange={(e) => setNeedsInfoCheck(e.target.checked)}
                className="w-4 h-4 rounded border-slate-300 text-amber-600 focus:ring-amber-500"
              />
              <span className="text-xs font-bold text-slate-700 dark:text-slate-300">
                Needs more reproduction steps / information from author
              </span>
            </label>
          </div>

          {/* Submit / Next */}
          <div className="pt-4 flex items-center justify-between border-t border-slate-100 dark:border-slate-800">
            {!feedbackSubmitted ? (
              <button
                type="button"
                onClick={handleSubmitTriage}
                className="px-6 py-2.5 rounded-xl bg-amber-500 hover:bg-amber-600 text-white font-bold text-xs uppercase tracking-wider transition-colors shadow-sm"
              >
                Submit Triage Decision
              </button>
            ) : (
              <button
                type="button"
                onClick={handleNextScenario}
                className="px-6 py-2.5 rounded-xl bg-black dark:bg-white text-white dark:text-black font-bold text-xs uppercase tracking-wider transition-colors flex items-center gap-2"
              >
                Next Scenario
                <ArrowRight className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>

        {/* Feedback Section */}
        {feedbackSubmitted && (
          <div className="bg-white dark:bg-[#151411] border-2 border-amber-500/30 rounded-2xl p-6 shadow-sm space-y-4 animate-in fade-in duration-300">
            <div className="flex items-center gap-2 text-amber-600 dark:text-amber-400 font-black text-sm uppercase tracking-wider">
              <Lightbulb className="w-4 h-4" />
              Maintainer Feedback & Explanation
            </div>

            <div className="grid sm:grid-cols-2 gap-4 text-xs font-medium">
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-1">
                <span className="text-slate-400 font-bold block">Your Answer vs Correct:</span>
                <div className="flex items-center gap-2">
                  <span className={selectedType === scenario.correctType ? "text-emerald-600 font-bold" : "text-rose-600 font-bold line-through"}>
                    {selectedType || "none"}
                  </span>
                  <ArrowRight className="w-3 h-3 text-slate-400" />
                  <span className="text-slate-900 dark:text-white font-bold">
                    {scenario.correctType}
                  </span>
                </div>
              </div>

              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 space-y-1">
                <span className="text-slate-400 font-bold block">Severity vs Correct:</span>
                <div className="flex items-center gap-2">
                  <span className={selectedSeverity === scenario.correctSeverity ? "text-emerald-600 font-bold" : "text-rose-600 font-bold line-through"}>
                    {selectedSeverity || "none"}
                  </span>
                  <ArrowRight className="w-3 h-3 text-slate-400" />
                  <span className="text-slate-900 dark:text-white font-bold">
                    {scenario.correctSeverity}
                  </span>
                </div>
              </div>
            </div>

            <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
              {scenario.explanation}
            </p>

            <div className="space-y-2 pt-2">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <MessageSquare className="w-3.5 h-3.5" />
                Recommended Maintainer Reply:
              </span>
              <div className="p-3 rounded-xl bg-[#FDFBF7] dark:bg-[#0E0D0B] border border-black/5 dark:border-white/5 font-mono text-xs text-slate-800 dark:text-slate-200">
                {scenario.recommendedReply}
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
          <span className="text-xs font-mono text-slate-500">
            Real-world Open Source Triage
          </span>
        </div>

        {/* Incoming Issue Card */}
        <div className="bg-white dark:bg-[#151411] border-2 border-black dark:border-[#2E2924] rounded-2xl p-6 shadow-card-sm space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg sm:text-xl font-black text-slate-900 dark:text-white">
              {scenario.title}
            </h2>
            <span className="text-xs font-mono text-slate-400">
              by @{scenario.author}
            </span>
          </div>

          <div className="bg-slate-50 dark:bg-[#0F0E0C] border border-black/10 dark:border-[#2E2924] rounded-xl p-4 text-xs font-mono leading-relaxed text-slate-700 dark:text-slate-300">
            {scenario.body}
          </div>
        </div>

        {/* Triage Decision Form */}
        <div className="bg-white dark:bg-[#151411] border-2 border-black dark:border-[#2E2924] rounded-2xl p-6 shadow-card-sm space-y-6">
          <h3 className="text-xs font-black uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
            <Filter className="w-3.5 h-3.5 text-amber-500" />
            Your Triage Diagnosis
          </h3>

          {/* Issue Classification Type */}
          <div>
            <label className="text-xs font-bold block mb-2 text-slate-800 dark:text-slate-200">
              1. Classify Issue Type:
            </label>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {[
                { id: "bug", label: "🐛 Bug Report" },
                { id: "feature", label: "✨ Feature Request" },
                { id: "documentation", label: "📚 Documentation" },
                { id: "security", label: "🔒 Security Vulnerability" },
              ].map((t) => (
                <button
                  key={t.id}
                  onClick={() => setSelectedType(t.id)}
                  disabled={feedbackSubmitted}
                  className={`px-3 py-2 text-xs font-bold rounded-xl border transition-all ${
                    selectedType === t.id
                      ? "bg-amber-400 text-black border-black shadow-sm"
                      : "bg-slate-50 dark:bg-[#1E1C18] border-black/15 text-slate-700 dark:text-slate-300 hover:border-amber-400"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>

          {/* Severity Level */}
          <div>
            <label className="text-xs font-bold block mb-2 text-slate-800 dark:text-slate-200">
              2. Estimate Severity / Priority:
            </label>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {[
                { id: "low", label: "Low (Cosmetic / Minor)" },
                { id: "medium", label: "Medium (Broken Feature)" },
                { id: "high", label: "High (Blocking)" },
                { id: "critical", label: "Critical (Security / Data)" },
              ].map((s) => (
                <button
                  key={s.id}
                  onClick={() => setSelectedSeverity(s.id)}
                  disabled={feedbackSubmitted}
                  className={`px-3 py-2 text-xs font-bold rounded-xl border transition-all ${
                    selectedSeverity === s.id
                      ? "bg-amber-400 text-black border-black shadow-sm"
                      : "bg-slate-50 dark:bg-[#1E1C18] border-black/15 text-slate-700 dark:text-slate-300 hover:border-amber-400"
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>

          {/* Missing Info Checkbox */}
          <div className="flex items-center gap-2 pt-2">
            <input
              type="checkbox"
              id="needsRepro"
              checked={needsInfoCheck}
              onChange={(e) => setNeedsInfoCheck(e.target.checked)}
              disabled={feedbackSubmitted}
              className="w-4 h-4 rounded border-black accent-amber-400"
            />
            <label htmlFor="needsRepro" className="text-xs font-bold cursor-pointer">
              Requires more reproduction details from the author before assigning
            </label>
          </div>

          {/* Submit Action */}
          {!feedbackSubmitted ? (
            <div className="pt-2 flex justify-end">
              <button
                onClick={handleSubmitTriage}
                className="px-6 py-3 bg-amber-400 hover:bg-amber-300 text-black border-2 border-black font-black text-xs rounded-xl shadow-card-sm transition-all"
              >
                Submit Triage Decision
              </button>
            </div>
          ) : (
            <div className="space-y-4 pt-4 border-t border-black/10 dark:border-[#2E2924] animate-in fade-in duration-200">
              <div className="p-4 bg-amber-50 dark:bg-[#1A1815] border-2 border-amber-400 rounded-xl space-y-2 text-xs leading-relaxed">
                <p className="font-black text-slate-900 dark:text-white">
                  💡 Maintainer Explanation:
                </p>
                <p className="text-slate-700 dark:text-slate-300">{scenario.explanation}</p>
                <div className="pt-2">
                  <p className="font-bold text-[11px] uppercase tracking-wider text-slate-500">
                    Recommended Maintainer Reply:
                  </p>
                  <p className="font-mono text-[11px] bg-white/70 dark:bg-black/50 p-2.5 rounded-lg border border-black/10 mt-1">
                    "{scenario.recommendedReply}"
                  </p>
                </div>
              </div>

              <div className="flex justify-end">
                {scenarioIndex < TRIAGE_SCENARIOS.length - 1 ? (
                  <button
                    onClick={handleNextScenario}
                    className="px-6 py-3 bg-amber-400 hover:bg-amber-300 text-black border-2 border-black font-black text-xs rounded-xl shadow-card-sm transition-all flex items-center gap-2"
                  >
                    <span>Next Scenario</span>
                    <ArrowRight className="w-4 h-4" />
                  </button>
                ) : (
                  <Link
                    to="/dashboard"
                    className="px-6 py-3 bg-amber-400 hover:bg-amber-300 text-black border-2 border-black font-black text-xs rounded-xl shadow-card-sm transition-all"
                  >
                    Back to Dashboard
                  </Link>
                )}
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
