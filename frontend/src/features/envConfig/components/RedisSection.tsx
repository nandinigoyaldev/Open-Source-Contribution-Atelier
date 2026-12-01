import { Layers } from "lucide-react";
import type { ConfigState, UpdateConfig } from "../config";
import { containsQuote } from "../envTemplates";
import { QuoteHint } from "./QuoteHint";

interface RedisSectionProps {
  config: ConfigState;
  updateConfig: UpdateConfig;
}

export function RedisSection({ config, updateConfig }: RedisSectionProps) {
  return (
    <div className="p-5 bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2e2924] rounded-2xl flex flex-col gap-4 shadow-sm">
      <h3 className="text-base font-bold text-text dark:text-[#f0ebe2] flex items-center gap-2">
        <Layers className="w-5 h-5 text-purple-500" /> 3. Redis Cache &
        WebSockets Layer
      </h3>

      <div className="grid grid-cols-3 gap-3">
        {[
          {
            id: "disabled",
            label: "In-Memory",
            desc: "No Redis Required",
          },
          {
            id: "redis",
            label: "Local Redis",
            desc: "redis://localhost:6379",
          },
          {
            id: "upstash",
            label: "Upstash Redis",
            desc: "Cloud Serverless Redis",
          },
        ].map((item) => (
          <button
            key={item.id}
            onClick={() => updateConfig("redisMode", item.id as any)}
            className={`p-3 rounded-xl border text-left flex flex-col gap-1 transition-all ${
              config.redisMode === item.id
                ? "bg-purple-500/15 border-purple-500 text-purple-600 dark:text-purple-400 font-black shadow-card-sm"
                : "bg-surface-low dark:bg-[#1a1714] border-black/10 dark:border-[#2e2924] text-muted hover:text-text"
            }`}
          >
            <span className="text-xs font-bold">{item.label}</span>
            <span className="text-[10px] opacity-75">{item.desc}</span>
          </button>
        ))}
      </div>

      {config.redisMode !== "disabled" && (
        <div className="flex flex-col gap-1 text-xs pt-2">
          <label className="font-bold text-muted uppercase">REDIS_URL</label>
          <input
            type="text"
            value={config.redisUrl}
            onChange={(e) => updateConfig("redisUrl", e.target.value)}
            className="px-3 py-2 bg-surface-low dark:bg-[#1a1714] border border-black/20 dark:border-[#2e2924] rounded-lg font-mono text-xs"
          />
          <QuoteHint show={containsQuote(config.redisUrl)} />
        </div>
      )}
    </div>
  );
}
