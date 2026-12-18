import React, { useRef, useState } from 'react';
import DockerfileLinterSection, {
  LintIssue,
} from '../components/docker/DockerfileLinter';
import { getLineRange, getLineSnippet } from '../components/docker/dockerfileLinterUtils';

type LintSeverity = 'Error' | 'Warning' | 'Convention';

interface BaseLintIssue {
  severity: LintSeverity;
  line: number;
  message: string;
  rule: string;
}

const initialDockerfile = [
  'FROM ubuntu:latest',
  'RUN apt-get update && apt-get install -y git',
  'CMD ["echo", "Hello Workspace"]',
].join('\n');

const initialLintResults: BaseLintIssue[] = [
  {
    severity: 'Error',
    line: 1,
    message: 'Specify a strict semantic tag version instead of relying on "latest".',
    rule: 'dl-base-tag-latest',
  },
  {
    severity: 'Warning',
    line: 2,
    message: 'Clean apt-get caches using "rm -rf /var/lib/apt/lists/*" on the same layer to eliminate bloat.',
    rule: 'dl-run-clean-cache',
  },
  {
    severity: 'Warning',
    line: 2,
    message: 'Avoid pinless application downloads. Append package version descriptors.',
    rule: 'dl-run-version-pin',
  },
  {
    severity: 'Convention',
    line: 3,
    message: 'Use JSON array configurations instead of bare executable strings for CMD.',
    rule: 'dl-cmd-json',
  },
];



export function DockerfileLinterPage() {
  const [dockerfileContent, setDockerfileContent] = useState(initialDockerfile);
  const editorRef = useRef<HTMLTextAreaElement>(null);

  const lintResults: (LintIssue & { severity: LintSeverity })[] =
    dockerfileContent === initialDockerfile
      ? initialLintResults.map((issue) => ({
          ...issue,
          snippet: getLineSnippet(dockerfileContent, issue.line),
        }))
      : [];

  const errors = lintResults.filter((issue) => issue.severity === 'Error');
  const warnings = lintResults.filter((issue) => issue.severity === 'Warning');
  const conventions = lintResults.filter((issue) => issue.severity === 'Convention');

  const handleIssueClick = (lineNumber: number) => {
    if (dockerfileContent !== initialDockerfile) return;
    const editor = editorRef.current;

    if (!editor) return;

    const range = getLineRange(dockerfileContent, lineNumber);

    if (!range) return;

    editor.focus();
    editor.setSelectionRange(range.start, range.end);

    const lineHeight = Number.parseFloat(getComputedStyle(editor).lineHeight) || 20;
    editor.scrollTop = (lineNumber - 1) * lineHeight;
  };

  return (
    <div className="min-h-screen bg-slate-950 text-white p-6 max-w-5xl mx-auto">
      <header className="mb-6">
        <h1 className="text-xl font-bold tracking-tight">
          Dockerfile Optimization Engine
        </h1>
        <p className="text-xs text-slate-400 mt-1">
          Submit your build layers to scrub context sizes and isolate credential leaks.
        </p>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        <section className="bg-slate-900 border border-slate-800 rounded-xl p-4">
          <textarea
            ref={editorRef}
            value={dockerfileContent}
            onChange={(event) => setDockerfileContent(event.target.value)}
            aria-label="Dockerfile editor"
            spellCheck={false}
            className="w-full h-80 bg-slate-950 font-mono text-xs leading-5 text-slate-200 p-3 border border-slate-800 rounded-lg outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none whitespace-pre overflow-auto"
          />
        </section>

        <section className="space-y-2">
          <DockerfileLinterSection
            title="Critical Security & Build Errors"
            severity="Error"
            issues={errors}
            onIssueClick={handleIssueClick}
          />

          <DockerfileLinterSection
            title="Optimization Warnings"
            severity="Warning"
            issues={warnings}
            onIssueClick={handleIssueClick}
          />

          <DockerfileLinterSection
            title="Style & Convention Violations"
            severity="Convention"
            issues={conventions}
            onIssueClick={handleIssueClick}
          />
        </section>
      </div>
    </div>
  );
}

export default DockerfileLinterPage;

