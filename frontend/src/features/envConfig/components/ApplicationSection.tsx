import { Server, Sparkles } from "lucide-react";
import type { ConfigState, UpdateConfig } from "../config";
import { containsQuote } from "../envTemplates";
import { QuoteHint } from "./QuoteHint";

interface ApplicationSectionProps {
  config: ConfigState;
  updateConfig: UpdateConfig;
  onGenerateKey: () => void;
}

export function ApplicationSection({
  config,
  updateConfig,
  onGenerateKey,
}: ApplicationSectionProps) {
  return (
    <div className="p-5 bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2e2924] rounded-2xl flex flex-col gap-4 shadow-sm">
      <h3 className="text-base font-bold text-text dark:text-[#f0ebe2] flex items-center gap-2">
        <Server className="w-5 h-5 text-blue-500" /> 1. Core Application &
        Environment
      </h3>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
        <div className="flex flex-col gap-1.5">
          <label className="font-bold text-muted uppercase">
            Environment Mode
          </label>
          <select
            value={config.djangoEnv}
            onChange={(e) => updateConfig("djangoEnv", e.target.value as any)}
            className="px-3 py-2 bg-surface-low dark:bg-[#1a1714] border border-black/20 dark:border-[#2e2924] rounded-lg font-bold text-text dark:text-[#f0ebe2]"
          >
            <option value="development">Development</option>
            <option value="production">Production</option>
          </select>
        </div>

        <div className="flex flex-col gap-1.5">
          <label className="font-bold text-muted uppercase">Debug Mode</label>
          <button
            type="button"
            onClick={() => updateConfig("debug", !config.debug)}
            className={`px-3 py-2 rounded-lg font-bold flex items-center justify-between border transition-all ${
              config.debug
                ? "bg-green-500/15 text-green-600 dark:text-green-400 border-green-500/40"
                : "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/40"
            }`}
          >
            <span>DEBUG={config.debug ? "True" : "False"}</span>
            <span className="text-[10px] font-extrabold uppercase px-2 py-0.5 rounded bg-black/10 dark:bg-white/10">
              {config.debug ? "Dev Mode" : "Production"}
            </span>
          </button>
        </div>

        <div className="md:col-span-2 flex flex-col gap-1.5">
          <div className="flex items-center justify-between">
            <label className="font-bold text-muted uppercase">
              Django SECRET_KEY
            </label>
            <button
              onClick={onGenerateKey}
              className="text-[11px] font-extrabold text-accent hover:underline flex items-center gap-1"
            >
              <Sparkles className="w-3 h-3" /> Generate Secure Key
            </button>
          </div>
          <input
            type="text"
            value={config.secretKey}
            onChange={(e) => updateConfig("secretKey", e.target.value)}
            className="px-3 py-2 bg-surface-low dark:bg-[#1a1714] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono text-xs text-text dark:text-[#f0ebe2]"
          />
          <QuoteHint show={containsQuote(config.secretKey)} />
        </div>
      </div>
    </div>
  );
}
