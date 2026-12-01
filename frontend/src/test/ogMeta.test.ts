import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import {
  DEFAULT_OG_IMAGE,
  SITE_NAME,
  absoluteUrl,
  applySocialMeta,
  buildLessonRoutes,
  buildSocialMetaTags,
  escapeHtml,
  normalizeSiteUrl,
  resolveSiteUrl,
  truncateDescription,
  writeLessonPreviewPages,
} from "../../scripts/og-meta.mjs";

const SITE = "https://atelier.example";
const template = fs.readFileSync(
  path.resolve(process.cwd(), "index.html"),
  "utf-8",
);
const curriculum = JSON.parse(
  fs.readFileSync(
    path.resolve(process.cwd(), "public/content/curriculum.json"),
    "utf-8",
  ),
);

/** Reads a page the way a link preview scraper does: first matching tag wins. */
function scrape(html: string) {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const all = (selector: string) =>
    Array.from(doc.head.querySelectorAll<HTMLMetaElement>(selector));
  const first = (selector: string) =>
    doc.head.querySelector<HTMLMetaElement>(selector)?.content ?? null;

  return {
    title: doc.title,
    description: first('meta[name="description"]'),
    og: (key: string) => first(`meta[property="og:${key}"]`),
    twitter: (key: string) => first(`meta[name="twitter:${key}"]`),
    section: first('meta[property="article:section"]'),
    count: (key: string) =>
      all(`meta[property="${key}"], meta[name="${key}"]`).length,
    socialKeys: all("meta")
      .map((tag) => tag.getAttribute("property") ?? tag.getAttribute("name"))
      .filter((key): key is string =>
        /^(description$|og:|twitter:|article:)/.test(key ?? ""),
      ),
  };
}

const lessonRoute = {
  path: "/lessons/branches",
  title: `Branches - ${SITE_NAME}`,
  ogTitle: "Branches · Git Basics",
  description: "Create, switch and delete branches.",
  type: "article" as const,
  section: "Git Basics",
};

describe("escapeHtml", () => {
  it("escapes everything that can break out of an attribute", () => {
    expect(escapeHtml(`"><script>alert('x')</script>&`)).toBe(
      "&quot;&gt;&lt;script&gt;alert(&#39;x&#39;)&lt;/script&gt;&amp;",
    );
    expect(escapeHtml(undefined)).toBe("");
  });
});

describe("site URL helpers", () => {
  it("normalizes the site address", () => {
    expect(normalizeSiteUrl("https://atelier.example/")).toBe(SITE);
    expect(normalizeSiteUrl("atelier.example")).toBe(SITE);
    expect(normalizeSiteUrl("  ")).toBe("");
    expect(normalizeSiteUrl("javascript:alert(1)")).toBe("");
    expect(normalizeSiteUrl("ftp://atelier.example")).toBe("");
  });

  it("reads the address from the build environment in order", () => {
    expect(resolveSiteUrl({})).toBe("");
    expect(
      resolveSiteUrl({ VERCEL_PROJECT_PRODUCTION_URL: "atelier.example" }),
    ).toBe(SITE);
    expect(
      resolveSiteUrl({
        SITE_URL: "https://custom.example/",
        VERCEL_PROJECT_PRODUCTION_URL: "atelier.example",
      }),
    ).toBe("https://custom.example");
  });

  it("makes paths absolute only when the address is known", () => {
    expect(absoluteUrl(SITE, "/icons/a.png")).toBe(`${SITE}/icons/a.png`);
    expect(absoluteUrl(SITE, "icons/a.png")).toBe(`${SITE}/icons/a.png`);
    expect(absoluteUrl("", "/icons/a.png")).toBe("/icons/a.png");
    expect(absoluteUrl(SITE, "https://cdn.example/a.png")).toBe(
      "https://cdn.example/a.png",
    );
  });
});

describe("truncateDescription", () => {
  it("collapses whitespace and cuts at a word boundary", () => {
    expect(truncateDescription("  a\n  b  ")).toBe("a b");
    const long = truncateDescription("word ".repeat(100), 50);
    expect(long.length).toBeLessThanOrEqual(50);
    expect(long.endsWith("word...")).toBe(true);
  });
});

