export interface ParsedApiError {
  code: string;
  message: string;
  fieldErrors: Record<string, string[]>;
  requestId: string | null;
}

export function parseApiError(payload: unknown, fallbackMessage = "Something went wrong."): ParsedApiError {
  if (payload && typeof payload === "object") {
    const obj = payload as Record<string, unknown>;

    // New unified error envelope
    if (obj.error && typeof obj.error === "object") {
      const err = obj.error as Record<string, unknown>;
      return {
        code: typeof err.code === "string" ? err.code : "API_ERROR",
        message: typeof err.message === "string" ? err.message : fallbackMessage,
        fieldErrors: (err.field_errors && typeof err.field_errors === "object"
          ? err.field_errors
          : {}) as Record<string, string[]>,
        requestId: typeof err.request_id === "string" ? err.request_id : null,
      };
    }

    // Legacy DRF { detail: "..." }
    if (typeof obj.detail === "string") {
      return { code: "LEGACY_ERROR", message: obj.detail, fieldErrors: {}, requestId: null };
    }

    // Legacy DRF field error dict
    const fieldErrors: Record<string, string[]> = {};
    for (const [k, v] of Object.entries(obj)) {
      fieldErrors[k] = Array.isArray(v) ? v.map(String) : [String(v)];
    }
    if (Object.keys(fieldErrors).length > 0) {
      return { code: "VALIDATION_ERROR", message: "Validation failed.", fieldErrors, requestId: null };
    }
  }

  if (typeof payload === "string" && payload.trim()) {
    return { code: "LEGACY_ERROR", message: payload, fieldErrors: {}, requestId: null };
  }

  return { code: "UNKNOWN_ERROR", message: fallbackMessage, fieldErrors: {}, requestId: null };
}
