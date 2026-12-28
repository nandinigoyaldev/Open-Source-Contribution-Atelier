import { describe, expect, it } from "vitest";
import { parseApiError } from "../parseApiError";

describe("parseApiError", () => {
  it("parses the new unified error envelope", () => {
    const parsed = parseApiError({
      error: {
        code: "VALIDATION_ERROR",
        message: "Validation failed.",
        field_errors: { email: ["Invalid email"] },
        request_id: "req-123",
      },
    });
    expect(parsed).toEqual({
      code: "VALIDATION_ERROR",
      message: "Validation failed.",
      fieldErrors: { email: ["Invalid email"] },
      requestId: "req-123",
    });
  });

  it("parses legacy DRF detail and field dicts during migration", () => {
    expect(parseApiError({ detail: "Not found." }).message).toBe("Not found.");
    const fieldErr = parseApiError({ username: ["Required."] });
    expect(fieldErr.fieldErrors).toEqual({ username: ["Required."] });
  });
});
