import React, { useEffect, useMemo, useRef, useState } from "react";
import CopyButton from "../CopyButton";
import { getCopyableCode, type LineRange } from "../../../lib/clipboard";

interface CodeSnippetProps {
  code: string;
  /** Lower case fence language, or an empty string when the fence has none. */
  lang: string;
}

interface LineSelection {
  /** Line the selection started on. */
  anchor: number;
  /** Line the selection was last extended to. */
  head: number;
}

function toRange(selection: LineSelection | null): LineRange | null {
  if (!selection) return null;
  return {
    start: Math.min(selection.anchor, selection.head),
    end: Math.max(selection.anchor, selection.head),
  };
}

function describeRange(range: LineRange): string {
  return range.start === range.end
    ? `line ${range.start}`
    : `lines ${range.start}-${range.end}`;
}

/**
 * A fenced code block with a copy button and selectable line numbers.
 *
 * Click a line number to select that line, shift-click (or drag) to select a
 * range. With the keyboard, the arrow keys move between line numbers, Enter or
 * Space selects, Shift with an arrow key extends and Escape clears. The copy
 * button copies the selected lines, or the whole snippet when nothing is
 * selected, and leaves out terminal prompt markers for shell languages.
 */
export function CodeSnippet({ code, lang }: CodeSnippetProps) {
  const lines = useMemo(() => code.split("\n"), [code]);
  const [selection, setSelection] = useState<LineSelection | null>(null);
  const [focusLine, setFocusLine] = useState(1);
  const buttonRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const dragRef = useRef<{ anchor: number; moved: boolean } | null>(null);
  const skipClickRef = useRef(false);

  useEffect(() => {
    const endDrag = () => {
      dragRef.current = null;
    };
    window.addEventListener("mouseup", endDrag);
    return () => window.removeEventListener("mouseup", endDrag);
  }, []);

  const range = toRange(selection);
  const displayLang = lang ? lang.toUpperCase() : "CODE";
  const copyValue = getCopyableCode(code, { language: lang, range });
  const rangeText = range ? describeRange(range) : "";
  const copyLabel = rangeText ? `Copy ${rangeText}` : "Copy code";
  const copiedLabel = rangeText ? `Copied ${rangeText}!` : "Copied code!";

  const selectLine = (line: number, extend: boolean) => {
    setFocusLine(line);
    setSelection((current) => {
      if (extend && current) return { anchor: current.anchor, head: line };
      if (current && current.anchor === line && current.head === line) {
        return null;
      }
      return { anchor: line, head: line };
    });
  };

  const moveFocus = (line: number) => {
    setFocusLine(line);
    buttonRefs.current[line - 1]?.focus();
  };

  const handleMouseDown = (
    event: React.MouseEvent<HTMLButtonElement>,
    line: number,
  ) => {
    skipClickRef.current = false;
    if (event.button !== 0) return;
    // Keep the browser from selecting text while the pointer moves over the gutter.
    event.preventDefault();
    event.currentTarget.focus();
    if (!event.shiftKey) dragRef.current = { anchor: line, moved: false };
  };

  const handleMouseEnter = (line: number) => {
    const drag = dragRef.current;
    if (!drag || (!drag.moved && drag.anchor === line)) return;
    drag.moved = true;
    skipClickRef.current = true;
    setFocusLine(line);
    setSelection({ anchor: drag.anchor, head: line });
  };

  const handleClick = (event: React.MouseEvent, line: number) => {
    if (skipClickRef.current) {
      // The click that ends a drag must not replace the dragged range.
      skipClickRef.current = false;
      return;
    }
    selectLine(line, event.shiftKey);
  };

  const handleKeyDown = (event: React.KeyboardEvent, line: number) => {
    skipClickRef.current = false;

    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const target = Math.min(
        lines.length,
        Math.max(1, line + (event.key === "ArrowDown" ? 1 : -1)),
      );
      moveFocus(target);
      if (event.shiftKey) {
        setSelection((current) => ({
          anchor: current ? current.anchor : line,
          head: target,
        }));
      }
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      selectLine(line, event.shiftKey);
    } else if (event.key === "Escape" && selection) {
      event.preventDefault();
      setSelection(null);
    }
  };

  return (
    <div className="relative my-4 group rounded-2xl border-4 border-black dark:border-[#2e2924] bg-[#1a1510] overflow-hidden shadow-card-sm transition-all hover:shadow-card">
      {/* Header bar with language badge and Copy code button */}
      <div className="flex items-center justify-between gap-3 px-4 py-2.5 bg-[#120f0b] border-b-2 border-black/40 dark:border-[#2e2924]">
        <div className="flex items-center gap-2">
          <span className="inline-block w-2.5 h-2.5 rounded-full bg-[#ffcc00]/80 border border-black/40" />
          <span className="font-mono text-[11px] font-black tracking-wider text-[#ffebc2]/90 bg-black/50 px-2.5 py-0.5 rounded border border-white/10">
            {displayLang}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span
            aria-live="polite"
            data-testid="code-block-selection"
            className="font-mono text-[11px] text-[#ffebc2]/70"
          >
            {rangeText
              ? `${rangeText[0].toUpperCase()}${rangeText.slice(1)} selected`
              : ""}
          </span>
          {range && (
            <button
              type="button"
              onClick={() => setSelection(null)}
              className="rounded border border-white/20 px-2 py-0.5 font-mono text-[11px] text-[#ffebc2]/80 hover:text-[#ffcc00] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#ffcc00]"
            >
              Clear
            </button>
          )}
          <div data-testid="code-block-copy-wrapper">
            <CopyButton
              text={copyValue}
              label={copyLabel}
              copiedLabel={copiedLabel}
            />
          </div>
        </div>
      </div>

      <pre className="w-full overflow-x-auto py-4 pr-4 text-[#ffebc2] font-mono text-sm leading-relaxed">
        <code
          className="block w-max min-w-full"
          role="group"
          aria-label="Code. Use the line numbers to select lines to copy"
        >
          {lines.map((text, index) => {
            const line = index + 1;
            const selected =
              range !== null && line >= range.start && line <= range.end;

            return (
              <span
                key={line}
                data-line={line}
                data-selected={selected ? "true" : undefined}
                className={`flex ${selected ? "bg-[#ffcc00]/15" : ""}`}
              >
                <button
                  type="button"
                  ref={(element) => {
                    buttonRefs.current[index] = element;
                  }}
                  tabIndex={line === focusLine ? 0 : -1}
                  aria-label={`Select line ${line}`}
                  aria-pressed={selected}
                  onMouseDown={(event) => handleMouseDown(event, line)}
                  onMouseEnter={() => handleMouseEnter(line)}
                  onClick={(event) => handleClick(event, line)}
                  onKeyDown={(event) => handleKeyDown(event, line)}
                  className={`w-12 shrink-0 select-none pr-3 text-right cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[#ffcc00] ${
                    selected
                      ? "text-[#ffcc00] font-black"
                      : "text-[#ffebc2]/40 hover:text-[#ffcc00]"
                  }`}
                >
                  {line}
                </button>
                <span className="flex-1 whitespace-pre">
                  {text === "" ? "\n" : text}
                </span>
              </span>
            );
          })}
        </code>
      </pre>
    </div>
  );
}
