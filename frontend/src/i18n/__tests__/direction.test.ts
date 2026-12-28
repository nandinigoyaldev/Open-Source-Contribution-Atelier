import { describe, expect, it, beforeEach } from "vitest";
import { applyDocumentDirection, getLocaleDirection } from "../direction";

describe("i18n direction helpers", () => {
  beforeEach(() => {
    document.documentElement.removeAttribute("dir");
    document.documentElement.removeAttribute("lang");
    delete document.documentElement.dataset.direction;
  });

  it("returns rtl for Arabic and regional Arabic locales", () => {
    expect(getLocaleDirection("ar")).toBe("rtl");
    expect(getLocaleDirection("ar-EG")).toBe("rtl");
    expect(getLocaleDirection("ar_SA")).toBe("rtl");
  });

  it("returns ltr for LTR locales and empty inputs", () => {
    expect(getLocaleDirection("en")).toBe("ltr");
    expect(getLocaleDirection("fr-FR")).toBe("ltr");
    expect(getLocaleDirection(undefined)).toBe("ltr");
  });

  it("applies dir, lang, and data-direction to documentElement", () => {
    const dir = applyDocumentDirection("ar");
    expect(dir).toBe("rtl");
    expect(document.documentElement.getAttribute("dir")).toBe("rtl");
    expect(document.documentElement.getAttribute("lang")).toBe("ar");
    expect(document.documentElement.dataset.direction).toBe("rtl");
  });
});