describe("buildSocialMetaTags", () => {
  it("builds one escaped tag per key", () => {
    const tags = buildSocialMetaTags(
      {
        path: "/lessons/x",
        title: 'Say "hi" & <wave>',
        description: 'Tom\'s "guide" to <b>tags</b> & more',
      },
      { siteUrl: SITE },
    );

    expect(tags).toContain(
      '<meta property="og:title" content="Say &quot;hi&quot; &amp; &lt;wave&gt;" />',
    );
    expect(tags).toContain(
      '<meta name="description" content="Tom&#39;s &quot;guide&quot; to &lt;b&gt;tags&lt;/b&gt; &amp; more" />',
    );
    expect(tags).not.toMatch(/content="[^"]*<[^"]*"/);

    const page = scrape(`<html><head>${tags}</head><body></body></html>`);
    expect(page.og("title")).toBe('Say "hi" & <wave>');
    expect(page.description).toBe('Tom\'s "guide" to <b>tags</b> & more');
    expect(page.twitter("description")).toBe(page.description);
    expect(new Set(page.socialKeys).size).toBe(page.socialKeys.length);
  });

  it("leaves og:url out and keeps a relative image when the address is unknown", () => {
    const page = scrape(
      `<html><head>${buildSocialMetaTags(lessonRoute)}</head></html>`,
    );
    expect(page.og("url")).toBeNull();
    expect(page.og("image")).toBe(DEFAULT_OG_IMAGE);
  });
});

describe("applySocialMeta on the real index.html", () => {
  it("replaces the generic tags instead of adding a second set", () => {
    const generic = scrape(template);
    expect(generic.og("title")).toBe(SITE_NAME);

    const page = scrape(
      applySocialMeta(template, lessonRoute, { siteUrl: SITE }),
    );

    // What a scraper sees: the lesson, not the site-wide defaults.
    expect(page.title).toBe(`Branches - ${SITE_NAME}`);
    expect(page.og("title")).toBe("Branches · Git Basics");
    expect(page.og("description")).toBe("Create, switch and delete branches.");
    expect(page.description).toBe("Create, switch and delete branches.");
    expect(page.og("type")).toBe("article");
    expect(page.og("site_name")).toBe(SITE_NAME);
    expect(page.og("url")).toBe(`${SITE}/lessons/branches`);
    expect(page.og("image")).toBe(`${SITE}${DEFAULT_OG_IMAGE}`);
    expect(page.section).toBe("Git Basics");
    expect(page.twitter("card")).toBe("summary_large_image");
    expect(page.twitter("title")).toBe("Branches · Git Basics");
    expect(page.twitter("image")).toBe(`${SITE}${DEFAULT_OG_IMAGE}`);

    // Exactly one of each.
    for (const key of [
      "description",
      "og:type",
      "og:title",
      "og:description",
      "og:url",
      "og:image",
      "twitter:card",
      "twitter:title",
      "twitter:description",
      "twitter:image",
    ]) {
      expect(page.count(key), key).toBe(1);
    }
    expect(new Set(page.socialKeys).size).toBe(page.socialKeys.length);
  });

  it("keeps the rest of the document untouched", () => {
    const html = applySocialMeta(template, lessonRoute, { siteUrl: SITE });

    expect(html).toContain('<meta charset="UTF-8" />');
    expect(html).toContain('name="google-adsense-account"');
    expect(html).toContain('<div id="root"></div>');
    expect(html).toContain('<link rel="manifest" href="/manifest.json" />');
    expect(html.match(/<title>/g)).toHaveLength(1);
    expect(html.match(/<\/head>/g)).toHaveLength(1);
    expect(html.indexOf('property="og:title"')).toBeLessThan(
      html.indexOf("<script>"),
    );
  });

  it("can be applied twice without duplicating tags", () => {
    const once = applySocialMeta(template, lessonRoute, { siteUrl: SITE });
    const twice = applySocialMeta(
      once,
      { ...lessonRoute, title: "Second", ogTitle: "Second" },
      { siteUrl: SITE },
    );
    const page = scrape(twice);

    expect(page.title).toBe("Second");
    expect(page.og("title")).toBe("Second");
    expect(page.count("og:title")).toBe(1);
    expect(page.count("article:section")).toBe(1);
  });

  it("does not let a title or description inject markup", () => {
    const html = applySocialMeta(
      template,
      {
        path: "/lessons/x",
        title: "</title><script>alert(1)</script> $& $1",
        description: '"><img src=x onerror=alert(1)>',
      },
      { siteUrl: SITE },
    );
    const doc = new DOMParser().parseFromString(html, "text/html");

    expect(doc.title).toBe("</title><script>alert(1)</script> $& $1");
    expect(doc.querySelector("img")).toBeNull();
    expect(html).not.toContain("<script>alert(1)</script>");
    expect(scrape(html).description).toBe('"><img src=x onerror=alert(1)>');
  });

  it("adds the tags to a document that has none", () => {
    const page = scrape(
      applySocialMeta(
        "<html><head><meta charset='utf-8'></head><body></body></html>",
        lessonRoute,
      ),
    );
    expect(page.title).toBe(`Branches - ${SITE_NAME}`);
    expect(page.og("title")).toBe("Branches · Git Basics");
  });
});

