import { useMemo, useState } from "react";
import { Download, Sliders } from "lucide-react";
import { toast } from "react-hot-toast";
import {
  DEFAULT_CONFIG,
  type ConfigState,
  type EnvTarget,
  type UpdateConfig,
} from "../features/envConfig/config";
import {
  buildBackendEnv,
  buildFrontendEnv,
  appendCustomEnvVariables,
  canDownloadEnv,
  getDuplicateEnvKeys,
  getDuplicateEnvKeysInContent,
  mergeDuplicateEnvRows,
  type EnvVariableRow,
  generateSecretKey,
  getPlaceholderWarnings,
  getQuoteIssues,
} from "../features/envConfig/envTemplates";
import { AiSection } from "../features/envConfig/components/AiSection";
import { ApplicationSection } from "../features/envConfig/components/ApplicationSection";
import { DatabaseSection } from "../features/envConfig/components/DatabaseSection";
import { OAuthSection } from "../features/envConfig/components/OAuthSection";
import { PreviewPanel } from "../features/envConfig/components/PreviewPanel";
import { CustomVariablesSection } from "../features/envConfig/components/CustomVariablesSection";
import { RedisSection } from "../features/envConfig/components/RedisSection";

export function EnvConfigGeneratorPage() {
  const [config, setConfig] = useState<ConfigState>(DEFAULT_CONFIG);
  const [activeTab, setActiveTab] = useState<EnvTarget>("backend");
  const [customRows, setCustomRows] = useState<EnvVariableRow[]>([]);
  const [copiedBackend, setCopiedBackend] = useState(false);
  const [copiedFrontend, setCopiedFrontend] = useState(false);

  const updateConfig: UpdateConfig = (key, value) => {
    setConfig((prev) => ({ ...prev, [key]: value }));
  };

  const generateRandomSecretKey = () => {
    updateConfig("secretKey", generateSecretKey());
    toast.success("Generated new 48-character Django SECRET_KEY");
  };

  const backendEnv = useMemo(
    () => appendCustomEnvVariables(buildBackendEnv(config), customRows),
    [config, customRows],
  );
  const frontendEnv = useMemo(() => buildFrontendEnv(config), [config]);
  const warnings = useMemo(() => getPlaceholderWarnings(config), [config]);
  const quoteIssues = useMemo(() => getQuoteIssues(config), [config]);
  const backendDuplicateKeys = useMemo(
    () => getDuplicateEnvKeysInContent(backendEnv),
    [backendEnv],
  );
  const frontendDuplicateKeys = useMemo(
    () => getDuplicateEnvKeysInContent(frontendEnv),
    [frontendEnv],
  );
  const customDuplicateKeys = useMemo(
    () => getDuplicateEnvKeys(customRows),
    [customRows],
  );

  const handleCopy = (type: EnvTarget) => {
    const text = type === "backend" ? backendEnv : frontendEnv;
    navigator.clipboard.writeText(text);
    if (type === "backend") {
      setCopiedBackend(true);
      setTimeout(() => setCopiedBackend(false), 2000);
      toast.success("Copied backend/.env to clipboard!");
    } else {
      setCopiedFrontend(true);
      setTimeout(() => setCopiedFrontend(false), 2000);
      toast.success("Copied frontend/.env to clipboard!");
    }
  };

  const handleDownload = (type: EnvTarget) => {
    if (!canDownloadEnv(type === "backend" ? backendEnv : frontendEnv)) {
      return;
    }
    const text = type === "backend" ? backendEnv : frontendEnv;
    const filename = type === "backend" ? "backend.env" : "frontend.env";
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    toast.success(`Downloaded ${filename}`);
  };

  const canDownloadBoth =
    canDownloadEnv(backendEnv) && canDownloadEnv(frontendEnv);
  const combinedDuplicateKeys = [
    ...new Set([...backendDuplicateKeys, ...frontendDuplicateKeys]),
  ];

  const handleDownloadBoth = () => {
    if (!canDownloadBoth) return;
    handleDownload("backend");
    setTimeout(() => handleDownload("frontend"), 300);
  };

  return (
    <div className="w-full min-h-screen bg-surface dark:bg-[#0a0a0f] text-text dark:text-[#f0ebe2] p-4 md:p-8 space-y-8">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-6 border-b-2 border-black/10 dark:border-[#2e2924]">
        <div>
          <div className="flex items-center gap-3">
            <div className="p-3 rounded-2xl bg-accent/10 border border-accent/30 text-accent">
              <Sliders className="w-7 h-7" />
            </div>
            <div>
              <h1 className="text-3xl font-black tracking-tight text-text dark:text-[#f0ebe2] flex items-center gap-2">
                Environment Config Generator
              </h1>
              <p className="text-sm font-medium text-muted dark:text-[#c4bbae] mt-1">
                Interactive setup wizard to configure services (Database, OAuth,
                Redis, AI) and generate ready-to-use{" "}
                <code className="font-mono text-accent">.env</code> files.
              </p>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            disabled={!canDownloadBoth}
            title={
              canDownloadBoth
                ? undefined
                : `Download blocked: duplicate key(s) ${combinedDuplicateKeys.join(", ")}. Rename or remove duplicate rows first.`
            }
            onClick={handleDownloadBoth}
            className="flex items-center gap-2 px-4 py-2.5 bg-accent text-white font-bold text-xs rounded-xl hover:bg-accent/90 transition-all shadow-card-sm"
          >
            <Download className="w-4 h-4" /> Download Both Files
          </button>
        </div>
      </div>

      {/* Main 2-Column Grid: Config Controls vs Live Code Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        {/* Left Column: Interactive Controls (7 cols) */}
        <div className="lg:col-span-7 flex flex-col gap-6">
          <ApplicationSection
            config={config}
            updateConfig={updateConfig}
            onGenerateKey={generateRandomSecretKey}
          />
          <DatabaseSection config={config} updateConfig={updateConfig} />
          <RedisSection config={config} updateConfig={updateConfig} />
          <OAuthSection config={config} updateConfig={updateConfig} />
          <AiSection config={config} updateConfig={updateConfig} />
          <CustomVariablesSection
            rows={customRows}
            duplicateKeys={backendDuplicateKeys}
            canMergeDuplicates={customDuplicateKeys.length > 0}
            onChange={setCustomRows}
            onMergeDuplicates={() =>
              setCustomRows((rows) => mergeDuplicateEnvRows(rows))
            }
          />
        </div>

        {/* Right Column: Live Code Preview & Export Panel (5 cols) */}
        <PreviewPanel
          warnings={warnings}
          quoteIssues={quoteIssues}
          backendDuplicateKeys={backendDuplicateKeys}
          frontendDuplicateKeys={frontendDuplicateKeys}
          canMergeDuplicates={customDuplicateKeys.length > 0}
          activeTab={activeTab}
          onTabChange={setActiveTab}
          backendEnv={backendEnv}
          frontendEnv={frontendEnv}
          copiedBackend={copiedBackend}
          copiedFrontend={copiedFrontend}
          onCopy={handleCopy}
          onDownload={handleDownload}
        />
      </div>
    </div>
  );
}

export default EnvConfigGeneratorPage;
