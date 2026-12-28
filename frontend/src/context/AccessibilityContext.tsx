import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import {
  type A11yPreferences,
  DEFAULT_A11Y_PREFERENCES,
  applyA11yPreferencesToDocument,
  readLocalA11yPreferences,
  resolveA11yConflict,
  writeLocalA11yPreferences,
} from "../lib/a11yPreferences";

interface AccessibilityContextValue {
  preferences: A11yPreferences;
  updatePreferences: (patch: Partial<Omit<A11yPreferences, "updatedAt">>) => Promise<void>;
  syncWithProfile: (remotePrefs: A11yPreferences | null) => Promise<void>;
}

const AccessibilityContext = createContext<AccessibilityContextValue>({
  preferences: DEFAULT_A11Y_PREFERENCES,
  updatePreferences: async () => {},
  syncWithProfile: async () => {},
});

export interface AccessibilityProviderProps {
  children: React.ReactNode;
  onSaveProfile?: (prefs: A11yPreferences) => Promise<void>;
  initialRemotePreferences?: A11yPreferences | null;
}

export function AccessibilityProvider({
  children,
  onSaveProfile,
  initialRemotePreferences = null,
}: AccessibilityProviderProps) {
  const [preferences, setPreferences] = useState<A11yPreferences>(() => {
    const local = readLocalA11yPreferences();
    return resolveA11yConflict(local, initialRemotePreferences).resolved;
  });

  useEffect(() => {
    applyA11yPreferencesToDocument(preferences);
    writeLocalA11yPreferences(preferences);
  }, [preferences]);

  const syncWithProfile = useCallback(
    async (remotePrefs: A11yPreferences | null) => {
      const local = readLocalA11yPreferences();
      const { resolved, shouldSyncRemote } = resolveA11yConflict(local, remotePrefs);
      setPreferences(resolved);
      writeLocalA11yPreferences(resolved);
      applyA11yPreferencesToDocument(resolved);
      if (shouldSyncRemote && onSaveProfile && (typeof navigator === "undefined" || navigator.onLine)) {
        await onSaveProfile(resolved);
      }
    },
    [onSaveProfile]
  );

  const updatePreferences = useCallback(
    async (patch: Partial<Omit<A11yPreferences, "updatedAt">>) => {
      const next: A11yPreferences = {
        ...preferences,
        ...patch,
        updatedAt: new Date().toISOString(),
      };
      setPreferences(next);
      writeLocalA11yPreferences(next);
      applyA11yPreferencesToDocument(next);
      if (onSaveProfile && (typeof navigator === "undefined" || navigator.onLine)) {
        await onSaveProfile(next);
      }
    },
    [preferences, onSaveProfile]
  );

  const value = useMemo(
    () => ({ preferences, updatePreferences, syncWithProfile }),
    [preferences, updatePreferences, syncWithProfile]
  );

  return <AccessibilityContext.Provider value={value}>{children}</AccessibilityContext.Provider>;
}

export function useAccessibility(): AccessibilityContextValue {
  return useContext(AccessibilityContext);
}
