/**
 * ICU Message Format parser & formatter with pluralization, select,
 * variable interpolation, and error-tolerant fallback.
 */

export interface IcuFormatOptions {
  locale?: string;
  onError?: (error: Error, template: string) => void;
}

/**
 * Parses ICU branch mappings like "one {# lesson} other {# lessons}"
 * into a key-value record: { one: "# lesson", other: "# lessons" }.
 */
export function parseBranches(body: string): Record<string, string> {
  const branches: Record<string, string> = {};
  let i = 0;
  const n = body.length;

  while (i < n) {
    // skip leading whitespace
    while (i < n && /\s/.test(body[i])) i++;
    if (i >= n) break;

    // read selector keyword (e.g. "=0", "=1", "one", "other", "male")
    let key = "";
    while (i < n && !/\s|\{/.test(body[i])) {
      key += body[i];
      i++;
    }

    // skip whitespace up to '{'
    while (i < n && /\s/.test(body[i])) i++;
    if (i >= n || body[i] !== "{") break;
    i++; // consume '{'

    // read branch content until matching '}' (handling nested braces)
    let depth = 1;
    let content = "";
    while (i < n && depth > 0) {
      if (body[i] === "{") depth++;
      else if (body[i] === "}") depth--;

      if (depth > 0) {
        content += body[i];
      }
      i++;
    }

    if (key) {
      branches[key.trim()] = content;
    }
  }

  return branches;
}

/**
 * Evaluates plural rules for the given number and locale, with intra-locale
 * fallback to "other" and exact number match (=N).
 */
export function formatPlural(
  value: number,
  branches: Record<string, string>,
  locale: string = "en",
): string {
  // 1. Exact count match (=0, =1)
  const exactKey = `=${value}`;
  if (branches[exactKey] !== undefined) {
    return branches[exactKey].replace(
      /#/g,
      new Intl.NumberFormat(locale).format(value),
    );
  }

  // 2. CLDR Category evaluation via Intl.PluralRules
  let category: Intl.LDMLPluralRule = "other";
  try {
    const pr = new Intl.PluralRules(locale);
    category = pr.select(value);
  } catch {
    category = value === 1 ? "one" : "other";
  }

  let selectedBranch = branches[category];

  // 3. Fallback within the same locale: category -> "other" -> first available branch
  if (selectedBranch === undefined) {
    selectedBranch = branches["other"] ?? Object.values(branches)[0] ?? "";
  }

  return selectedBranch.replace(
    /#/g,
    new Intl.NumberFormat(locale).format(value),
  );
}

/**
 * Evaluates select rules for gender, role, or enum values.
 */
export function formatSelect(
  value: string,
  branches: Record<string, string>,
): string {
  if (branches[value] !== undefined) {
    return branches[value];
  }
  return branches["other"] ?? Object.values(branches)[0] ?? "";
}

/**
 * Formats an ICU message template string with support for pluralization,
 * select clauses, number formatting, and variable replacement.
 */
export function formatIcuMessage(
  template: string,
  values?: Record<string, any>,
  options?: IcuFormatOptions,
): string {
  if (!template) return "";
  if (!values || Object.keys(values).length === 0) return template;

  const locale = options?.locale || "en";

  try {
    let result = template;

    // Pattern for {variable, type, options}
    const complexIcuRegex =
      /\{([a-zA-Z0-9_]+)\s*,\s*(plural|select)\s*,\s*((?:[^{}]*|\{(?:[^{}]*|\{[^{}]*\})*\})+)\}/g;
    result = result.replace(
      complexIcuRegex,
      (match, varName, type, branchesBody) => {
        const val = values[varName];
        const branches = parseBranches(branchesBody);

        if (type === "plural") {
          const numVal = Number(val ?? 0);
          return formatPlural(numVal, branches, locale);
        } else if (type === "select") {
          const strVal = String(val ?? "");
          return formatSelect(strVal, branches);
        }
        return match;
      },
    );

    // Simple variable interpolation: {variable}
    result = result.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key) => {
      return values[key] !== undefined ? String(values[key]) : match;
    });

    return result;
  } catch (err: any) {
    if (options?.onError) {
      options.onError(err, template);
    }
    // Graceful degradation: simple interpolation fallback
    return interpolateString(template, values);
  }
}

/**
 * Simple {key} variable interpolation without pluralization or select support.
 */
export function interpolateString(
  template: string,
  values?: Record<string, any>,
): string {
  if (!values) return template;
  return template.replace(/\{(\w+)\}/g, (match, key) => {
    return values[key] !== undefined ? String(values[key]) : match;
  });
}

/**
 * Regex parser for HTML-like tags inside strings to map to React components.
 */
export function parseAst(text: string) {
  const regex = /<(\w+)>(.*?)<\/\1>/g;
  const parts = [];
  let lastIndex = 0;
  let match;

  while ((match = regex.exec(text)) !== null) {
    if (lastIndex < match.index) {
      parts.push(text.substring(lastIndex, match.index));
    }
    parts.push({
      type: "tag",
      name: match[1],
      content: match[2],
    });
    lastIndex = regex.lastIndex;
  }

  if (lastIndex < text.length) {
    parts.push(text.substring(lastIndex));
  }

  return parts;
}