describe("buildLessonRoutes", () => {
  it("makes one route per lesson of the real curriculum", () => {
    const routes = buildLessonRoutes(curriculum);
    const lessons = curriculum.modules.flatMap(
      (module: { lessons: unknown[] }) => module.lessons,
    );

    expect(routes).toHaveLength(lessons.length);
    expect(routes[0]).toEqual({
      path: "/lessons/what-is-open-source",
      title: `What is Open Source? - ${SITE_NAME}`,
      ogTitle: "What is Open Source? · Getting Started",
      description:
        "Understand the core philosophy of open source and collaboration.",
      image: DEFAULT_OG_IMAGE,
      type: "article",
      section: "Getting Started",
    });
    expect(new Set(routes.map((route) => route.path)).size).toBe(routes.length);
  });

  it("uses a lesson or module image when the manifest has one", () => {
    const routes = buildLessonRoutes({
      modules: [
        {
          title: "M",
          ogImage: "/og/module.png",
          lessons: [
            { slug: "a", title: "A", ogImage: "/og/a.png" },
            { slug: "b", title: "B" },
          ],
        },
      ],
    });
    expect(routes.map((route) => route.image)).toEqual([
      "/og/a.png",
      "/og/module.png",
    ]);
    expect(routes[1].description).toBe(`A hands-on lesson from ${SITE_NAME}.`);
  });

  it("skips unusable entries and never builds a path outside /lessons", () => {
    const routes = buildLessonRoutes({
      modules: [
        {
          title: "M",
          lessons: [
            { slug: "../../etc/passwd", title: "Bad" },
            { slug: "a/b", title: "Bad" },
            { slug: "", title: "Bad" },
            { slug: "no-title" },
            { slug: "ok", title: "Ok" },
            { slug: "ok", title: "Duplicate" },
            null,
          ],
        },
        null,
        { title: "No lessons" },
      ],
    });
    expect(routes.map((route) => route.path)).toEqual(["/lessons/ok"]);
    expect(buildLessonRoutes(null)).toEqual([]);
    expect(buildLessonRoutes({ modules: "nope" })).toEqual([]);
  });
});

describe("writeLessonPreviewPages", () => {
  const dirs: string[] = [];
  afterEach(() => {
    while (dirs.length) {
      fs.rmSync(dirs.pop()!, { recursive: true, force: true });
    }
  });

  it("writes a shell with its own tags for every lesson", () => {
    const clientDir = fs.mkdtempSync(path.join(os.tmpdir(), "og-meta-"));
    dirs.push(clientDir);

    const written = writeLessonPreviewPages({
      template,
      curriculum,
      clientDir,
      siteUrl: SITE,
    });

    expect(written).toHaveLength(buildLessonRoutes(curriculum).length);
    for (const file of written) {
      expect(file.startsWith(path.join(clientDir, "lessons") + path.sep)).toBe(
        true,
      );
    }

    const page = scrape(
      fs.readFileSync(
        path.join(clientDir, "lessons", "conflict-resolution", "index.html"),
        "utf-8",
      ),
    );
    expect(page.og("url")).toBe(`${SITE}/lessons/conflict-resolution`);
    expect(page.og("title")).toContain("Advanced Skills");
    expect(page.og("title")).not.toBe(SITE_NAME);
    expect(page.count("og:title")).toBe(1);
    expect(page.og("image")).toMatch(/^https:\/\/atelier\.example\//);
  });
});
