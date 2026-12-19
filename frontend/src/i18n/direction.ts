export type TextDirection = "ltr" | "rtl";

const RTL_LOCALES = new Set(["ar", "he", "fa", "ur", "ps", "ckb", "dv"]);

export function getLocaleDirection(locale?: string | null): TextDirection {
  if (!locale) return "ltr";
  const base = locale.toLowerCase().split(/[-_]/)[0];
  return RTL_LOCALES.has(base) ? "rtl" : "ltr";
}

export function applyDocumentDirection(locale?: string | null): TextDirection {
  const dir = getLocaleDirection(locale);
  if (typeof document !== "undefined") {
    document.documentElement.setAttribute("dir", dir);
    document.documentElement.dataset.direction = dir;
    if (locale) {
      document.documentElement.setAttribute("lang", locale);
    }
  }
  return dir;
}
