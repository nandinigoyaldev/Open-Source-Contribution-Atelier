import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const dir = dirname(fileURLToPath(import.meta.url));
const script = join(dir, "localization-coverage.mjs");
const fixtures = join(dir, "fixtures/localization");
const run = (...args) =>
  spawnSync(process.execPath, [script, "--dir", fixtures, ...args], {
    encoding: "utf8",
  });

test("reports sorted missing, extra and empty keys without failing by default", () => {
  const result = run();
  assert.equal(result.status, 0);
  assert.match(
    result.stdout,
    /es:\s+missing: nested.second\s+extra: extra\s+empty: nested.first/,
  );
  assert.match(
    result.stdout,
    /fr:\s+missing: none\s+extra: none\s+empty: none/,
  );
  assert.ok(result.stdout.indexOf("en:") < result.stdout.indexOf("es:"));
  assert.ok(result.stdout.indexOf("es:") < result.stdout.indexOf("fr:"));
});

test("strict mode fails on gaps", () => {
  assert.equal(run("--strict").status, 1);
  const complete = spawnSync(
    process.execPath,
    [script, "--dir", join(dir, "fixtures/localization-complete"), "--strict"],
    { encoding: "utf8" },
  );
  assert.equal(complete.status, 0);
});
