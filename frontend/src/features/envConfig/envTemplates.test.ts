import { describe, expect, it } from "vitest";
import { DEFAULT_CONFIG, type ConfigState } from "./config";
import {
  buildBackendEnv,
  buildFrontendEnv,
  generateSecretKey,
  getPlaceholderWarnings,
  getQuoteIssues,
} from "./envTemplates";

const config = (overrides: Partial<ConfigState> = {}): ConfigState => ({
  ...DEFAULT_CONFIG,
  ...overrides,
});

describe("buildBackendEnv", () => {
  it("writes the defaults with SQLite and no Redis", () => {
    const env = buildBackendEnv(config());

    expect(env).toContain("DEBUG=True");
    expect(env).toContain("FORCE_INMEMORY_CHANNEL_LAYER=1");
    expect(env).toContain("GITHUB_CLIENT_ID=");
    expect(env).not.toContain("DATABASE_URL=");
    expect(env).not.toContain("OPENAI_API_KEY=");
  });

  it("builds the Postgres connection string from its parts", () => {
    const env = buildBackendEnv(
      config({
        dbEngine: "postgres",
        dbUser: "u",
        dbPassword: "p",
        dbHost: "h",
        dbPort: "1",
        dbName: "n",
      }),
    );

    expect(env).toContain("DATABASE_URL=postgresql://u:p@h:1/n");
  });

  it("falls back to an Upstash URL when none is given", () => {
    const env = buildBackendEnv(config({ redisMode: "upstash", redisUrl: "" }));

    expect(env).toContain("REDIS_URL=rediss://default:token@upstash.io:6379");
  });
});

describe("buildFrontendEnv", () => {
  it("only exposes the Google client ID when Google sign-in is on", () => {
    expect(buildFrontendEnv(config())).not.toContain("VITE_GOOGLE_CLIENT_ID");
    expect(buildFrontendEnv(config({ enableGoogleAuth: true }))).toContain(
      "VITE_GOOGLE_CLIENT_ID=",
    );
  });

  it("never writes secrets", () => {
    const env = buildFrontendEnv(
      config({ enableGoogleAuth: true, enableVapid: true }),
    );

    expect(env).not.toContain(DEFAULT_CONFIG.googleClientSecret);
    expect(env).not.toContain(DEFAULT_CONFIG.vapidPrivateKey);
  });
});

describe("validation", () => {
  it("warns about placeholders only for enabled services", () => {
    const warnings = getPlaceholderWarnings(config());

    expect(warnings.some((w) => w.startsWith("SECRET_KEY"))).toBe(true);
    expect(warnings.some((w) => w.startsWith("OpenAI"))).toBe(false);
  });

  it("reports quotes only for values that get written out", () => {
    expect(getQuoteIssues(config({ dbPassword: `a"b` }))).toEqual([]);
    expect(
      getQuoteIssues(config({ dbEngine: "postgres", dbPassword: `a"b` })),
    ).toEqual(["DB_PASSWORD"]);
  });
});

describe("generateSecretKey", () => {
  it("returns a quote-free key of the requested length", () => {
    const key = generateSecretKey();

    expect(key).toHaveLength(48);
    expect(key).not.toMatch(/["'\s]/);
  });
});
