import { describe, expect, it } from "vitest";
import {
  buildConflictFileContent,
  buildScenarioDocument,
  curriculumConflictSnippet,
  slugifyScenarioId,
  suggestedContentPath,
  validateScenarioDraft,
  DEFAULT_SCENARIO_DRAFT,
} from "../lib/mergeConflictScenarioBuilder";

describe("mergeConflictScenarioBuilder", () => {
  it("slugifies scenario ids", () => {
    expect(slugifyScenarioId("API Version Conflict!")).toBe(
      "api-version-conflict",
    );
  });

describe("URL sharing", () => {
  it("round-trips a scenario with nested conflict blocks losslessly", async () => {
    const {
      DEFAULT_SCENARIO_DRAFT,
      encodeScenarioToShareParam,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const nestedDraft = {
      ...DEFAULT_SCENARIO_DRAFT,
      id: "nested-conflict",
      ours: "<<<<<<< HEAD\nconst a = 1;\n=======\nconst a = 2;\n>>>>>>> inner",
      theirs: "const a = 3;",
    };

    const encoded = encodeScenarioToShareParam(nestedDraft);
    const decoded = decodeScenarioFromShareParam(encoded);
    expect(decoded).toEqual({ ok: true, draft: nestedDraft });
  });

  it("returns a friendly error for malformed or oversized share links", async () => {
    const {
      MAX_SHARE_PAYLOAD_CHARS,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const malformed = decodeScenarioFromShareParam("not-valid-base64!!!");
    expect(malformed.ok).toBe(false);

    const oversized = decodeScenarioFromShareParam(
      "a".repeat(MAX_SHARE_PAYLOAD_CHARS + 1),
    );
    expect(oversized.ok).toBe(false);
  });
});

  it("builds conflict markers from base / ours / theirs", () => {
    const content = buildConflictFileContent({
      baseBranchName: "main",
      featureBranchName: "feat/x",
      base: "line0",
      ours: "ours-line",
      theirs: "theirs-line",
      after: "end",
    });

describe("URL sharing", () => {
  it("round-trips a scenario with nested conflict blocks losslessly", async () => {
    const {
      DEFAULT_SCENARIO_DRAFT,
      encodeScenarioToShareParam,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const nestedDraft = {
      ...DEFAULT_SCENARIO_DRAFT,
      id: "nested-conflict",
      ours: "<<<<<<< HEAD\nconst a = 1;\n=======\nconst a = 2;\n>>>>>>> inner",
      theirs: "const a = 3;",
    };

    const encoded = encodeScenarioToShareParam(nestedDraft);
    const decoded = decodeScenarioFromShareParam(encoded);
    expect(decoded).toEqual({ ok: true, draft: nestedDraft });
  });

  it("returns a friendly error for malformed or oversized share links", async () => {
    const {
      MAX_SHARE_PAYLOAD_CHARS,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const malformed = decodeScenarioFromShareParam("not-valid-base64!!!");
    expect(malformed.ok).toBe(false);

    const oversized = decodeScenarioFromShareParam(
      "a".repeat(MAX_SHARE_PAYLOAD_CHARS + 1),
    );
    expect(oversized.ok).toBe(false);
  });
});

    expect(content).toContain("line0");
    expect(content).toContain("<<<<<<< main");
    expect(content).toContain("ours-line");
    expect(content).toContain("=======");
    expect(content).toContain("theirs-line");
    expect(content).toContain(">>>>>>> feat/x");
    expect(content).toContain("end");
  });

describe("URL sharing", () => {
  it("round-trips a scenario with nested conflict blocks losslessly", async () => {
    const {
      DEFAULT_SCENARIO_DRAFT,
      encodeScenarioToShareParam,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const nestedDraft = {
      ...DEFAULT_SCENARIO_DRAFT,
      id: "nested-conflict",
      ours: "<<<<<<< HEAD\nconst a = 1;\n=======\nconst a = 2;\n>>>>>>> inner",
      theirs: "const a = 3;",
    };

    const encoded = encodeScenarioToShareParam(nestedDraft);
    const decoded = decodeScenarioFromShareParam(encoded);
    expect(decoded).toEqual({ ok: true, draft: nestedDraft });
  });

  it("returns a friendly error for malformed or oversized share links", async () => {
    const {
      MAX_SHARE_PAYLOAD_CHARS,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const malformed = decodeScenarioFromShareParam("not-valid-base64!!!");
    expect(malformed.ok).toBe(false);

    const oversized = decodeScenarioFromShareParam(
      "a".repeat(MAX_SHARE_PAYLOAD_CHARS + 1),
    );
    expect(oversized.ok).toBe(false);
  });
});

  it("validates incomplete drafts", () => {
    const issues = validateScenarioDraft({
      ...DEFAULT_SCENARIO_DRAFT,
      ours: "",
      theirs: "",
      base: "",
      after: "",
    });

describe("URL sharing", () => {
  it("round-trips a scenario with nested conflict blocks losslessly", async () => {
    const {
      DEFAULT_SCENARIO_DRAFT,
      encodeScenarioToShareParam,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const nestedDraft = {
      ...DEFAULT_SCENARIO_DRAFT,
      id: "nested-conflict",
      ours: "<<<<<<< HEAD\nconst a = 1;\n=======\nconst a = 2;\n>>>>>>> inner",
      theirs: "const a = 3;",
    };

    const encoded = encodeScenarioToShareParam(nestedDraft);
    const decoded = decodeScenarioFromShareParam(encoded);
    expect(decoded).toEqual({ ok: true, draft: nestedDraft });
  });

  it("returns a friendly error for malformed or oversized share links", async () => {
    const {
      MAX_SHARE_PAYLOAD_CHARS,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const malformed = decodeScenarioFromShareParam("not-valid-base64!!!");
    expect(malformed.ok).toBe(false);

    const oversized = decodeScenarioFromShareParam(
      "a".repeat(MAX_SHARE_PAYLOAD_CHARS + 1),
    );
    expect(oversized.ok).toBe(false);
  });
});
    expect(issues.some((i) => i.field === "ours")).toBe(true);
    expect(issues.some((i) => i.field === "theirs")).toBe(true);
    expect(issues.some((i) => i.field === "base")).toBe(true);
  });

describe("URL sharing", () => {
  it("round-trips a scenario with nested conflict blocks losslessly", async () => {
    const {
      DEFAULT_SCENARIO_DRAFT,
      encodeScenarioToShareParam,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const nestedDraft = {
      ...DEFAULT_SCENARIO_DRAFT,
      id: "nested-conflict",
      ours: "<<<<<<< HEAD\nconst a = 1;\n=======\nconst a = 2;\n>>>>>>> inner",
      theirs: "const a = 3;",
    };

    const encoded = encodeScenarioToShareParam(nestedDraft);
    const decoded = decodeScenarioFromShareParam(encoded);
    expect(decoded).toEqual({ ok: true, draft: nestedDraft });
  });

  it("returns a friendly error for malformed or oversized share links", async () => {
    const {
      MAX_SHARE_PAYLOAD_CHARS,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const malformed = decodeScenarioFromShareParam("not-valid-base64!!!");
    expect(malformed.ok).toBe(false);

    const oversized = decodeScenarioFromShareParam(
      "a".repeat(MAX_SHARE_PAYLOAD_CHARS + 1),
    );
    expect(oversized.ok).toBe(false);
  });
});

  it("flags identical ours/theirs", () => {
    const issues = validateScenarioDraft({
      ...DEFAULT_SCENARIO_DRAFT,
      ours: "same",
      theirs: "same",
    });

describe("URL sharing", () => {
  it("round-trips a scenario with nested conflict blocks losslessly", async () => {
    const {
      DEFAULT_SCENARIO_DRAFT,
      encodeScenarioToShareParam,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const nestedDraft = {
      ...DEFAULT_SCENARIO_DRAFT,
      id: "nested-conflict",
      ours: "<<<<<<< HEAD\nconst a = 1;\n=======\nconst a = 2;\n>>>>>>> inner",
      theirs: "const a = 3;",
    };

    const encoded = encodeScenarioToShareParam(nestedDraft);
    const decoded = decodeScenarioFromShareParam(encoded);
    expect(decoded).toEqual({ ok: true, draft: nestedDraft });
  });

  it("returns a friendly error for malformed or oversized share links", async () => {
    const {
      MAX_SHARE_PAYLOAD_CHARS,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const malformed = decodeScenarioFromShareParam("not-valid-base64!!!");
    expect(malformed.ok).toBe(false);

    const oversized = decodeScenarioFromShareParam(
      "a".repeat(MAX_SHARE_PAYLOAD_CHARS + 1),
    );
    expect(oversized.ok).toBe(false);
  });
});
    expect(issues.some((i) => i.field === "general")).toBe(true);
  });

describe("URL sharing", () => {
  it("round-trips a scenario with nested conflict blocks losslessly", async () => {
    const {
      DEFAULT_SCENARIO_DRAFT,
      encodeScenarioToShareParam,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const nestedDraft = {
      ...DEFAULT_SCENARIO_DRAFT,
      id: "nested-conflict",
      ours: "<<<<<<< HEAD\nconst a = 1;\n=======\nconst a = 2;\n>>>>>>> inner",
      theirs: "const a = 3;",
    };

    const encoded = encodeScenarioToShareParam(nestedDraft);
    const decoded = decodeScenarioFromShareParam(encoded);
    expect(decoded).toEqual({ ok: true, draft: nestedDraft });
  });

  it("returns a friendly error for malformed or oversized share links", async () => {
    const {
      MAX_SHARE_PAYLOAD_CHARS,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const malformed = decodeScenarioFromShareParam("not-valid-base64!!!");
    expect(malformed.ok).toBe(false);

    const oversized = decodeScenarioFromShareParam(
      "a".repeat(MAX_SHARE_PAYLOAD_CHARS + 1),
    );
    expect(oversized.ok).toBe(false);
  });
});

  it("accepts the default draft and exports conflictScenario", () => {
    expect(validateScenarioDraft(DEFAULT_SCENARIO_DRAFT)).toHaveLength(0);
    const doc = buildScenarioDocument(DEFAULT_SCENARIO_DRAFT);
    expect(doc.conflictScenario.fileContent).toContain("<<<<<<< main");
    expect(doc.conflictScenario.baseBranchName).toBe("main");
    expect(suggestedContentPath(doc.id)).toBe(
      "frontend/public/content/conflict-scenarios/api-version-conflict.json",
    );
    const snippet = JSON.parse(curriculumConflictSnippet(doc));
    expect(snippet.conflictScenario.featureBranchName).toBe("feat/api-v3");
  });

describe("URL sharing", () => {
  it("round-trips a scenario with nested conflict blocks losslessly", async () => {
    const {
      DEFAULT_SCENARIO_DRAFT,
      encodeScenarioToShareParam,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const nestedDraft = {
      ...DEFAULT_SCENARIO_DRAFT,
      id: "nested-conflict",
      ours: "<<<<<<< HEAD\nconst a = 1;\n=======\nconst a = 2;\n>>>>>>> inner",
      theirs: "const a = 3;",
    };

    const encoded = encodeScenarioToShareParam(nestedDraft);
    const decoded = decodeScenarioFromShareParam(encoded);
    expect(decoded).toEqual({ ok: true, draft: nestedDraft });
  });

  it("returns a friendly error for malformed or oversized share links", async () => {
    const {
      MAX_SHARE_PAYLOAD_CHARS,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const malformed = decodeScenarioFromShareParam("not-valid-base64!!!");
    expect(malformed.ok).toBe(false);

    const oversized = decodeScenarioFromShareParam(
      "a".repeat(MAX_SHARE_PAYLOAD_CHARS + 1),
    );
    expect(oversized.ok).toBe(false);
  });
});
});

describe("URL sharing", () => {
  it("round-trips a scenario with nested conflict blocks losslessly", async () => {
    const {
      DEFAULT_SCENARIO_DRAFT,
      encodeScenarioToShareParam,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const nestedDraft = {
      ...DEFAULT_SCENARIO_DRAFT,
      id: "nested-conflict",
      ours: "<<<<<<< HEAD\nconst a = 1;\n=======\nconst a = 2;\n>>>>>>> inner",
      theirs: "const a = 3;",
    };

    const encoded = encodeScenarioToShareParam(nestedDraft);
    const decoded = decodeScenarioFromShareParam(encoded);
    expect(decoded).toEqual({ ok: true, draft: nestedDraft });
  });

  it("returns a friendly error for malformed or oversized share links", async () => {
    const {
      MAX_SHARE_PAYLOAD_CHARS,
      decodeScenarioFromShareParam,
    } = await import("../lib/mergeConflictScenarioBuilder");

    const malformed = decodeScenarioFromShareParam("not-valid-base64!!!");
    expect(malformed.ok).toBe(false);

    const oversized = decodeScenarioFromShareParam(
      "a".repeat(MAX_SHARE_PAYLOAD_CHARS + 1),
    );
    expect(oversized.ok).toBe(false);
  });
});
