import React, { useState } from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { useFocusTrap } from "../useFocusTrap";

function SingleModal({ onClose }: { onClose: () => void }) {
  const ref = useFocusTrap<HTMLDivElement>({ active: true, onEscape: onClose });
  return (
    <div ref={ref} role="dialog" aria-modal="true" data-testid="modal">
      <button type="button" data-testid="first-btn">First</button>
      <button type="button" data-testid="last-btn">Last</button>
    </div>
  );
}

function NestedHarness() {
  const [outerOpen, setOuterOpen] = useState(false);
  const [innerOpen, setInnerOpen] = useState(false);
  const outerRef = useFocusTrap<HTMLDivElement>({
    active: outerOpen,
    onEscape: () => setOuterOpen(false),
  });
  const innerRef = useFocusTrap<HTMLDivElement>({
    active: innerOpen,
    onEscape: () => setInnerOpen(false),
  });

  return (
    <div>
      <button type="button" data-testid="trigger" onClick={() => setOuterOpen(true)}>
        Open Outer
      </button>
      {outerOpen && (
        <div ref={outerRef} role="dialog" data-testid="outer-dialog">
          <button type="button" data-testid="open-inner" onClick={() => setInnerOpen(true)}>
            Open Inner
          </button>
          <button type="button" data-testid="outer-close" onClick={() => setOuterOpen(false)}>
            Close Outer
          </button>
        </div>
      )}
      {innerOpen && (
        <div ref={innerRef} role="dialog" data-testid="inner-dialog">
          <button type="button" data-testid="inner-first">Inner First</button>
          <button type="button" data-testid="inner-last" onClick={() => setInnerOpen(false)}>
            Inner Last
          </button>
        </div>
      )}
    </div>
  );
}

describe("useFocusTrap", () => {
  it("moves initial focus inside modal, wraps Tab and Shift+Tab, and restores focus on close", () => {
    function Wrapper() {
      const [open, setOpen] = useState(false);
      return (
        <div>
          <button type="button" data-testid="opener" onClick={() => setOpen(true)}>Open</button>
          {open && <SingleModal onClose={() => setOpen(false)} />}
        </div>
      );
    }

    render(<Wrapper />);
    const opener = screen.getByTestId("opener");
    opener.focus();
    fireEvent.click(opener);

    const first = screen.getByTestId("first-btn");
    const last = screen.getByTestId("last-btn");
    expect(document.activeElement).toBe(first);

    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);

    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(first);

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("modal")).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it("keeps the focus trap on the topmost nested dialog", () => {
    render(<NestedHarness />);
    const trigger = screen.getByTestId("trigger");
    trigger.focus();
    fireEvent.click(trigger);
    fireEvent.click(screen.getByTestId("open-inner"));

    const innerFirst = screen.getByTestId("inner-first");
    const innerLast = screen.getByTestId("inner-last");
    expect(document.activeElement).toBe(innerFirst);

    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(innerLast);

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("inner-dialog")).toBeNull();
    expect(screen.getByTestId("outer-dialog")).toBeTruthy();
  });
});
