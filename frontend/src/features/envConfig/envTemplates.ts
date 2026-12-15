import type { ConfigState } from "./config";

// A raw quote character in a value breaks bash `source` / Docker `--env-file`
// parsing (unterminated string). Flag it so the user can quote/escape properly.
export const containsQuote = (val: string) => /["']/.test(val ?? "");

const SECRET_KEY_CHARS =
  "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*(-_=+)";

export function generateSecretKey(length = 48): string {
  let result = "";
  for (let i = 0; i < length; i++) {
    result += SECRET_KEY_CHARS.charAt(
      Math.floor(Math.random() * SECRET_KEY_CHARS.length),
    );
  }
  return result;
}

export function buildBackendEnv(config: ConfigState): string {
  const lines: string[] = [
    "# ============================================",
    "# OPEN SOURCE CONTRIBUTION ATELIER - BACKEND .ENV",
    "# Generated via Environment Config Wizard",
    "# ============================================",
    "",
    "# ============ APPLICATION SETTINGS ============",
    `DEBUG=${config.debug ? "True" : "False"}`,
    `DJANGO_ENV=${config.djangoEnv}`,
    `SECRET_KEY=${config.secretKey}`,
    `ALLOWED_HOSTS=${config.allowedHosts}`,
    `FRONTEND_URL=${config.frontendUrl}`,
    `CORS_ALLOWED_ORIGINS=${config.frontendUrl}`,
    "",
    "# ============ DATABASE ============ ",
  ];

  if (config.dbEngine === "sqlite") {
    lines.push(
      "# SQLite (Development fallback - zero setup required)",
      "# DB_NAME=db.sqlite3",
    );
  } else if (config.dbEngine === "postgres") {
    lines.push(
      "# PostgreSQL (Local Docker / Standard Postgres)",
      `DATABASE_URL=postgresql://${config.dbUser}:${config.dbPassword}@${config.dbHost}:${config.dbPort}/${config.dbName}`,
      `DB_NAME=${config.dbName}`,
      `DB_USER=${config.dbUser}`,
      `DB_PASSWORD=${config.dbPassword}`,
      `DB_HOST=${config.dbHost}`,
      `DB_PORT=${config.dbPort}`,
    );
  } else if (config.dbEngine === "neon") {
    lines.push(
      "# Neon Postgres (Serverless Cloud Database)",
      `DATABASE_URL=${config.databaseUrl}`,
    );
  }

  lines.push("", "# ============ CACHE & REDIS ============");
  if (config.redisMode === "disabled") {
    lines.push(
      "# Redis disabled - Channels automatically falls back to InMemoryChannelLayer",
      "FORCE_INMEMORY_CHANNEL_LAYER=1",
    );
  } else if (config.redisMode === "redis") {
    lines.push(`REDIS_URL=${config.redisUrl}`);
  } else if (config.redisMode === "upstash") {
    lines.push(
      "# Upstash Cloud Redis",
      `REDIS_URL=${config.redisUrl || "rediss://default:token@upstash.io:6379"}`,
    );
  }

  if (config.enableGithubAuth) {
    lines.push(
      "",
      "# ============ GITHUB OAUTH ============",
      `GITHUB_CLIENT_ID=${config.githubClientId}`,
      `GITHUB_CLIENT_SECRET=${config.githubClientSecret}`,
    );
  }

  if (config.enableGoogleAuth) {
    lines.push(
      "",
      "# ============ GOOGLE OAUTH ============",
      `GOOGLE_CLIENT_ID=${config.googleClientId}`,
      `GOOGLE_CLIENT_SECRET=${config.googleClientSecret}`,
    );
  }

  if (config.enableOpenAi || config.enableHuggingFace) {
    lines.push("", "# ============ AI & ML SERVICES ============");
    if (config.enableOpenAi) {
      lines.push(
        `OPENAI_API_KEY=${config.openaiApiKey}`,
        `LLM_MODEL=${config.llmModel}`,
      );
    }
    if (config.enableHuggingFace) {
      lines.push(`HUGGINGFACE_API_KEY=${config.huggingFaceKey}`);
    }
  }

  if (config.enableAwsS3) {
    lines.push(
      "",
      "# ============ AWS S3 STORAGE ============",
      `AWS_ACCESS_KEY_ID=${config.awsAccessKeyId}`,
      `AWS_SECRET_ACCESS_KEY=${config.awsSecretAccessKey}`,
      `AWS_REGION=${config.awsRegion}`,
      `S3_BACKUP_BUCKET=${config.s3Bucket}`,
    );
  }

  if (config.enableSentry) {
    lines.push(
      "",
      "# ============ SENTRY ERROR TRACKING ============",
      `SENTRY_DSN=${config.sentryDsn}`,
      "SENTRY_TRACES_SAMPLE_RATE=1.0",
    );
  }

  if (config.enableVapid) {
    lines.push(
      "",
      "# ============ VAPID WEB PUSH ============",
      `VAPID_PUBLIC_KEY=${config.vapidPublicKey}`,
      `VAPID_PRIVATE_KEY=${config.vapidPrivateKey}`,
      `VAPID_ADMIN_EMAIL=${config.vapidAdminEmail}`,
    );
  }

  return lines.join("\n");
}

export function buildFrontendEnv(config: ConfigState): string {
  const lines: string[] = [
    "# ============================================",
    "# OPEN SOURCE CONTRIBUTION ATELIER - FRONTEND .ENV",
    "# Generated via Environment Config Wizard",
    "# ============================================",
    "",
    "VITE_API_BASE_URL=http://localhost:8000/api",
    "VITE_GITHUB_OAUTH_URL=http://localhost:8000/api/auth/github/",
  ];

  if (config.enableGoogleAuth) {
    lines.push(
      "",
      "# Google OAuth Client ID",
      `VITE_GOOGLE_CLIENT_ID=${config.googleClientId}`,
    );
  }

  if (config.redisMode !== "disabled") {
    lines.push(
      "",
      "# Celery & Prometheus Ports",
      `CELERY_BROKER_URL=${config.redisUrl}`,
      "PROMETHEUS_PORT=9090",
    );
  }

  if (config.enableVapid) {
    lines.push(
      "",
      "# Web Push VAPID Public Key",
      `VITE_VAPID_PUBLIC_KEY=${config.vapidPublicKey}`,
    );
  }

  if (config.enableSentry) {
    lines.push(
      "",
      "# Sentry Frontend Error Tracking",
      `VITE_SENTRY_DSN=${config.sentryDsn}`,
      "VITE_SENTRY_TRACES_SAMPLE_RATE=1.0",
    );
  }

  return lines.join("\n");
}

export function getPlaceholderWarnings(config: ConfigState): string[] {
  const w: string[] = [];
  const isPlaceholder = (val: string) =>
    !val || /change-me|your_|example|secret_key|here/i.test(val);

  if (isPlaceholder(config.secretKey)) {
    w.push(
      "SECRET_KEY uses a default example value. Click 'Generate Secure Key' for production.",
    );
  }
  if (config.enableGithubAuth && isPlaceholder(config.githubClientId)) {
    w.push("GitHub OAuth Client ID contains a placeholder value.");
  }
  if (config.enableGoogleAuth && isPlaceholder(config.googleClientId)) {
    w.push("Google OAuth Client ID contains a placeholder value.");
  }
  if (config.enableOpenAi && isPlaceholder(config.openaiApiKey)) {
    w.push("OpenAI API Key is currently set to a placeholder.");
  }
  if (config.enableHuggingFace && isPlaceholder(config.huggingFaceKey)) {
    w.push("Hugging Face API Token contains a placeholder value.");
  }
  if (config.enableAwsS3 && isPlaceholder(config.awsAccessKeyId)) {
    w.push("AWS Access Key ID contains placeholder credentials.");
  }
  if (config.enableSentry && isPlaceholder(config.sentryDsn)) {
    w.push("Sentry DSN is empty or set to placeholder.");
  }
  return w;
}

export function getQuoteIssues(config: ConfigState): string[] {
  const fields: { label: string; value: string; active: boolean }[] = [
    { label: "SECRET_KEY", value: config.secretKey, active: true },
    { label: "ALLOWED_HOSTS", value: config.allowedHosts, active: true },
    {
      label: "DATABASE_URL",
      value: config.databaseUrl,
      active: config.dbEngine === "neon",
    },
    {
      label: "DB_USER",
      value: config.dbUser,
      active: config.dbEngine === "postgres",
    },
    {
      label: "DB_PASSWORD",
      value: config.dbPassword,
      active: config.dbEngine === "postgres",
    },
    {
      label: "REDIS_URL",
      value: config.redisUrl,
      active: config.redisMode !== "disabled",
    },
    {
      label: "GITHUB_CLIENT_ID",
      value: config.githubClientId,
      active: config.enableGithubAuth,
    },
    {
      label: "GITHUB_CLIENT_SECRET",
      value: config.githubClientSecret,
      active: config.enableGithubAuth,
    },
    {
      label: "GOOGLE_CLIENT_ID",
      value: config.googleClientId,
      active: config.enableGoogleAuth,
    },
    {
      label: "GOOGLE_CLIENT_SECRET",
      value: config.googleClientSecret,
      active: config.enableGoogleAuth,
    },
    {
      label: "OPENAI_API_KEY",
      value: config.openaiApiKey,
      active: config.enableOpenAi,
    },
    {
      label: "HUGGINGFACE_API_KEY",
      value: config.huggingFaceKey,
      active: config.enableHuggingFace,
    },
    {
      label: "AWS_SECRET_ACCESS_KEY",
      value: config.awsSecretAccessKey,
      active: config.enableAwsS3,
    },
    {
      label: "SENTRY_DSN",
      value: config.sentryDsn,
      active: config.enableSentry,
    },
    {
      label: "VAPID_PRIVATE_KEY",
      value: config.vapidPrivateKey,
      active: config.enableVapid,
    },
  ];
  return fields
    .filter((f) => f.active && containsQuote(f.value))
    .map((f) => f.label);
}

export interface EnvVariableRow {
  key: string;
  value: string;
}

/** Backend loaders (python-dotenv) strip matching quotes around a name, so
 * compare the unquoted name: `'DEBUG'` and `DEBUG` are the same variable. */
export function normalizeEnvKey(key: string): string {
  const trimmed = key.trim();
  const quoted = trimmed.match(/^(['"])(.*)\1$/);
  return quoted ? quoted[2].trim() : trimmed;
}

/** Quote values that would otherwise be truncated at comment syntax or
 * split on whitespace when the backend loader parses the file. Values the
 * user already quoted are left untouched. Backslashes are escaped inside
 * the added quotes so loaders do not drop them (e.g. a UNC path). */
export function serializeEnvValue(value: string): string {
  if (!/[\s#]/.test(value)) return value;
  const trimmed = value.trim();
  if (/^'[^']*'$/.test(trimmed) || /^"[^"]*"$/.test(trimmed)) return value;
  if (!value.includes("'")) {
    return `'${value.replace(/\\/g, "\\\\")}'`;
  }
  return `"${value.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
}

/**
 * Keys that appear more than once, compared case-sensitively so `API_KEY`
 * and `api_key` are treated as different variables. Blank keys are ignored
 * while a row is still being typed.
 */
export function getDuplicateEnvKeys(rows: readonly EnvVariableRow[]): string[] {
  const seen = new Set<string>();
  const duplicates = new Set<string>();
  for (const row of rows) {
    const key = normalizeEnvKey(row.key);
    if (!key) continue;
    if (seen.has(key)) duplicates.add(key);
    else seen.add(key);
  }
  return [...duplicates];
}

/**
 * Splits duplicate keys by the guidance that can resolve each one. Only
 * keys duplicated among the custom rows can be merged; a key that collides
 * with a generated template line must be renamed or removed, even when
 * another duplicate key is mergeable.
 */
export function partitionDuplicateEnvKeys(
  duplicateKeys: readonly string[],
  customDuplicateKeys: readonly string[],
): { mergeableKeys: string[]; renameOnlyKeys: string[] } {
  const customDuplicates = new Set(customDuplicateKeys);
  return {
    mergeableKeys: duplicateKeys.filter((key) => customDuplicates.has(key)),
    renameOnlyKeys: duplicateKeys.filter((key) => !customDuplicates.has(key)),
  };
}

/**
 * Collapses duplicate rows into a single row at the first occurrence,
 * keeping the last value typed (the value a .env loader would end up using).
 */
export function mergeDuplicateEnvRows(
  rows: readonly EnvVariableRow[],
): EnvVariableRow[] {
  const merged: EnvVariableRow[] = [];
  const indexByKey = new Map<string, number>();
  for (const row of rows) {
    const key = normalizeEnvKey(row.key);
    if (!key) {
      merged.push(row);
      continue;
    }
    const existing = indexByKey.get(key);
    if (existing === undefined) {
      indexByKey.set(key, merged.length);
      merged.push({ key, value: row.value });
    } else {
      merged[existing] = { key, value: row.value };
    }
  }
  return merged;
}

/** Variable names assigned in generated .env content, in order. */
export function getEnvContentKeys(content: string): string[] {
  const keys: string[] = [];
  for (const line of content.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const match = trimmed.match(/^(?:export\s+)?([^=\s]+)\s*=/);
    if (match) keys.push(normalizeEnvKey(match[1]));
  }
  return keys;
}

export function getDuplicateEnvKeysInContent(content: string): string[] {
  return getDuplicateEnvKeys(
    getEnvContentKeys(content).map((key) => ({ key, value: "" })),
  );
}

/** Downloading is blocked while any key is defined more than once. */
export function canDownloadEnv(content: string): boolean {
  return getDuplicateEnvKeysInContent(content).length === 0;
}

export function appendCustomEnvVariables(
  content: string,
  rows: readonly EnvVariableRow[],
): string {
  const variables = rows.filter((row) => normalizeEnvKey(row.key));
  if (variables.length === 0) return content;
  const lines = variables.map(
    (row) => `${normalizeEnvKey(row.key)}=${serializeEnvValue(row.value)}`,
  );
  return `${content.replace(/\n*$/, "\n")}\n# Custom variables\n${lines.join("\n")}\n`;
}
