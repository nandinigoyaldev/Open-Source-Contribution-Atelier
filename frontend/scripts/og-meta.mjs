// Builds the description, Open Graph and Twitter tags that prerender.js writes
// into each static page. Everything here is pure except writeLessonPreviewPages.
import fs from "node:fs";
import path from "node:path";

export const SITE_NAME = "Open Source Contribution Atelier";
export const DEFAULT_OG_IMAGE = "/icons/icon-512x512.png";
export const DESCRIPTION_MAX_LENGTH = 200;

/**
 * @typedef {object} SocialRoute
 * @property {string} path Route path, for example "/lessons/branches".
 * @property {string} title Text for the <title> tag.
 * @property {string} description
 * @property {string} [ogTitle] Title for the preview card. Defaults to `title`.
 * @property {string} [image] Path or absolute URL of the preview image.
 * @property {"website" | "article"} [type]
 * @property {string} [section] Module the page belongs to (article:section).
 */

/** Escapes text for use inside HTML text or a quoted attribute. */
export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * Returns "https://host" without a trailing slash, or "" when the value is
 * not a usable http(s) origin. A bare host name gets https:// in front.
 */
export function normalizeSiteUrl(value) {
  const raw = String(value ?? "").trim();
  if (!raw) return "";

  try {
    const url = new URL(
      /^[a-z][a-z0-9+.-]*:\/\//i.test(raw) ? raw : `https://${raw}`,
    );
    if (url.protocol !== "https:" && url.protocol !== "http:") return "";
    return `${url.origin}${url.pathname.replace(/\/+$/, "")}`;
  } catch {
    return "";
  }
}

/**
 * Public address of the site at build time. SITE_URL or VITE_SITE_URL win,
 * then the production domain Vercel exposes to builds. Empty when unknown.
 */
export function resolveSiteUrl(env = process.env) {
  return normalizeSiteUrl(
    env.SITE_URL ||
      env.VITE_SITE_URL ||
      env.VERCEL_PROJECT_PRODUCTION_URL ||
      "",
  );
}

