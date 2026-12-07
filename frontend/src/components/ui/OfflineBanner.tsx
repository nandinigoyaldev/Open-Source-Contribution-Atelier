import React, { useState, useEffect, useRef } from "react";
import { useOnlineStatus } from "../../hooks/useOnlineStatus";
import { WifiOff, CheckCircle2, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  getPendingQueueSummary,
  retryPendingActions,
  subscribePendingQueue,
  type PendingQueueSummary,
} from "../../lib/offlineQueueStatus";

export function OfflineBanner() {
  const { isOnline, wasOffline } = useOnlineStatus();
  const [showReconnected, setShowReconnected] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const { t, i18n } = useTranslation();
  const [queue, setQueue] = useState<PendingQueueSummary | null>(null);
  const [retrying, setRetrying] = useState(false);
  const [outcome, setOutcome] = useState<
    "success" | "failed" | "unavailable" | null
  >(null);
  const retryingRef = useRef(false);
  const mountedRef = useRef(false);

  useEffect(() => {
    let active = true;
    mountedRef.current = true;
    let version = 0;
    const refresh = () => {
      const current = ++version;
      getPendingQueueSummary()
        .then((summary) => {
          if (active && current === version) setQueue(summary);
        })
        .catch(() => {
          if (active && current === version) setQueue(null);
        });
    };
    const unsubscribe = subscribePendingQueue(refresh);
    refresh();
    return () => {
      active = false;
      mountedRef.current = false;
      unsubscribe();
    };
  }, []);

  const handleRetry = async () => {
    if (retryingRef.current) return;
    retryingRef.current = true;
    setRetrying(true);
    setOutcome(null);
    const result = await retryPendingActions();
    retryingRef.current = false;
    if (mountedRef.current) {
      setOutcome(result);
      setRetrying(false);
    }
  };

  useEffect(() => {
    if (!isOnline) {
      setShowReconnected(false);
      setDismissed(false);
    } else if (wasOffline) {
      // Dismissing the offline banner must not hide the confirmation that the network is back.
      setDismissed(false);
      setShowReconnected(true);
      const timer = setTimeout(() => {
        setShowReconnected(false);
      }, 3000);
      return () => clearTimeout(timer);
    }
  }, [isOnline, wasOffline]);

  if (dismissed) return null;

  if (!isOnline || (queue && queue.count > 0) || outcome) {
    return (
      <div
        role="alert"
        aria-live="assertive"
        className="fixed inset-x-0 top-0 z-50 bg-amber-400 text-black border-b-4 border-black font-black px-4 py-3 flex items-center justify-between shadow-card animate-fadeIn shrink-0"
      >
        <div className="flex items-center gap-2 text-xs sm:text-sm font-black uppercase">
          <WifiOff className="w-4 h-4 shrink-0 animate-pulse text-black" />
          <div>
            {!isOnline && (
              <span>
                ⚡ You are offline. Changes will sync automatically when back
                online.
              </span>
            )}
            {queue && (
              <span> {t("offlineQueue.pending", { count: queue.count })}</span>
            )}
            {queue?.oldest != null && (
              <span>
                {" "}
                {t("offlineQueue.oldest", {
                  time: new Date(queue.oldest).toLocaleString(
                    i18n.resolvedLanguage || i18n.language,
                  ),
                })}
              </span>
            )}
            {outcome && (
              <span role="status" aria-live="polite">
                {" "}
                {t(`offlineQueue.${outcome}`)}
              </span>
            )}
          </div>
          {queue && queue.count > 0 && (
            <button
              type="button"
              onClick={handleRetry}
              disabled={retrying}
              className="border-2 border-black bg-white hover:bg-gray-100 px-2 py-1 rounded-lg disabled:opacity-50"
            >
              {t(retrying ? "offlineQueue.retrying" : "offlineQueue.retry")}
            </button>
          )}
        </div>
        <button
          onClick={() => setDismissed(true)}
          className="border-2 border-black bg-white hover:bg-gray-100 p-1 rounded-lg transition-all"
          aria-label="Dismiss offline banner"
        >
          <X className="w-3.5 h-3.5 text-black" />
        </button>
      </div>
    );
  }

  if (showReconnected) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="fixed inset-x-0 top-0 z-50 bg-emerald-400 text-black border-b-4 border-black font-black px-4 py-3 flex items-center justify-between shadow-card animate-fadeIn shrink-0"
      >
        <div className="flex items-center gap-2 text-xs sm:text-sm font-black uppercase">
          <CheckCircle2 className="w-4 h-4 shrink-0 text-black" />
          <span>🟢 Reconnected</span>
        </div>
        <button
          onClick={() => setShowReconnected(false)}
          className="border-2 border-black bg-white hover:bg-gray-100 p-1 rounded-lg transition-all"
          aria-label="Close notification"
        >
          <X className="w-3.5 h-3.5 text-black" />
        </button>
      </div>
    );
  }

  return null;
}

export default OfflineBanner;
