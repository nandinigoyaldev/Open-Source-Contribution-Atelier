export interface A11yPreferences {
  reducedMotion: boolean;
  largerText: boolean;
  highContrast: boolean;
  updatedAt: string;
}

export const A11Y_STORAGE_KEY = "a11y_preferences";

export const DEFAULT_A11Y_PREFERENCES: A11yPreferences = {
  reducedMotion: false,
  largerText: false,
  highContrast: false,
  updatedAt: new Date(0).toISOString(),
};

export function applyA11yPreferencesToDocument(prefs: A11yPreferences): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.classList.toggle("reduced-motion", prefs.reducedMotion);
  root.classList.toggle("larger-text", prefs.largerText);
  root.classList.toggle("high-contrast", prefs.highContrast);
  root.dataset.reducedMotion = String(prefs.reducedMotion);
  root.dataset.largerText = String(prefs.largerText);
  root.dataset.highContrast = String(prefs.highContrast);
}

export function readLocalA11yPreferences(): A11yPreferences | null {
  try {
    const raw = localStorage.getItem(A11Y_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<A11yPreferences>;
    return {
      reducedMotion: Boolean(parsed.reducedMotion),
      largerText: Boolean(parsed.largerText),
      highContrast: Boolean(parsed.highContrast),
      updatedAt: typeof parsed.updatedAt === "string" ? parsed.updatedAt : new Date(0).toISOString(),
    };
  } catch {
    return null;
  }
}

export function writeLocalA11yPreferences(prefs: A11yPreferences): void {
  try {
    localStorage.setItem(A11Y_STORAGE_KEY, JSON.stringify(prefs));
  } catch {
    // Ignore storage quota / privacy mode errors
  }
}

export function resolveA11yConflict(
  localPrefs: A11yPreferences | null,
  remotePrefs: A11yPreferences | null
): { resolved: A11yPreferences; shouldSyncRemote: boolean } {
  if (!localPrefs && !remotePrefs) {
    return { resolved: DEFAULT_A11Y_PREFERENCES, shouldSyncRemote: false };
  }
  if (localPrefs && !remotePrefs) {
    return { resolved: localPrefs, shouldSyncRemote: true };
  }
  if (!localPrefs && remotePrefs) {
    return { resolved: remotePrefs, shouldSyncRemote: false };
  }
  const localTs = Date.parse(localPrefs!.updatedAt) || 0;
  const remoteTs = Date.parse(remotePrefs!.updatedAt) || 0;
  if (localTs > remoteTs) {
    return { resolved: localPrefs!, shouldSyncRemote: true };
  }
  return { resolved: remotePrefs!, shouldSyncRemote: false };
}