/** Makes a path absolute when the site address is known. Absolute URLs are kept. */
export function absoluteUrl(siteUrl, pathOrUrl) {
  const value = String(pathOrUrl ?? "");
  if (/^https?:\/\//i.test(value)) return value;

  const pathname = value.startsWith("/") ? value : `/${value}`;
  return siteUrl ? `${siteUrl}${pathname}` : pathname;
}

/** Collapses whitespace and cuts long text at a word boundary. */
export function truncateDescription(text, max = DESCRIPTION_MAX_LENGTH) {
  const clean = String(text ?? "")
    .replace(/\s+/g, " ")
    .trim();
  if (clean.length <= max) return clean;

  const cut = clean.slice(0, max - 3);
  const lastSpace = cut.lastIndexOf(" ");
  return `${(lastSpace > max / 2 ? cut.slice(0, lastSpace) : cut).trimEnd()}...`;
}

/**
 * Builds the tag block for one page. All values are escaped.
 * @param {SocialRoute} route
 * @param {{ siteUrl?: string, indent?: string }} [options]
 */
export function buildSocialMetaTags(
  route,
  { siteUrl = "", indent = "    " } = {},
) {
  const title = route.ogTitle || route.title;
  const description = truncateDescription(route.description);
  const image = absoluteUrl(siteUrl, route.image || DEFAULT_OG_IMAGE);

  const tags = [
    ["name", "description", description],
    ["property", "og:type", route.type || "website"],
    ["property", "og:site_name", SITE_NAME],
    ["property", "og:title", title],
    ["property", "og:description", description],
    // og:url has to be absolute, so it is left out when the address is unknown.
    ["property", "og:url", siteUrl ? absoluteUrl(siteUrl, route.path) : ""],
    ["property", "og:image", image],
    ["property", "og:image:alt", title],
    ["property", "article:section", route.section || ""],
    ["name", "twitter:card", "summary_large_image"],
    ["name", "twitter:title", title],
    ["name", "twitter:description", description],
    ["name", "twitter:image", image],
    ["name", "twitter:image:alt", title],
  ];

  return tags
    .filter(([, , content]) => content)
    .map(
      ([attribute, key, content]) =>
        `${indent}<meta ${attribute}="${key}" content="${escapeHtml(content)}" />`,
    )
    .join("\n");
}

const META_TAG = /<meta\b(?:[^>"']|"[^"]*"|'[^']*')*>/gi;
const SOCIAL_KEY =
  /\b(?:name|property)\s*=\s*(["'])(?:description|(?:og|twitter|article):[^"']*)\1/i;
const SOCIAL_COMMENT = /[ \t]*<!--\s*(?:Open Graph|Twitter)[^>]*-->[ \t]*\n?/gi;
const MARKER = "<!--social-meta-->";

/**
 * Puts the page's own title and social tags into an HTML document.
 *
 * The description, og:*, twitter:* and article:* tags that are already in the
 * <head> are removed first, so the page ends up with exactly one set. Scrapers
 * read the first tag they find, so appending a second set does not work.
 * @param {string} html
 * @param {SocialRoute} route
 * @param {{ siteUrl?: string }} [options]
 */
export function applySocialMeta(html, route, options = {}) {
  const headEnd = html.search(/<\/head>/i);
  if (headEnd === -1) return html;

  let head = html.slice(0, headEnd);
  const rest = html.slice(headEnd);

  let placed = false;
  head = head.replace(SOCIAL_COMMENT, "").replace(META_TAG, (tag) => {
    if (!SOCIAL_KEY.test(tag)) return tag;
    if (placed) return "";
    placed = true;
    return MARKER;
  });
  // Drop the lines the removed tags left empty.
  head = head.replace(/\n[ \t]*(?=\n)/g, "");

  const tags = buildSocialMetaTags(route, options);
  head = placed
    ? head.replace(/[ \t]*<!--social-meta-->/, () => tags)
    : `${head.trimEnd()}\n${tags}\n  `;

  const titleTag = `<title>${escapeHtml(route.title)}</title>`;
  head = /<title>[\s\S]*?<\/title>/i.test(head)
    ? head.replace(/<title>[\s\S]*?<\/title>/i, () => titleTag)
    : `${head.trimEnd()}\n    ${titleTag}\n  `;

  return head + rest;
}

const SAFE_SLUG = /^[A-Za-z0-9][A-Za-z0-9_-]*$/;

/**
 * One route per lesson of the curriculum manifest (public/content/curriculum.json).
 * A lesson or module may set `ogImage`; otherwise the site image is used.
 * Lessons without a usable slug or title are skipped.
 * @returns {SocialRoute[]}
 */
export function buildLessonRoutes(curriculum) {
  const modules = Array.isArray(curriculum?.modules) ? curriculum.modules : [];
  const routes = [];
  const seen = new Set();

  for (const module of modules) {
    const lessons = Array.isArray(module?.lessons) ? module.lessons : [];
    for (const lesson of lessons) {
      const slug = typeof lesson?.slug === "string" ? lesson.slug : "";
      const title =
        typeof lesson?.title === "string" ? lesson.title.trim() : "";
      if (!SAFE_SLUG.test(slug) || !title || seen.has(slug)) continue;
      seen.add(slug);

      const moduleTitle =
        typeof module.title === "string" ? module.title.trim() : "";
      routes.push({
        path: `/lessons/${slug}`,
        title: `${title} - ${SITE_NAME}`,
        ogTitle: moduleTitle ? `${title} · ${moduleTitle}` : title,
        description:
          lesson.description ||
          module.description ||
          `A hands-on lesson from ${SITE_NAME}.`,
        image: lesson.ogImage || module.ogImage || DEFAULT_OG_IMAGE,
        type: "article",
        section: moduleTitle,
      });
    }
  }

  return routes;
}

/**
 * Writes `<clientDir>/lessons/<slug>/index.html` for every lesson: the built
 * app shell with that lesson's tags. No rendering is involved, the app boots
 * from the shell the same way it does from index.html.
 * @param {{ template: string, curriculum: unknown, clientDir: string, siteUrl?: string }} input
 * @returns {string[]} The files that were written.
 */
export function writeLessonPreviewPages({
  template,
  curriculum,
  clientDir,
  siteUrl = "",
}) {
  const written = [];

  for (const route of buildLessonRoutes(curriculum)) {
    const outPath = path.join(clientDir, route.path.slice(1), "index.html");
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(
      outPath,
      applySocialMeta(template, route, { siteUrl }),
      "utf-8",
    );
    written.push(outPath);
  }

  return written;
}
