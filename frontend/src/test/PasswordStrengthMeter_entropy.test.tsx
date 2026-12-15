import React from "react";
import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { PasswordStrengthMeter } from "../components/PasswordStrengthMeter";
import {
  calculatePasswordEntropy,
  estimateCrackTimeSeconds,
  formatCrackTime,
} from "../utils/passwordStrength";

describe("Password Strength Meter", () => {
  it("calculates entropy bits correctly based on character pool size", () => {
    expect(calculatePasswordEntropy("")).toBe(0);

    // Lowercase only (26 pool size): 8 * log2(26) = ~37 bits
    const lowerEntropy = calculatePasswordEntropy("abcdefgh");
    expect(lowerEntropy).toBeGreaterThanOrEqual(37);

    // Mixed pool (uppercase + lowercase + digits + symbols)
    const complexEntropy = calculatePasswordEntropy("P@ssw0rd123!");
    expect(complexEntropy).toBeGreaterThan(60);
  });

  it("does not render when password is empty", () => {
    const { container } = render(<PasswordStrengthMeter password="" />);
    expect(container.firstChild).toBeNull();
  });

  it("renders estimated crack time, tier label, and met criteria badges", () => {
    render(<PasswordStrengthMeter password="SuperSecret123!" />);

    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(screen.getByText(/Estimated crack time:/i)).toBeInTheDocument();
    expect(screen.getByText("✓ 8+ chars")).toBeInTheDocument();
    expect(screen.getByText("✓ Uppercase")).toBeInTheDocument();
    expect(screen.getByText("✓ Lowercase")).toBeInTheDocument();
    expect(screen.getByText("✓ Number")).toBeInTheDocument();
    expect(screen.getByText("✓ Symbol")).toBeInTheDocument();
  });

  it("estimates a weak password in seconds", () => {
    const seconds = estimateCrackTimeSeconds("password");
    expect(formatCrackTime(seconds)).toMatch(/seconds/);
  });

  it("estimates a moderate password in days", () => {
    const seconds = estimateCrackTimeSeconds("Password1");
    expect(formatCrackTime(seconds)).toMatch(/days/);
  });

  it("estimates a very strong password in centuries", () => {
    const seconds = estimateCrackTimeSeconds("P@ssw0rd123!");
    expect(formatCrackTime(seconds)).toMatch(/centuries/);
  });

  it("caps absurdly large estimates with a plain label", () => {
    const seconds = estimateCrackTimeSeconds("Aa1!Aa1!Aa1!Aa1!Aa1!A");
    expect(formatCrackTime(seconds)).toBe("more than 100 million years");
    expect(formatCrackTime(Infinity)).toBe("more than 100 million years");
  });

  it("uses the singular 'century' for one century", () => {
    const oneHundredTwentyYears = 120 * 365 * 24 * 60 * 60;
    expect(formatCrackTime(oneHundredTwentyYears)).toBe("1 century");
  });

  it("uses the singular 'day' for one day", () => {
    const thirtyHours = 30 * 60 * 60;
    expect(formatCrackTime(thirtyHours)).toBe("1 day");
  });

  it("renders the entropy-based crack time for a weak password", () => {
    render(<PasswordStrengthMeter password="password" />);
    expect(screen.getByText(/Estimated crack time: \d+ seconds/i)).toBeInTheDocument();
  });
});