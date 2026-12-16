import {
  format,
  formatDistanceToNow,
} from "date-fns";

import {
  ar,
  de,
  enUS,
  es,
  fr,
  hi,
  ja,
  ptBR,
  zhCN,
} from "date-fns/locale";

import type { Locale } from "date-fns";

export { format, formatDistanceToNow };

const dateLocales: Record<string, Locale> = {
  ar,
  de,
  en: enUS,
  es,
  fr,
  hi,
  ja,
  "pt-BR": ptBR,
  "zh-CN": zhCN,
};

export function getDateLocale(locale: string): Locale {
  // First, check for an exact locale match safely.
  if (Object.prototype.hasOwnProperty.call(dateLocales, locale)) {
    return dateLocales[locale];
  }

  // If exact match is unavailable, try the language prefix.
  const language = locale.split("-")[0];

  if (Object.prototype.hasOwnProperty.call(dateLocales, language)) {
    return dateLocales[language];
  }

  // Fall back to English for unsupported locales.
  return enUS;
}

export function safeParseDate(
  date: Date | number | string | null | undefined,
): Date | null {
  if (date == null) return null;

  const d =
    typeof date === "string" || typeof date === "number"
      ? new Date(date)
      : date;

  if (!(d instanceof Date) || isNaN(d.getTime())) return null;

  return d;
}

export function formatTimeAgo(
  date: Date | number | string,
  locale = "en",
): string {
  const d = safeParseDate(date);

  if (!d) return "N/A";

  return formatDistanceToNow(d, {
    addSuffix: true,
    locale: getDateLocale(locale),
  });
}

export function formatInTimeZone(
  date: Date | number | string,
  timeZone: string,
  options: Intl.DateTimeFormatOptions = {
    dateStyle: "medium",
    timeStyle: "short",
  },
  locale = "en",
): string {
  const d = safeParseDate(date);

  if (!d) return "N/A";

  return new Intl.DateTimeFormat(locale, {
    ...options,
    timeZone,
  }).format(d);
}