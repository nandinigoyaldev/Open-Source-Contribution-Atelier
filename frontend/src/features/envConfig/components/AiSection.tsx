import { Cpu } from "lucide-react";
import type { ConfigState, UpdateConfig } from "../config";
import { containsQuote } from "../envTemplates";
import { QuoteHint } from "./QuoteHint";

interface AiSectionProps {
  config: ConfigState;
  updateConfig: UpdateConfig;
}

export function AiSection({ config, updateConfig }: AiSectionProps) {
  return (
    <div className="p-5 bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2e2924] rounded-2xl flex flex-col gap-4 shadow-sm">
      <h3 className="text-base font-bold text-text dark:text-[#f0ebe2] flex items-center gap-2">
        <Cpu className="w-5 h-5 text-sky-500" /> 5. AI Tutor & Machine Learning
        Providers
      </h3>

      {/* OpenAI */}
      <div className="p-4 bg-surface-low dark:bg-[#1a1714] rounded-xl border border-black/10 dark:border-[#2e2924] flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-text dark:text-[#f0ebe2]">
            OpenAI API Integration
          </span>
          <input
            type="checkbox"
            checked={config.enableOpenAi}
            onChange={(e) => updateConfig("enableOpenAi", e.target.checked)}
            className="w-4 h-4 rounded border-gray-700 bg-gray-900 text-accent focus:ring-accent"
          />
        </div>

        {config.enableOpenAi && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs pt-1">
            <div className="flex flex-col gap-1">
              <label className="font-bold text-muted uppercase">
                OPENAI_API_KEY
              </label>
              <input
                type="password"
                value={config.openaiApiKey}
                onChange={(e) => updateConfig("openaiApiKey", e.target.value)}
                className="px-3 py-2 bg-surface dark:bg-[#12100e] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono"
              />
              <QuoteHint show={containsQuote(config.openaiApiKey)} />
            </div>
            <div className="flex flex-col gap-1">
              <label className="font-bold text-muted uppercase">
                LLM_MODEL
              </label>
              <select
                value={config.llmModel}
                onChange={(e) => updateConfig("llmModel", e.target.value)}
                className="px-3 py-2 bg-surface dark:bg-[#12100e] border border-black/20 dark:border-[#2e2924] rounded-lg font-bold"
              >
                <option value="gpt-4o-mini">gpt-4o-mini (Fast & Budget)</option>
                <option value="gpt-4o">gpt-4o (High Performance)</option>
                <option value="gpt-3.5-turbo">gpt-3.5-turbo</option>
              </select>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
