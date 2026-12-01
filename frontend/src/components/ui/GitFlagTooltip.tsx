import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { splitGitCommand } from "../../lib/gitFlagDescriptions";

interface GitFlagTooltipProps {
  flag: string;
  description: string;
}

interface Placement {
  below: boolean;
  alignEnd: boolean;
  maxWidth: number;
}

const DEFAULT_PLACEMENT: Placement = {
  below: false,
  alignEnd: false,
  maxWidth: 256,
};

// Keep the bubble inside the scrolling terminal log so it never adds a
// horizontal scrollbar or gets cut off by the top edge.
function measurePlacement(trigger: HTMLElement): Placement {
  const rect = trigger.getBoundingClientRect();
  const log = trigger.closest<HTMLElement>('[role="log"]');
  const box = log
    ? log.getBoundingClientRect()
    : { top: 0, left: 0, right: document.documentElement.clientWidth };
  const spaceRight = box.right - rect.left;
  const spaceLeft = rect.right - box.left;
  const alignEnd = spaceLeft > spaceRight;
  // Never wider than the room on the chosen side, even in a very narrow log.
  const room = (alignEnd ? spaceLeft : spaceRight) - 8;
  return {
    below: rect.top - box.top < 72,
    alignEnd,
    maxWidth: Math.max(0, Math.min(256, room)),
  };
}

/**
 * A recognised Git flag inside a terminal command. Its explanation shows on
 * hover, keyboard focus or tap, and hides on Escape, blur or pointer leave.
 * The flag stays plain inline text, so selecting and copying the command works
 * as before.
 */
export function GitFlagTooltip({ flag, description }: GitFlagTooltipProps) {
  const tooltipId = useId();
  const triggerRef = useRef<HTMLSpanElement>(null);
  const [open, setOpen] = useState(false);
  const [placement, setPlacement] = useState<Placement>(DEFAULT_PLACEMENT);

  const show = () => {
    if (triggerRef.current) setPlacement(measurePlacement(triggerRef.current));
    setOpen(true);
  };
  const hide = () => setOpen(false);

  // Escape also closes a tooltip opened by hover while focus is elsewhere.
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open]);

  return (
    <span
      className="relative inline-block"
      onMouseEnter={show}
      onMouseLeave={hide}
    >
      <span
        ref={triggerRef}
        tabIndex={0}
        data-git-flag={flag}
        aria-describedby={tooltipId}
        className="cursor-help rounded-sm underline decoration-sky-400/80 decoration-dotted underline-offset-4"
        onFocus={(e) => {
          // The terminal wrapper moves focus to the input on any focus event;
          // keep it on the flag so keyboard users can read the tooltip.
          e.stopPropagation();
          show();
        }}
        onBlur={hide}
        onClick={(e) => {
          // Tapping a flag should open its tooltip, not jump to the input.
          e.stopPropagation();
          show();
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape" && open) {
            e.stopPropagation();
            hide();
          }
        }}
      >
        {flag}
      </span>
      <span
        id={tooltipId}
        role="tooltip"
        hidden={!open}
        style={{ maxWidth: placement.maxWidth }}
        className={`absolute z-50 w-max select-none ${
          placement.below ? "top-full pt-1" : "bottom-full pb-1"
        } ${placement.alignEnd ? "right-0" : "left-0"}`}
      >
        <span className="block whitespace-normal break-normal rounded-md border border-gray-600 bg-[#1a1a2e] px-2.5 py-1.5 font-sans text-xs leading-snug text-gray-100 shadow-lg">
          {description}
        </span>
      </span>
    </span>
  );
}

/** Renders a typed command with tooltips on every recognised Git flag. */
export function GitCommandText({ command }: { command: string }) {
  const segments = useMemo(() => splitGitCommand(command), [command]);
  return (
    <>
      {segments.map((segment, i) =>
        segment.description ? (
          <GitFlagTooltip
            key={i}
            flag={segment.text}
            description={segment.description}
          />
        ) : (
          <React.Fragment key={i}>{segment.text}</React.Fragment>
        ),
      )}
    </>
  );
}
