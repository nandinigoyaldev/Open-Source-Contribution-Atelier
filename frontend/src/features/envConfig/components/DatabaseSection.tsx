import { Database } from "lucide-react";
import type { ConfigState, UpdateConfig } from "../config";
import { containsQuote } from "../envTemplates";
import { QuoteHint } from "./QuoteHint";

interface DatabaseSectionProps {
  config: ConfigState;
  updateConfig: UpdateConfig;
}

export function DatabaseSection({
  config,
  updateConfig,
}: DatabaseSectionProps) {
  return (
    <div className="p-5 bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2e2924] rounded-2xl flex flex-col gap-4 shadow-sm">
      <h3 className="text-base font-bold text-text dark:text-[#f0ebe2] flex items-center gap-2">
        <Database className="w-5 h-5 text-emerald-500" /> 2. Primary Database
        Engine
      </h3>

      <div className="grid grid-cols-3 gap-3">
        {[
          { id: "sqlite", label: "SQLite", desc: "Local Zero-Config" },
          {
            id: "postgres",
            label: "PostgreSQL",
            desc: "Docker / Standard",
          },
          {
            id: "neon",
            label: "Neon Postgres",
            desc: "Serverless Cloud",
          },
        ].map((item) => (
          <button
            key={item.id}
            onClick={() => updateConfig("dbEngine", item.id as any)}
            className={`p-3 rounded-xl border text-left flex flex-col gap-1 transition-all ${
              config.dbEngine === item.id
                ? "bg-accent/15 border-accent text-accent font-black shadow-card-sm"
                : "bg-surface-low dark:bg-[#1a1714] border-black/10 dark:border-[#2e2924] text-muted hover:text-text"
            }`}
          >
            <span className="text-xs font-bold">{item.label}</span>
            <span className="text-[10px] opacity-75">{item.desc}</span>
          </button>
        ))}
      </div>

      {config.dbEngine === "postgres" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs pt-2">
          <div className="flex flex-col gap-1">
            <label className="font-bold text-muted uppercase">DB User</label>
            <input
              type="text"
              value={config.dbUser}
              onChange={(e) => updateConfig("dbUser", e.target.value)}
              className="px-3 py-2 bg-surface-low dark:bg-[#1a1714] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono"
            />
            <QuoteHint show={containsQuote(config.dbUser)} />
          </div>
          <div className="flex flex-col gap-1">
            <label className="font-bold text-muted uppercase">
              DB Password
            </label>
            <input
              type="password"
              value={config.dbPassword}
              onChange={(e) => updateConfig("dbPassword", e.target.value)}
              className="px-3 py-2 bg-surface-low dark:bg-[#1a1714] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono"
            />
            <QuoteHint show={containsQuote(config.dbPassword)} />
          </div>
        </div>
      )}

      {config.dbEngine === "neon" && (
        <div className="flex flex-col gap-1 text-xs pt-2">
          <label className="font-bold text-muted uppercase">
            Neon Connection String (DATABASE_URL)
          </label>
          <input
            type="text"
            value={config.databaseUrl}
            onChange={(e) => updateConfig("databaseUrl", e.target.value)}
            className="px-3 py-2 bg-surface-low dark:bg-[#1a1714] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono"
          />
          <QuoteHint show={containsQuote(config.databaseUrl)} />
        </div>
      )}
    </div>
  );
}
