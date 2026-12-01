import { useContext } from "react";
import { I18nContext } from "./I18nProvider";
import { formatIcuMessage } from "./icu-formatter";
import { i18nTelemetry } from "./telemetry";

export function useTranslate() {
  const { locale, translations, fallbackChain, keyLocaleMap, setLocale, isLoading } =
    useContext(I18nContext);

  const t = (key: string, values?: Record<string, any>): string => {
    const template = translations[key];
    const sourceLocale = keyLocaleMap?.[key];

    if (template === undefined) {
      i18nTelemetry.recordMissingKey({
        key,
        locale,
        fallbackChain,
      });
      return key; // Fallback to raw key if not found in any locale in chain
    }

    if (sourceLocale && sourceLocale !== locale) {
      i18nTelemetry.recordFallbackHit({
        key,
        requestedLocale: locale,
        resolvedLocale: sourceLocale,
        fallbackChain,
      });
    }

    return formatIcuMessage(template, values, {
      locale: sourceLocale || locale,
      onError: (err) => {
        i18nTelemetry.recordIcuError({ key, locale, error: err });
      },
    });
  };

  return { t, locale, setLocale, isLoading, fallbackChain, keyLocaleMap };
}
