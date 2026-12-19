import React, { createContext, useContext, useEffect, useMemo } from "react";
import { applyDocumentDirection, getLocaleDirection, type TextDirection } from "./direction";

interface DirectionContextValue {
  dir: TextDirection;
  isRtl: boolean;
  locale: string;
}

const DirectionContext = createContext<DirectionContextValue>({
  dir: "ltr",
  isRtl: false,
  locale: "en",
});

export interface DirectionProviderProps {
  locale: string;
  children: React.ReactNode;
}

export function DirectionProvider({ locale, children }: DirectionProviderProps) {
  const dir = useMemo(() => getLocaleDirection(locale), [locale]);

  useEffect(() => {
    applyDocumentDirection(locale);
  }, [locale]);

  const value = useMemo<DirectionContextValue>(
    () => ({ dir, isRtl: dir === "rtl", locale }),
    [dir, locale]
  );

  return <DirectionContext.Provider value={value}>{children}</DirectionContext.Provider>;
}

export function useDirection(): DirectionContextValue {
  return useContext(DirectionContext);
}
