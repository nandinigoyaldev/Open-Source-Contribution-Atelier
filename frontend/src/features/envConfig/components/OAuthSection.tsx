import { Globe, Key, ShieldCheck } from "lucide-react";
import type { ConfigState, UpdateConfig } from "../config";
import { containsQuote } from "../envTemplates";
import { QuoteHint } from "./QuoteHint";

interface OAuthSectionProps {
  config: ConfigState;
  updateConfig: UpdateConfig;
}

export function OAuthSection({ config, updateConfig }: OAuthSectionProps) {
  return (
    <div className="p-5 bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2e2924] rounded-2xl flex flex-col gap-4 shadow-sm">
      <h3 className="text-base font-bold text-text dark:text-[#f0ebe2] flex items-center gap-2">
        <Key className="w-5 h-5 text-amber-500" /> 4. OAuth & Identity Providers
      </h3>

      {/* GitHub OAuth */}
      <div className="p-4 bg-surface-low dark:bg-[#1a1714] rounded-xl border border-black/10 dark:border-[#2e2924] flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-text dark:text-[#f0ebe2] flex items-center gap-2">
            <Globe className="w-4 h-4 text-accent" /> GitHub OAuth
            Authentication
          </span>
          <input
            type="checkbox"
            checked={config.enableGithubAuth}
            onChange={(e) => updateConfig("enableGithubAuth", e.target.checked)}
            className="w-4 h-4 rounded border-gray-700 bg-gray-900 text-accent focus:ring-accent"
          />
        </div>

        {config.enableGithubAuth && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs pt-1">
            <div className="flex flex-col gap-1">
              <label className="font-bold text-muted uppercase">
                GITHUB_CLIENT_ID
              </label>
              <input
                type="text"
                value={config.githubClientId}
                onChange={(e) => updateConfig("githubClientId", e.target.value)}
                className="px-3 py-2 bg-surface dark:bg-[#12100e] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono"
              />
              <QuoteHint show={containsQuote(config.githubClientId)} />
            </div>
            <div className="flex flex-col gap-1">
              <label className="font-bold text-muted uppercase">
                GITHUB_CLIENT_SECRET
              </label>
              <input
                type="password"
                value={config.githubClientSecret}
                onChange={(e) =>
                  updateConfig("githubClientSecret", e.target.value)
                }
                className="px-3 py-2 bg-surface dark:bg-[#12100e] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono"
              />
              <QuoteHint show={containsQuote(config.githubClientSecret)} />
            </div>
          </div>
        )}
      </div>

      {/* Google OAuth */}
      <div className="p-4 bg-surface-low dark:bg-[#1a1714] rounded-xl border border-black/10 dark:border-[#2e2924] flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-text dark:text-[#f0ebe2] flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-red-500" /> Google OAuth SSO
          </span>
          <input
            type="checkbox"
            checked={config.enableGoogleAuth}
            onChange={(e) => updateConfig("enableGoogleAuth", e.target.checked)}
            className="w-4 h-4 rounded border-gray-700 bg-gray-900 text-accent focus:ring-accent"
          />
        </div>

        {config.enableGoogleAuth && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs pt-1">
            <div className="flex flex-col gap-1">
              <label className="font-bold text-muted uppercase">
                GOOGLE_CLIENT_ID
              </label>
              <input
                type="text"
                value={config.googleClientId}
                onChange={(e) => updateConfig("googleClientId", e.target.value)}
                className="px-3 py-2 bg-surface dark:bg-[#12100e] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono"
              />
              <QuoteHint show={containsQuote(config.googleClientId)} />
            </div>
            <div className="flex flex-col gap-1">
              <label className="font-bold text-muted uppercase">
                GOOGLE_CLIENT_SECRET
              </label>
              <input
                type="password"
                value={config.googleClientSecret}
                onChange={(e) =>
                  updateConfig("googleClientSecret", e.target.value)
                }
                className="px-3 py-2 bg-surface dark:bg-[#12100e] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono"
              />
              <QuoteHint show={containsQuote(config.googleClientSecret)} />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
