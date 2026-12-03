import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const directoryIndex = args.indexOf("--dir");
if (directoryIndex !== -1 && !args[directoryIndex + 1]) {
  throw new Error("--dir requires a path");
}
const directories =
  directoryIndex === -1
    ? [join(root, "src/i18n/locales"), join(root, "src/locales")]
    : [resolve(args[directoryIndex + 1])];

function flatten(value, prefix = "", result = {}) {
  for (const [key, item] of Object.entries(value)) {
    const name = prefix ? `${prefix}.${key}` : key;
    if (item !== null && typeof item === "object" && !Array.isArray(item)) {
      flatten(item, name, result);
    } else {
      result[name] = item;
    }
  }
  return result;
}

let hasIssues = false;
for (const directory of directories) {
  const catalogs = new Map();
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    if (entry.isFile() && entry.name.endsWith(".json")) {
      catalogs.set(entry.name.slice(0, -5), join(directory, entry.name));
    } else if (entry.isDirectory()) {
      catalogs.set(entry.name, join(directory, entry.name, "translation.json"));
    }
  }
  if (!catalogs.has("en"))
    throw new Error(`Missing English base locale: ${directory}`);
  const read = (path) => flatten(JSON.parse(readFileSync(path, "utf8")));
  const base = read(catalogs.get("en"));
  console.log(`\nCatalog: ${directory}`);
  for (const [locale, path] of [...catalogs].sort(([a], [b]) =>
    a < b ? -1 : a > b ? 1 : 0,
  )) {
    const translations = read(path);
    const keys = Object.keys(translations);
    const groups = {
      missing: Object.keys(base)
        .filter((key) => !(key in translations))
        .sort(),
      extra: keys.filter((key) => !(key in base)).sort(),
      empty: keys
        .filter(
          (key) =>
            translations[key] === null ||
            (typeof translations[key] === "string" &&
              !translations[key].trim()),
        )
        .sort(),
    };
    console.log(`${locale}:`);
    for (const [name, values] of Object.entries(groups)) {
      console.log(`  ${name}: ${values.length ? values.join(", ") : "none"}`);
      if (values.length) hasIssues = true;
    }
  }
}
if (hasIssues && process.env.GITHUB_ACTIONS === "true") {
  console.log(
    "::warning::Localization coverage gaps found; see the report above.",
  );
}
if (hasIssues && args.includes("--strict")) process.exitCode = 1;
