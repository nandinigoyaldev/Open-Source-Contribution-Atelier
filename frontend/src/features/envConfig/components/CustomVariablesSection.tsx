import type { EnvVariableRow } from "../envTemplates";
import { normalizeEnvKey, partitionDuplicateEnvKeys } from "../envTemplates";

interface CustomVariablesSectionProps {
  rows: EnvVariableRow[];
  duplicateKeys: string[];
  customDuplicateKeys: string[];
  onChange: (rows: EnvVariableRow[]) => void;
  onMergeDuplicates: () => void;
}

/**
 * Editable extra backend variables. Rows whose key is already used are
 * highlighted as the user types, and duplicates can be merged into one row.
 */
export function CustomVariablesSection({
  rows,
  duplicateKeys,
  customDuplicateKeys,
  onChange,
  onMergeDuplicates,
}: CustomVariablesSectionProps) {
  const duplicateSet = new Set(duplicateKeys);
  const { mergeableKeys } = partitionDuplicateEnvKeys(
    duplicateKeys,
    customDuplicateKeys,
  );
  const mergeableSet = new Set(mergeableKeys);

  const updateRow = (index: number, patch: Partial<EnvVariableRow>) => {
    onChange(rows.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  };

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
      <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
        Custom backend variables
      </h2>
      <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
        Extra variables appended to the backend .env file. Keys are compared
        case-sensitively, so API_KEY and api_key are different variables.
      </p>

      <div className="mt-4 space-y-3">
        {rows.map((row, index) => {
          const isDuplicate = duplicateSet.has(normalizeEnvKey(row.key));
          return (
            <div
              key={index}
              className={`flex flex-wrap items-center gap-2 rounded-lg border p-2 ${
                isDuplicate
                  ? "border-red-400 bg-red-50 dark:border-red-500 dark:bg-red-950/40"
                  : "border-transparent"
              }`}
            >
              <input
                aria-label={`Custom variable ${index + 1} key`}
                aria-invalid={isDuplicate}
                className={`min-w-40 flex-1 rounded-md border px-3 py-2 font-mono text-sm dark:bg-slate-800 dark:text-white ${
                  isDuplicate
                    ? "border-red-400 dark:border-red-500"
                    : "border-slate-300 dark:border-slate-700"
                }`}
                placeholder="MY_VARIABLE"
                value={row.key}
                onChange={(event) =>
                  updateRow(index, { key: event.target.value })
                }
              />
              <input
                aria-label={`Custom variable ${index + 1} value`}
                className="min-w-40 flex-1 rounded-md border border-slate-300 px-3 py-2 font-mono text-sm dark:border-slate-700 dark:bg-slate-800 dark:text-white"
                placeholder="value"
                value={row.value}
                onChange={(event) =>
                  updateRow(index, { value: event.target.value })
                }
              />
              <button
                type="button"
                className="rounded-md px-2 py-1 text-sm text-slate-500 hover:text-red-600"
                onClick={() => onChange(rows.filter((_, i) => i !== index))}
              >
                Remove
              </button>
              {isDuplicate && (
                <p className="w-full text-sm text-red-700 dark:text-red-300">
                  Duplicate key: {normalizeEnvKey(row.key)} is already defined.
                  Rename it
                  {mergeableSet.has(normalizeEnvKey(row.key))
                    ? ", remove a row, or merge duplicates"
                    : " or remove a row"}{" "}
                  before downloading.
                </p>
              )}
            </div>
          );
        })}
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <button
          type="button"
          className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
          onClick={() => onChange([...rows, { key: "", value: "" }])}
        >
          Add variable
        </button>
        {mergeableKeys.length > 0 && (
          <button
            type="button"
            className="rounded-md bg-red-600 px-3 py-2 text-sm font-medium text-white hover:bg-red-700"
            onClick={onMergeDuplicates}
          >
            Merge duplicates into one row
          </button>
        )}
      </div>
    </section>
  );
}
