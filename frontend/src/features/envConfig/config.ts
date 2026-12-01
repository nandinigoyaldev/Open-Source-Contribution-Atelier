export interface ConfigState {
  // Application
  debug: boolean;
  djangoEnv: "development" | "production";
  secretKey: string;
  allowedHosts: string;
  frontendUrl: string;

  // Database
  dbEngine: "sqlite" | "postgres" | "neon";
  databaseUrl: string;
  dbName: string;
  dbUser: string;
  dbPassword: string;
  dbHost: string;
  dbPort: string;

  // Cache & Channels
  redisMode: "disabled" | "redis" | "upstash";
  redisUrl: string;

  // Google OAuth
  enableGoogleAuth: boolean;
  googleClientId: string;
  googleClientSecret: string;

  // GitHub OAuth
  enableGithubAuth: boolean;
  githubClientId: string;
  githubClientSecret: string;

  // AI & ML
  enableOpenAi: boolean;
  openaiApiKey: string;
  llmModel: string;
  enableHuggingFace: boolean;
  huggingFaceKey: string;

  // AWS S3 Storage
  enableAwsS3: boolean;
  awsAccessKeyId: string;
  awsSecretAccessKey: string;
  awsRegion: string;
  s3Bucket: string;

  // Sentry
  enableSentry: boolean;
  sentryDsn: string;

  // VAPID Web Push
  enableVapid: boolean;
  vapidPublicKey: string;
  vapidPrivateKey: string;
  vapidAdminEmail: string;
}

export type UpdateConfig = <K extends keyof ConfigState>(
  key: K,
  value: ConfigState[K],
) => void;

export const DEFAULT_CONFIG: ConfigState = {
  debug: true,
  djangoEnv: "development",
  secretKey: "change-me-to-a-secure-key-at-least-32-bytes-long",
  allowedHosts: "localhost,127.0.0.1",
  frontendUrl: "http://localhost:5173",

  dbEngine: "sqlite",
  databaseUrl:
    "postgresql://atelier_user:secure_password_here@ep-neon-db.us-east-1.aws.neon.tech/atelier_db",
  dbName: "contribution_atelier",
  dbUser: "contribution_atelier",
  dbPassword: "your-db-password-here",
  dbHost: "localhost",
  dbPort: "5432",

  redisMode: "disabled",
  redisUrl: "redis://localhost:6379/0",

  enableGoogleAuth: false,
  googleClientId: "27042928964-example.apps.googleusercontent.com",
  googleClientSecret: "GOCSPX-your_google_client_secret_here",

  enableGithubAuth: true,
  githubClientId: "your_github_oauth_client_id",
  githubClientSecret: "your_github_oauth_client_secret",

  enableOpenAi: false,
  openaiApiKey: "sk-proj-your_openai_api_key_here",
  llmModel: "gpt-4o-mini",
  enableHuggingFace: false,
  huggingFaceKey: "hf_your_huggingface_token_here",

  enableAwsS3: false,
  awsAccessKeyId: "AKIAIOSFODNN7EXAMPLE",
  awsSecretAccessKey: "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
  awsRegion: "us-east-1",
  s3Bucket: "atelier-backup-bucket",

  enableSentry: false,
  sentryDsn: "https://examplePublicKey@o0.ingest.sentry.io/0",

  enableVapid: false,
  vapidPublicKey: "BEl62iUYgUivxIkv69yViEuiBIa45xEXAMPLE_PUBLIC_KEY",
  vapidPrivateKey: "your_vapid_private_key_here",
  vapidAdminEmail: "mailto:admin@localhost.com",
};

export type EnvTarget = "backend" | "frontend";
