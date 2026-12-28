import { QueryClient } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchApi } from "./api";
import { ApiError } from "./apiErrors";
import { queryClient, queryRetryDelay, shouldRetryQuery } from "./queryClient";

/** A client with the app's retry rule, without the waiting. */
function testClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: shouldRetryQuery, retryDelay: 0 } },
  });
}

function jsonResponse(status: number) {
  return new Response(JSON.stringify({}), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("query retry rule", () => {
  it("is what the shared client uses", () => {
    const defaults = queryClient.getDefaultOptions();
    expect(defaults.queries?.retry).toBe(shouldRetryQuery);
    expect(defaults.queries?.retryDelay).toBe(queryRetryDelay);
    expect(defaults.mutations?.retry).toBeUndefined();
  });

  it("retries a failing read three times, then gives up with the error", async () => {
    const queryFn = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(
      testClient().fetchQuery({ queryKey: ["flaky"], queryFn }),
    ).rejects.toThrow("Failed to fetch");
    expect(queryFn).toHaveBeenCalledTimes(4);
  });

  it.each([400, 401, 403, 404, 409, 422, 429])(
    "never retries a %i response",
    (status) => {
      expect(shouldRetryQuery(0, new ApiError("nope", { status }))).toBe(false);
      // axios errors carry the status on the error object too
      const axiosLike = Object.assign(new Error("nope"), { status });
      expect(shouldRetryQuery(0, axiosLike)).toBe(false);
    },
  );

  it("retries a 5xx that did not come through fetchApi", () => {
    const error = new ApiError("down", { status: 503, retryable: true });
    expect(shouldRetryQuery(0, error)).toBe(true);
    expect(shouldRetryQuery(3, error)).toBe(false);
  });

  it.each([503, 400])(
    "adds no retries on top of fetchApi's own for a %i",
    async (status) => {
      vi.spyOn(console, "error").mockImplementation(() => {});
      const fetchSpy = vi
        .spyOn(globalThis, "fetch")
        .mockImplementation(async () => jsonResponse(status));
      const options = { requireAuth: false, baseDelayMs: 0 };

      await expect(
        testClient().fetchQuery({
          queryKey: ["via-fetchApi", status],
          queryFn: () => fetchApi("/things/", options),
        }),
      ).rejects.toBeInstanceOf(ApiError);
      // fetchApi alone: 1 attempt plus 3 retries for 503, 1 attempt for 400
      expect(fetchSpy).toHaveBeenCalledTimes(status === 503 ? 4 : 1);
    },
  );

  it("backs off exponentially with jitter and a cap", () => {
    vi.spyOn(Math, "random").mockReturnValue(0.5);
    expect([0, 1, 2].map(queryRetryDelay)).toEqual([500, 1000, 2000]);
    expect(queryRetryDelay(20)).toBe(5000);
  });
});
