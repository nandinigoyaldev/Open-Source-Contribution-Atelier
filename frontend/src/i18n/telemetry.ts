/**
 * Runtime telemetry for missing translation keys, locale fallback hits,
 * and ICU format errors in non-production and sampled production environments.
 */

export type TelemetryEventType =
  | "missing_key"
  | "fallback_hit"
  | "icu_format_error";

export interface TelemetryEvent {
  key: string;
  type: TelemetryEventType;
  locale: string;
  resolvedLocale?: string;
  fallbackChain?: string[];
  count: number;
  url: string;
  firstSeen: string;
  lastSeen: string;
  error?: string;
}

export interface I18nTelemetryConfig {
  enabled: boolean;
  sampleRate: number; // 0.0 to 1.0 (e.g. 0.1 for 10% sampling in production)
  flushIntervalMs: number;
  maxBatchSize: number;
  endpoint: string;
}

const isDev =
  typeof import.meta !== "undefined" && import.meta.env
    ? Boolean(import.meta.env.DEV)
    : false;

const sampleRateFromEnv =
  typeof import.meta !== "undefined" &&
  import.meta.env &&
  import.meta.env.VITE_I18N_TELEMETRY_SAMPLE_RATE
    ? parseFloat(import.meta.env.VITE_I18N_TELEMETRY_SAMPLE_RATE)
    : isDev
      ? 1.0
      : 0.1;

export const defaultConfig: I18nTelemetryConfig = {
  enabled: true,
  sampleRate: isNaN(sampleRateFromEnv) ? 0.1 : sampleRateFromEnv,
  flushIntervalMs: 10000,
  maxBatchSize: 25,
  endpoint: "/api/i18n/telemetry/",
};

class I18nTelemetryManager {
  private config: I18nTelemetryConfig;
  private buffer: Map<string, TelemetryEvent> = new Map();
  private flushTimer: any = null;
  private isSampled: boolean;

  constructor(config: Partial<I18nTelemetryConfig> = {}) {
    this.config = { ...defaultConfig, ...config };
    // Decide sampling once per session in browser environments
    this.isSampled = Math.random() < this.config.sampleRate;

    if (typeof window !== "undefined") {
      // Expose debug registry in window for inspection and tests
      (window as any).__I18N_TELEMETRY__ = {
        getReport: () => Array.from(this.buffer.values()),
        getMissingKeys: () =>
          Array.from(this.buffer.values()).filter(
            (e) => e.type === "missing_key",
          ),
        getFallbackHits: () =>
          Array.from(this.buffer.values()).filter(
            (e) => e.type === "fallback_hit",
          ),
        clear: () => this.buffer.clear(),
        flush: () => this.flush(),
      };

      // Flush before page unloads
      window.addEventListener("pagehide", () => this.flush());
      document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "hidden") {
          this.flush();
        }
      });
    }
  }

  /**
   * Record a missing translation key event (key not found in any translation dictionary).
   */
  public recordMissingKey(params: {
    key: string;
    locale: string;
    fallbackChain?: string[];
  }): void {
    if (!this.config.enabled) return;

    const eventKey = `missing:${params.locale}:${params.key}`;
    this.recordEvent(eventKey, {
      key: params.key,
      type: "missing_key",
      locale: params.locale,
      fallbackChain: params.fallbackChain,
      resolvedLocale: undefined,
    });

    if (isDev) {
      console.warn(
        `[i18n telemetry] Missing translation key: "${params.key}" for locale "${params.locale}". Fallback chain:`,
        params.fallbackChain,
      );
    }
  }

  /**
   * Record a locale fallback hit (key was missing in requested locale but served from a fallback locale).
   */
  public recordFallbackHit(params: {
    key: string;
    requestedLocale: string;
    resolvedLocale: string;
    fallbackChain?: string[];
  }): void {
    if (!this.config.enabled) return;

    const eventKey = `fallback:${params.requestedLocale}:${params.resolvedLocale}:${params.key}`;
    this.recordEvent(eventKey, {
      key: params.key,
      type: "fallback_hit",
      locale: params.requestedLocale,
      resolvedLocale: params.resolvedLocale,
      fallbackChain: params.fallbackChain,
    });

    if (isDev) {
      console.info(
        `[i18n telemetry] Fallback resolution: "${params.key}" [${params.requestedLocale} -> ${params.resolvedLocale}]`,
      );
    }
  }

  /**
   * Record an ICU formatting or pluralization error.
   */
  public recordIcuError(params: {
    key: string;
    locale: string;
    error: Error;
  }): void {
    if (!this.config.enabled) return;

    const eventKey = `icu_error:${params.locale}:${params.key}`;
    this.recordEvent(eventKey, {
      key: params.key,
      type: "icu_format_error",
      locale: params.locale,
      error: params.error.message,
    });

    if (isDev) {
      console.error(
        `[i18n telemetry] ICU format error on key "${params.key}" in locale "${params.locale}":`,
        params.error,
      );
    }
  }

  private recordEvent(
    compositeKey: string,
    data: Omit<TelemetryEvent, "count" | "url" | "firstSeen" | "lastSeen">,
  ): void {
    const now = new Date().toISOString();
    const currentUrl =
      typeof window !== "undefined" ? window.location.pathname : "";

    const existing = this.buffer.get(compositeKey);
    if (existing) {
      existing.count += 1;
      existing.lastSeen = now;
    } else {
      this.buffer.set(compositeKey, {
        ...data,
        count: 1,
        url: currentUrl,
        firstSeen: now,
        lastSeen: now,
      });
    }

    // Schedule flush if buffer has items
    this.scheduleFlush();
  }

  private scheduleFlush(): void {
    if (this.buffer.size >= this.config.maxBatchSize) {
      this.flush();
      return;
    }

    if (!this.flushTimer && typeof window !== "undefined") {
      this.flushTimer = setTimeout(() => {
        this.flushTimer = null;
        this.flush();
      }, this.config.flushIntervalMs);
    }
  }

  /**
   * Send buffered telemetry batch to backend endpoint.
   */
  public async flush(): Promise<void> {
    if (this.flushTimer) {
      clearTimeout(this.flushTimer);
      this.flushTimer = null;
    }

    if (this.buffer.size === 0) return;

    // In production, check sampling rate
    if (!isDev && !this.isSampled) {
      this.buffer.clear();
      return;
    }

    const events = Array.from(this.buffer.values());
    this.buffer.clear();

    const payload = {
      timestamp: new Date().toISOString(),
      sample_rate: this.config.sampleRate,
      events,
    };

    const payloadStr = JSON.stringify(payload);

    try {
      if (
        typeof navigator !== "undefined" &&
        navigator.sendBeacon &&
        typeof Blob !== "undefined"
      ) {
        const blob = new Blob([payloadStr], {
          type: "application/json; charset=UTF-8",
        });
        const sent = navigator.sendBeacon(this.config.endpoint, blob);
        if (sent) return;
      }

      if (typeof fetch !== "undefined") {
        await fetch(this.config.endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: payloadStr,
          keepalive: true,
        });
      }
    } catch (err) {
      if (isDev) {
        console.warn("[i18n telemetry] Failed to flush telemetry batch:", err);
      }
    }
  }
}

export const i18nTelemetry = new I18nTelemetryManager();
