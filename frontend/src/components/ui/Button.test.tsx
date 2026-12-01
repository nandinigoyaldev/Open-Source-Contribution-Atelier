import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Button } from "./Button";
import { buttonClasses, type ButtonVariant } from "./buttonClasses";

const allVariants: ButtonVariant[] = [
  "primary",
  "secondary",
  "tinted",
  "provider",
  "workspace",
  "workspaceOutline",
];

const sharedStates = [
  "transition-all",
  "duration-150",
  "hover:brightness-95",
  "disabled:opacity-50",
  "disabled:cursor-not-allowed",
];

describe("Button", () => {
  afterEach(cleanup);

  it.each(allVariants)("gives the %s variant the same states", (variant) => {
    const classes = buttonClasses(variant).split(" ");
    for (const state of sharedStates) {
      expect(classes).toContain(state);
    }
  });

  it("does not submit a form unless asked to", () => {
    const onSubmit = vi.fn((event: React.FormEvent) => event.preventDefault());
    render(
      <form onSubmit={onSubmit}>
        <Button>Plain</Button>
        <Button type="submit">Send</Button>
      </form>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Plain" }));
    expect(onSubmit).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("ignores clicks while disabled", () => {
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Wait
      </Button>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Wait" }));
    expect(onClick).not.toHaveBeenCalled();
  });

  it("keeps extra classes from the caller", () => {
    render(<Button className="mt-2">Spaced</Button>);

    expect(screen.getByRole("button", { name: "Spaced" }).className).toContain(
      "mt-2",
    );
  });
});
