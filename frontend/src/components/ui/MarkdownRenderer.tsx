import React, { useEffect, useState } from "react";
import { GlossaryTerm } from "./GlossaryTerm";
import { GlossaryDrawer } from "./GlossaryDrawer";
import {
  loadGlossary,
  splitTextWithGlossary,
  type GlossaryEntry,
} from "../../lib/glossary";
import DOMPurify from "dompurify";
import {
  commentBlockRegistry,
  lessonBlockRegistry,
  renderLessonBlocks,
  safeLinkHref,
  type LessonBlockRegistry,
} from "./lessonBlocks";

const CURRICULUM_SANITIZE_CONFIG = {
  ALLOWED_TAGS: [
    "b",
    "i",
    "em",
    "strong",
    "a",
    "img",
    "p",
    "div",
    "span",
    "code",
    "pre",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "ul",
    "ol",
    "li",
    "blockquote",
    "hr",
    "br",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
  ],
  KEEP_CONTENT: true,
} satisfies DOMPurify.Config;

const COMMENT_SANITIZE_CONFIG = {
  ALLOWED_TAGS: ["b", "i", "code", "pre", "blockquote", "a"],
  ALLOWED_ATTR: ["href", "rel"],
  ALLOWED_URI_REGEXP: /^(?:https?:\/\/|mailto:|\/(?!\/)|#)/i,
  KEEP_CONTENT: true,
} satisfies DOMPurify.Config;

type InlineToken =
  | { type: "text"; value: string }
  | { type: "bold"; value: string }
  | { type: "code"; value: string }
  | { type: "link"; label: string; href: string };

function findBalancedDelimiter(
  text: string,
  openIdx: number,
  openChar: string,
  closeChar: string,
): number {
  let depth = 0;
  for (let i = openIdx; i < text.length; i++) {
    if (text[i] === "\\" && i + 1 < text.length) {
      i++;
      continue;
    }
    if (text[i] === openChar) depth++;
    else if (text[i] === closeChar) {
      depth--;
      if (depth === 0) return i;
    }
  }
  return -1;
}

/** Tokenizes inline markdown (`code`, **bold**, and [label](href)) with balanced brackets/parens. */
function tokenizeInline(text: string): InlineToken[] {
  const tokens: InlineToken[] = [];
  let textStart = 0;
  let i = 0;

  const flushText = (end: number) => {
    if (end > textStart) {
      tokens.push({ type: "text", value: text.slice(textStart, end) });
    }
  };

  while (i < text.length) {
    if (text[i] === "`") {
      const closeIdx = text.indexOf("`", i + 1);
      if (closeIdx !== -1) {
        flushText(i);
        tokens.push({ type: "code", value: text.slice(i + 1, closeIdx) });
        i = closeIdx + 1;
        textStart = i;
        continue;
      }
    }

    if (text.startsWith("**", i)) {
      const closeIdx = text.indexOf("**", i + 2);
      if (closeIdx !== -1) {
        flushText(i);
        tokens.push({ type: "bold", value: text.slice(i + 2, closeIdx) });
        i = closeIdx + 2;
        textStart = i;
        continue;
      }
    }

    if (text[i] === "!" && text[i + 1] === "[") {
      const bracketEnd = findBalancedDelimiter(text, i + 1, "[", "]");
      if (bracketEnd !== -1 && text[bracketEnd + 1] === "(") {
        const parenEnd = findBalancedDelimiter(text, bracketEnd + 1, "(", ")");
        if (parenEnd !== -1) {
          flushText(i);
          tokens.push({
            type: "text",
            value: text.slice(i + 2, bracketEnd),
          });
          i = parenEnd + 1;
          textStart = i;
          continue;
        }
      }
    }

    if (text[i] === "[") {
      const bracketEnd = findBalancedDelimiter(text, i, "[", "]");
      if (bracketEnd !== -1 && text[bracketEnd + 1] === "(") {
        const parenEnd = findBalancedDelimiter(text, bracketEnd + 1, "(", ")");
        if (parenEnd !== -1) {
          flushText(i);
          tokens.push({
            type: "link",
            label: text.slice(i + 1, bracketEnd),
            href: text.slice(bracketEnd + 2, parenEnd),
          });
          i = parenEnd + 1;
          textStart = i;
          continue;
        }
      }
    }

    i++;
  }

  flushText(text.length);
  return tokens;
}

interface MarkdownRendererProps {
  content: string;
  /** For testing purposes, allows overriding the glossary loading function. */
  loadGlossaryFn?: () => Promise<GlossaryEntry[]>;
  glossarySearchQuery?: string;
  /** Block handlers to use instead of the shared `lessonBlockRegistry` (for tests and previews). */
  registry?: LessonBlockRegistry;
  /** Use `"comment"` for user-submitted comments to enforce strict DOMPurify + block rules. */
  variant?: "curriculum" | "comment";
}

export function MarkdownRenderer({
  content,
  loadGlossaryFn = loadGlossary,
  glossarySearchQuery,
  registry,
  variant = "curriculum",
}: MarkdownRendererProps) {
  const effectiveRegistry =
    registry ??
    (variant === "comment" ? commentBlockRegistry : lessonBlockRegistry);
  const sanitizeConfig =
    variant === "comment"
      ? COMMENT_SANITIZE_CONFIG
      : CURRICULUM_SANITIZE_CONFIG;
  const sanitizedContent = DOMPurify.sanitize(content, sanitizeConfig);
  const [glossary, setGlossary] = useState<GlossaryEntry[]>([]);
  const [activeTerm, setActiveTerm] = useState<GlossaryEntry | null>(null);

  useEffect(() => {
    let cancelled = false;
    loadGlossaryFn()
      .then((terms) => {
        if (!cancelled) setGlossary(terms);
      })
      .catch(() => {
        if (!cancelled) setGlossary([]);
      });
    return () => {
      cancelled = true;
    };
  }, [loadGlossaryFn]);

  const renderedTermIds = new Set<string>();

  const renderGlossaryText = (
    text: string,
    keyPrefix: string,
  ): React.ReactNode[] => {
    if (!glossary.length) return [text];
    return splitTextWithGlossary(text, glossary).map((seg, i) => {
      if (seg.type === "text") {
        return (
          <React.Fragment key={`${keyPrefix}-t-${i}`}>
            {seg.value}
          </React.Fragment>
        );
      }

      // If term already rendered, just show text
      if (renderedTermIds.has(seg.entry.id)) {
        return (
          <span key={`${keyPrefix}-g-${i}-${seg.entry.id}`}>{seg.value}</span>
        );
      }

      // Otherwise, render the term and mark it as seen
      renderedTermIds.add(seg.entry.id);
      return (
        <GlossaryTerm
          key={`${keyPrefix}-g-${i}-${seg.entry.id}`}
          entry={seg.entry}
          onOpen={setActiveTerm}
          query={glossarySearchQuery}
        >
          {seg.value}
        </GlossaryTerm>
      );
    });
  };

  // Helper to parse inline formats: bold, inline code, links
  // Inline code is never glossarized (avoids false positives).
  const parseInline = (text: string, allowLinks = true): React.ReactNode[] => {
    const tokens = tokenizeInline(text);

    return tokens.flatMap<React.ReactNode>((token, i) => {
      if (token.type === "bold") {
        return [
          <strong key={i} className="font-extrabold text-black dark:text-white">
            {renderGlossaryText(token.value, `b${i}`)}
          </strong>,
        ];
      }
      if (token.type === "code") {
        return [
          <code
            key={i}
            className="font-mono text-sm bg-surface-low border border-black/20 rounded px-1.5 py-0.5 text-primary dark:bg-black/45 dark:border-[#2e2924]"
          >
            {token.value}
          </code>,
        ];
      }
      if (token.type === "link") {
        const safeHref = safeLinkHref(token.href);
        if (!allowLinks) {
          // Neutralize nested link syntax inside an outer link label without nesting <a> tags.
          const nestedNodes = parseInline(token.label, false);
          return safeHref === "#"
            ? nestedNodes
            : [...nestedNodes, ` (${safeHref})`];
        }
        return [
          <a
            key={i}
            href={safeHref}
            target="_blank"
            rel="noopener noreferrer"
            className="text-primary underline font-bold hover:text-accent transition-colors"
          >
            {parseInline(token.label, false)}
          </a>,
        ];
      }
      return renderGlossaryText(token.value, `p${i}`);
    });
  };

  // Each line is handed to the registered block handlers (see ./lessonBlocks)
  const blocks = renderLessonBlocks(
    sanitizedContent.split("\n"),
    parseInline,
    effectiveRegistry,
  );

  return (
    <div className="space-y-2">
      {blocks}
      <GlossaryDrawer entry={activeTerm} onClose={() => setActiveTerm(null)} />
    </div>
  );
}
