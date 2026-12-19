import { describe, expect, it, vi } from "vitest";
import { RETRY_FAILED_MESSAGE, uploadWithSignedUrlRefresh } from "../signedUpload";

describe("uploadWithSignedUrlRefresh", () => {
  it("refreshes once on 403 and succeeds on retry", async () => {
    const refreshUrl = vi.fn().mockResolvedValue({
      uploadUrl: "https://storage.example.com/fresh",
      expiresAt: 2000,
    });
    const uploadFn = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, status: 403 })
      .mockResolvedValueOnce({ ok: true, status: 200 });

    const result = await uploadWithSignedUrlRefresh({
      initialTarget: { uploadUrl: "https://storage.example.com/stale", expiresAt: 1500 },
      refreshUrl,
      uploadFn,
      nowSeconds: () => 1000,
    });

    expect(result).toEqual({ ok: true, status: 200, retried: true });
    expect(refreshUrl).toHaveBeenCalledTimes(1);
    expect(uploadFn).toHaveBeenCalledTimes(2);
  });

  it("stops after one retry and returns an actionable error message", async () => {
    const refreshUrl = vi.fn().mockResolvedValue({
      uploadUrl: "https://storage.example.com/fresh",
      expiresAt: 2000,
    });
    const uploadFn = vi.fn().mockResolvedValue({ ok: false, status: 403 });

    const result = await uploadWithSignedUrlRefresh({
      initialTarget: { uploadUrl: "https://storage.example.com/stale", expiresAt: 1500 },
      refreshUrl,
      uploadFn,
      nowSeconds: () => 1000,
    });

    expect(result.ok).toBe(false);
    expect(result.retried).toBe(true);
    expect(result.error).toBe(RETRY_FAILED_MESSAGE);
    expect(refreshUrl).toHaveBeenCalledTimes(1);
    expect(uploadFn).toHaveBeenCalledTimes(2);
  });

  it("refreshes proactively when URL is already expired before upload", async () => {
    const refreshUrl = vi.fn().mockResolvedValue({
      uploadUrl: "https://storage.example.com/fresh",
      expiresAt: 2000,
    });
    const uploadFn = vi.fn().mockResolvedValue({ ok: true, status: 200 });

    const result = await uploadWithSignedUrlRefresh({
      initialTarget: { uploadUrl: "https://storage.example.com/expired", expiresAt: 1000 },
      refreshUrl,
      uploadFn,
      nowSeconds: () => 1000,
    });

    expect(result.ok).toBe(true);
    expect(refreshUrl).toHaveBeenCalledTimes(1);
    expect(uploadFn).toHaveBeenCalledWith("https://storage.example.com/fresh");
  });
});
