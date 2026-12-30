import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { toPng } from "html-to-image";
import { CertificateModal } from "../components/dashboard/CertificateModal";

vi.mock("html-to-image", () => ({
  toPng: vi.fn().mockResolvedValue("data:image/png;base64,dummy"),
  toSvg: vi.fn().mockResolvedValue("data:image/svg+xml;base64,dummy"),
}));

describe("CertificateModal Safari-safe image export", () => {
  it("renders certificate modal with Download PNG button", () => {
    render(
      <CertificateModal isOpen={true} onClose={vi.fn()} username="Nandini" />,
    );

    const exportBtn = screen.getByText(/download png/i);
    expect(exportBtn).toBeInTheDocument();
  });

  it("generates a non-empty PNG data URL at 2x scale", async () => {
    render(
      <CertificateModal
        isOpen={true}
        onClose={vi.fn()}
        username="Nandini"
        moduleSlug="git-basics"
      />,
    );

    fireEvent.click(screen.getByText(/download png/i));

    await waitFor(() => {
      expect(toPng).toHaveBeenCalledWith(
        expect.any(HTMLElement),
        expect.objectContaining({ pixelRatio: 2 }),
      );
    });
    const result = await vi.mocked(toPng).mock.results[0].value;
    expect(result).toBeTruthy();
    expect(result.length).toBeGreaterThan(0);
  });
});
