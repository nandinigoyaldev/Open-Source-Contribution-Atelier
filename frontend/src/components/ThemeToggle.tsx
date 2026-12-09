import React from "react";
import { Sun, Moon, Monitor } from "lucide-react";

interface ThemeToggleProps {
  theme: "light" | "dark" | "system" | "high-contrast";
  toggleTheme: () => void;
}

function themeToggleLabel(theme: ThemeToggleProps["theme"]): string {
  if (theme === "dark") return "Switch to system mode";
  if (theme === "system") return "Switch to light mode";
  if (theme === "high-contrast") return "Switch to light mode";
  return "Switch to dark mode";
}

export function ThemeToggle({ theme, toggleTheme }: ThemeToggleProps) {
  return (
    <button
      onClick={toggleTheme}
      className="theme-toggle"
      aria-label={themeToggleLabel(theme)}
      title={themeToggleLabel(theme)}
    >
      {theme === "system" ? (
        <Monitor size={20} className="theme-icon" />
      ) : theme === "light" ? (
        <Moon size={20} className="theme-icon" />
      ) : (
        <Sun size={20} className="theme-icon" />
      )}
    </button>
  );
}
