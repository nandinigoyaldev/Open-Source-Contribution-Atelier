import { AlertTriangle, Check, Copy, Download, FileCode } from "lucide-react";
import { normalizeEnvKey, partitionDuplicateEnvKeys } from "../envTemplates";
import type { EnvTarget } from "../config";

interface PreviewPanelProps {
  warnings: string[];
  quoteIssues: string[];
  backendDuplicateKeys: string[];
  frontendDuplicateKeys: string[];
  customDuplicateKeys?: string[];
  activeTab: EnvTarget;
  onTabChange: (tab: EnvTarget) => void;
  backendEnv: string;
  frontendEnv: string;
  copiedBackend: boolean;
  copiedFrontend: boolean;
  onCopy: (target: EnvTarget) => void;
  onDownload: (target: EnvTarget) => void;
}

export function PreviewPanel({
  warnings,
  quoteIssues,
  backendDuplicateKeys,
  frontendDuplicateKeys,
  customDuplicateKeys = [],
  activeTab,
  onTabChange,
  backendEnv,
  frontendEnv,
  copiedBackend,
  copiedFrontend,
  onCopy,
  onDownload,
}: PreviewPanelProps) {
  const duplicateKeys =
    activeTab === "backend" ? backendDuplicateKeys : frontendDuplicateKeys;
  const { mergeableKeys, renameOnlyKeys } = partitionDuplicateEnvKeys(
    duplicateKeys,
    activeTab === "backend" ? customDuplicateKeys : [],
  );
  const duplicateGuidanceParts: string[] = [];
  if (mergeableKeys.length > 0) {
    duplicateGuidanceParts.push(
      `Rename or remove a highlighted row, or merge duplicates into one row for ${mergeableKeys.join(", ")}.`,
    );
  }
  if (renameOnlyKeys.length > 0) {
    duplicateGuidanceParts.push(
      `Rename or remove a highlighted row for ${renameOnlyKeys.join(", ")}.`,
    );
  }
  const duplicateGuidance = duplicateGuidanceParts.join(" ");
  return (
    <div className="lg:col-span-5 flex flex-col gap-5 lg:sticky lg:top-8">
      {/* Warnings Banner if Placeholders detected */}
      {warnings.length > 0 && (
        <div className="p-4 bg-amber-500/10 border-2 border-amber-500/30 rounded-2xl flex flex-col gap-2 text-amber-600 dark:text-amber-400">
          <div className="flex items-center gap-2 font-bold text-xs">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{warnings.length} Placeholder Warning(s) Detected</span>
          </div>
          <ul className="text-[11px] list-disc list-inside space-y-1 opacity-90 font-medium">
            {warnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Quote-escaping warnings: raw quotes break bash / Docker env parsing */}
      {duplicateKeys.length > 0 && (
        <div
          role="alert"
          className="p-4 bg-red-500/10 border-2 border-red-500/40 rounded-2xl flex flex-col gap-2 text-red-700 dark:text-red-300"
        >
          <span className="font-bold text-sm">
            Duplicate key(s): {duplicateKeys.join(", ")}
          </span>
          <p className="text-[11px] opacity-90 font-medium">
            Download is blocked because a later value would silently override an
            earlier one. {duplicateGuidance}
          </p>
        </div>
      )}
      {quoteIssues.length > 0 && (
        <div className="p-4 bg-amber-500/10 border-2 border-amber-500/30 rounded-2xl flex flex-col gap-2 text-amber-600 dark:text-amber-400">
          <div className="flex items-center gap-2 font-bold text-xs">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>
              {quoteIssues.length} value(s) contain an unescaped quote
            </span>
          </div>
          <p className="text-[11px] opacity-90 font-medium">
            {quoteIssues.join(", ")} include a <code>&quot;</code> or{" "}
            <code>&apos;</code>. Wrap the value in single quotes in the{" "}
            <code>.env</code> file (e.g. <code>KEY='value'</code>); if it also
            contains a single quote, use double quotes and escape it as{" "}
            <code>\&quot;</code>.
          </p>
        </div>
      )}

      {/* Live Code Preview Container */}
      <div className="p-5 bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2e2924] rounded-2xl flex flex-col gap-4 shadow-lg">
        <div className="flex items-center justify-between border-b border-black/10 dark:border-[#2e2924] pb-3">
          <div className="flex items-center gap-2">
            <button
              onClick={() => onTabChange("backend")}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-black transition-all ${
                activeTab === "backend"
                  ? "bg-accent text-white shadow-card-sm"
                  : "text-muted hover:text-text"
              }`}
            >
              <FileCode className="w-3.5 h-3.5" /> backend/.env
            </button>
            <button
              onClick={() => onTabChange("frontend")}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-black transition-all ${
                activeTab === "frontend"
                  ? "bg-accent text-white shadow-card-sm"
                  : "text-muted hover:text-text"
              }`}
            >
              <FileCode className="w-3.5 h-3.5" /> frontend/.env
            </button>
          </div>

          <div className="flex items-center gap-1">
            <button
              onClick={() => onCopy(activeTab)}
              className="p-1.5 text-muted hover:text-text rounded-lg hover:bg-black/5 dark:hover:bg-white/5 transition-all"
              title="Copy to Clipboard"
            >
              {activeTab === "backend" && copiedBackend ? (
                <Check className="w-4 h-4 text-green-500" />
              ) : activeTab === "frontend" && copiedFrontend ? (
                <Check className="w-4 h-4 text-green-500" />
              ) : (
                <Copy className="w-4 h-4" />
              )}
            </button>
            <button
              aria-label="Download File"
              onClick={() => onDownload(activeTab)}
              disabled={duplicateKeys.length > 0}
              title={
                duplicateKeys.length > 0
                  ? `Download blocked: duplicate key(s) ${duplicateKeys.join(", ")}. ${duplicateGuidance}`
                  : undefined
              }
              className="p-1.5 text-muted hover:text-text rounded-lg hover:bg-black/5 dark:hover:bg-white/5 transition-all"
            >
              <Download className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Syntax Highlighted Live Output */}
        <div className="relative bg-[#0d0c0a] p-4 rounded-xl border border-black/20 dark:border-[#2e2924] overflow-x-auto max-h-[480px]">
          <pre className="text-xs font-mono text-[#f0ebe2] leading-relaxed whitespace-pre">
            {(activeTab === "backend" ? backendEnv : frontendEnv)
              .split("\n")
              .map((line, index) => {
                const key = line
                  .trim()
                  .match(/^(?:export\s+)?([^=\s]+)\s*=/)?.[1];
                const isDuplicate =
                  key !== undefined &&
                  duplicateKeys.includes(normalizeEnvKey(key));
                return (
                  <span
                    key={index}
                    className={
                      isDuplicate ? "block bg-red-500/25 text-red-100" : "block"
                    }
                  >
                    {line || " "}
                  </span>
                );
              })}
          </pre>
        </div>

        {/* Quick Copy & Download Bar */}
        <div className="grid grid-cols-2 gap-2 pt-1">
          <button
            onClick={() => onCopy(activeTab)}
            className="flex items-center justify-center gap-2 py-2 px-3 bg-surface-low dark:bg-[#1a1714] border border-black/10 dark:border-[#2e2924] rounded-xl text-xs font-bold text-text dark:text-[#f0ebe2] hover:border-accent transition-all"
          >
            <Copy className="w-3.5 h-3.5" /> Copy{" "}
            {activeTab === "backend" ? "Backend" : "Frontend"}
          </button>

          <button
            onClick={() => onDownload(activeTab)}
            disabled={duplicateKeys.length > 0}
            title={
              duplicateKeys.length > 0
                ? `Download blocked: duplicate key(s) ${duplicateKeys.join(", ")}. ${duplicateGuidance}`
                : undefined
            }
            className="flex items-center justify-center gap-2 py-2 px-3 bg-accent text-white rounded-xl text-xs font-bold hover:bg-accent/90 transition-all shadow-card-sm"
          >
            <Download className="w-3.5 h-3.5" /> Download{" "}
            {activeTab === "backend" ? "backend.env" : "frontend.env"}
          </button>
        </div>
      </div>
    </div>
  );
}
