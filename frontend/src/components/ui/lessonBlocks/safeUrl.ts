// Link and image URLs reach the page from lesson source, so the schemes that can run script are
// dropped. The two lists differ on purpose and match what the renderer always did: a link refuses
// any `data:` URL, an image only refuses `data:text/html` (and SVG) unless strict mode disables
// all `data:` URIs.

const ALLOWED_LINK_SCHEMES = new Set(["http", "https", "mailto"]);

function decodeBasicEntities(value: string): string {
  return value
    .replace(/&#(\d+);?/g, (_m, dec) => String.fromCharCode(Number(dec)))
    .replace(/&#x([0-9a-f]+);?/gi, (_m, hex) =>
      String.fromCharCode(parseInt(hex, 16)),
    )
    .replace(/&colon;/gi, ":");
}

function stripAsciiControlAndSpace(value: string): string {
  let out = "";
  for (let i = 0; i < value.length; i++) {
    const code = value.charCodeAt(i);
    if (code > 0x20 && code !== 0x7f) {
      out += value[i];
    }
  }
  return out;
}

function compactSchemeCheck(raw: string): string {
  const decoded = decodeBasicEntities(raw);
  // Strip ASCII whitespace and control chars because browsers ignore them inside schemes.
  return stripAsciiControlAndSpace(decoded).toLowerCase();
}

/** Returns the href, or "#" when its scheme could run script or is not allowlisted. */
export function safeLinkHref(href: string): string {
  const trimmed = href.trim();
  if (!trimmed) return "#";

  const compact = compactSchemeCheck(trimmed);
  if (!compact || compact.startsWith("//") || /[<>"'\\]/.test(trimmed)) {
    return "#";
  }

  const schemeMatch = compact.match(/^([^/?#]+):/);
  if (schemeMatch && !ALLOWED_LINK_SCHEMES.has(schemeMatch[1])) {
    return "#";
  }

  return trimmed;
}

/** Returns the src, or "" when its scheme could run script. */
export function safeImageSrc(
  src: string,
  options?: { allowDataImages?: boolean },
): string {
  const allowDataImages = options?.allowDataImages ?? true;
  const trimmed = src.trim();
  if (!trimmed) return "";

  const compact = compactSchemeCheck(trimmed);
  if (
    compact.startsWith("javascript:") ||
    compact.startsWith("vbscript:") ||
    compact.startsWith("data:text/html") ||
    compact.startsWith("data:image/svg+xml")
  ) {
    return "";
  }

  if (!allowDataImages && compact.startsWith("data:")) {
    return "";
  }

  return trimmed;
}
