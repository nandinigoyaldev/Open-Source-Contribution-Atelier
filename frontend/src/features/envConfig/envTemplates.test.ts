import { describe, expect, it } from "vitest";
import { DEFAULT_CONFIG, type ConfigState } from "./config";
import {
  buildBackendEnv,
  buildFrontendEnv,
  generateSecretKey,
  getPlaceholderWarnings,
  getQuoteIssues,
  appendCustomEnvVariables,
  canDownloadEnv,
  getDuplicateEnvKeys,
  getDuplicateEnvKeysInContent,
  mergeDuplicateEnvRows,
  partitionDuplicateEnvKeys,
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

describe("duplicate env keys", () => {
  it("detects duplicates case-sensitively and ignores blank keys", () => {
    expect(
      getDuplicateEnvKeys([
        { key: "API_KEY", value: "one" },
        { key: "api_key", value: "two" },
        { key: " API_KEY ", value: "three" },
        { key: "", value: "blank" },
        { key: "  ", value: "also blank" },
      ]),
    ).toEqual(["API_KEY"]);
  });

  it("merges duplicates into a single row keeping the last value", () => {
    expect(
      mergeDuplicateEnvRows([
        { key: "API_KEY", value: "one" },
        { key: "PORT", value: "8000" },
        { key: "API_KEY", value: "two" },
        { key: "api_key", value: "lower" },
      ]),
    ).toEqual([
      { key: "API_KEY", value: "two" },
      { key: "PORT", value: "8000" },
      { key: "api_key", value: "lower" },
    ]);
  });

  it("blocks download while generated content has duplicate keys", () => {
    const duplicated = "PORT=8000\n# comment\nPORT=9000\nport=7000\n";
    expect(getDuplicateEnvKeysInContent(duplicated)).toEqual(["PORT"]);
    expect(canDownloadEnv(duplicated)).toBe(false);
    expect(canDownloadEnv("PORT=8000\nport=7000\n")).toBe(true);
  });

  it("appends custom variables and then gates on their duplicates", () => {
    const content = appendCustomEnvVariables("PORT=8000\n", [
      { key: "FEATURE_FLAG", value: "on" },
      { key: "PORT", value: "9000" },
      { key: "", value: "ignored" },
    ]);
    expect(content).toContain("# Custom variables");
    expect(content).toContain("FEATURE_FLAG=on");
    expect(canDownloadEnv(content)).toBe(false);
    expect(appendCustomEnvVariables("PORT=8000\n", [])).toBe("PORT=8000\n");
  });

  it("treats quoted names as the same variable as unquoted names", () => {
    expect(
      getDuplicateEnvKeys([
        { key: "'DEBUG'", value: "False" },
        { key: "DEBUG", value: "True" },
      ]),
    ).toEqual(["DEBUG"]);
    expect(canDownloadEnv("DEBUG=True\n'DEBUG'=False\n")).toBe(false);
    expect(
      mergeDuplicateEnvRows([
        { key: "'DEBUG'", value: "False" },
        { key: "DEBUG", value: "True" },
      ]),
    ).toEqual([{ key: "DEBUG", value: "True" }]);
  });

  it("quotes custom values containing comment syntax", () => {
    const content = appendCustomEnvVariables("PORT=8000\n", [
      { key: "PASSWORD", value: "abc # comment" },
      { key: "QUOTED", value: "'abc # comment'" },
    ]);
    expect(content).toContain("PASSWORD='abc # comment'");
    expect(content).toContain("QUOTED='abc # comment'");
  });

  it("escapes backslashes when single-quoting custom values", () => {
    const content = appendCustomEnvVariables("A=1", [
      { key: "SHARE", value: "\\\\server\\shared files" },
      { key: "WIN_PATH", value: "C:\\my files" },
    ]);
    expect(content).toContain("SHARE='\\\\\\\\server\\\\shared files'");
    expect(content).toContain("WIN_PATH='C:\\\\my files'");
  });

  it("separates mergeable duplicates from template collisions", () => {
    expect(
      partitionDuplicateEnvKeys(["DEBUG", "API_KEY"], ["API_KEY"]),
    ).toEqual({ mergeableKeys: ["API_KEY"], renameOnlyKeys: ["DEBUG"] });
    expect(partitionDuplicateEnvKeys(["DEBUG"], ["API_KEY"])).toEqual({
      mergeableKeys: [],
      renameOnlyKeys: ["DEBUG"],
    });
    expect(partitionDuplicateEnvKeys(["API_KEY"], ["API_KEY"])).toEqual({
      mergeableKeys: ["API_KEY"],
      renameOnlyKeys: [],
    });
  });
});
