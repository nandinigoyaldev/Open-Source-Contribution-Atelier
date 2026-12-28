export interface SignedUploadTarget {
  uploadUrl: string;
  expiresAt: number; // epoch seconds
}

export interface UploadWithRefreshOptions {
  initialTarget: SignedUploadTarget;
  refreshUrl: () => Promise<SignedUploadTarget>;
  uploadFn: (url: string) => Promise<{ ok: boolean; status: number }>;
  nowSeconds?: () => number;
  skewSeconds?: number;
}

export const RETRY_FAILED_MESSAGE =
  "Upload failed after refreshing the expired link. Please try selecting your file again.";

export function isUrlExpired(expiresAt: number, nowSeconds = Date.now() / 1000, skewSeconds = 5): boolean {
  return nowSeconds + skewSeconds >= expiresAt;
}

export async function uploadWithSignedUrlRefresh({
  initialTarget,
  refreshUrl,
  uploadFn,
  nowSeconds = () => Date.now() / 1000,
  skewSeconds = 5,
}: UploadWithRefreshOptions): Promise<{ ok: boolean; status: number; retried: boolean; error?: string }> {
  let target = initialTarget;
  let refreshed = false;

  // Detect expiry before upload where possible
  if (isUrlExpired(target.expiresAt, nowSeconds(), skewSeconds)) {
    target = await refreshUrl();
    refreshed = true;
  }

  let res = await uploadFn(target.uploadUrl);
  if (res.ok) {
    return { ok: true, status: res.status, retried: refreshed };
  }

  // Refresh and retry once on 403 (never loop indefinitely)
  if (res.status === 403 && !refreshed) {
    target = await refreshUrl();
    refreshed = true;
    res = await uploadFn(target.uploadUrl);
    if (res.ok) {
      return { ok: true, status: res.status, retried: true };
    }
    return {
      ok: false,
      status: res.status,
      retried: true,
      error: RETRY_FAILED_MESSAGE,
    };
  }

  return {
    ok: false,
    status: res.status,
    retried: refreshed,
    error: res.status === 403 ? RETRY_FAILED_MESSAGE : `Upload failed with status ${res.status}. Please try again.`,
  };
}
