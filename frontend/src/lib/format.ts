import { format, formatDistanceToNow } from "date-fns";
import {
  getDateLocale,
  safeParseDate,
} from "./dates";

export function formatDate(
  date: Date | number | string,
  formatStr: string = "PPP",
  locale = "en",
): string {
  const d = safeParseDate(date);

  if (!d) return "N/A";

  return format(d, formatStr, {
    locale: getDateLocale(locale),
  });
}

export function formatDateTime(
  date: Date | number | string,
  timeZone?: string,
  locale = "en",
): string {
  const d = safeParseDate(date);

  if (!d) return "N/A";

  if (timeZone) {
    return new Intl.DateTimeFormat(locale, {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone,
    }).format(d);
  }

  return format(d, "PPpp", {
    locale: getDateLocale(locale),
  });
}

export function formatRelativeTime(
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
