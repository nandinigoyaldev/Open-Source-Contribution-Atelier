import { useEffect, useState } from "react";
import { Copy } from "lucide-react";
import { version } from "../../package.json";
import { useClipboard } from "../hooks/useClipboard";

export function SystemDiagnostics() {
  const [userAgent, setUserAgent] = useState("Unavailable");
  const [viewport, setViewport] = useState("Unavailable");
  const [quota, setQuota] = useState("Unavailable");
  const { copy, status } = useClipboard();

  useEffect(() => {
    setUserAgent(navigator.userAgent || "Unavailable");
    const updateViewport = () =>
      setViewport(`${window.innerWidth} × ${window.innerHeight} px`);
    updateViewport();
    window.addEventListener("resize", updateViewport);

    let active = true;
    if (navigator.storage?.estimate) {
      navigator.storage
        .estimate()
        .then((estimate) => {
          if (active && typeof estimate.quota === "number") {
            setQuota(`${(estimate.quota / 1024 ** 3).toFixed(2)} GiB`);
          }
        })
        .catch(() => {});
    }
    return () => {
      active = false;
      window.removeEventListener("resize", updateViewport);
    };
  }, []);

  const diagnostics = [
    ["App version", version],
    ["User agent", userAgent],
    ["Viewport", viewport],
    ["Storage quota", quota],
  ];

  return (
    <section
      aria-labelledby="diagnostics-heading"
      className="mt-8 rounded-2xl border-2 border-black bg-white p-6 dark:border-[#2e2924] dark:bg-[#1f1c18]"
    >
      <h2
        id="diagnostics-heading"
        className="text-xl font-black uppercase text-black dark:text-white"
      >
        Diagnostic information
      </h2>
      <p className="mt-1 text-sm text-gray-600 dark:text-gray-300">
        Copy these details when reporting a problem.
      </p>
      <dl className="mt-4 space-y-3 text-sm">
        {diagnostics.map(([label, value]) => (
          <div
            key={label}
            className="sm:grid sm:grid-cols-[9rem_minmax(0,1fr)] sm:gap-3"
          >
            <dt className="font-bold text-gray-700 dark:text-gray-300">
              {label}
            </dt>
            <dd className="min-w-0 break-words text-gray-900 dark:text-gray-100">
              {value}
            </dd>
          </div>
        ))}
      </dl>
      <button
        type="button"
        onClick={() =>
          void copy(
            `### System information\n${diagnostics.map(([label, value]) => `- **${label}:** ${value}`).join("\n")}`,
          )
        }
        className="mt-5 inline-flex items-center gap-2 rounded-xl border-2 border-black bg-amber-400 px-4 py-2 text-sm font-bold text-black shadow-card-sm hover:bg-amber-300"
      >
        <Copy size={16} aria-hidden="true" /> Copy System Info
      </button>
      <p
        role="status"
        aria-live="polite"
        className="mt-2 text-sm text-gray-700 dark:text-gray-300"
      >
        {status === "success"
          ? "System information copied."
          : status === "error"
            ? "Could not copy system information. Please copy the details manually."
            : ""}
      </p>
    </section>
  );
}
