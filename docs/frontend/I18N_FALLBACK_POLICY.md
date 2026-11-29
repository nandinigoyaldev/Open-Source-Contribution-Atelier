# Internationalization (i18n) Fallback & Telemetry Policy

This document defines the resolution hierarchy, pluralization rules, ICU formatting standards, runtime telemetry, and build-time key parity reporting for the Atelier frontend localization system.

---

## 1. Architectural Fallback Chain

When the application requests a translation for a given key in a specific locale, translation strings resolve through a strictly ordered, hierarchical fallback chain:

```
┌─────────────────────────────────┐
│     1. Exact Locale Tag         │  (e.g., "pt-BR", "es-AR", "zh-CN")
└────────────────┬────────────────┘
                 │ (if key missing)
                 ▼
┌─────────────────────────────────┐
│     2. Language Base Prefix     │  (e.g., "pt", "es", "zh")
└────────────────┬────────────────┘
                 │ (if key missing)
                 ▼
┌─────────────────────────────────┐
│     3. Canonical Base ("en")    │  (always guaranteed complete)
└────────────────┬────────────────┘
                 │ (if key missing)
                 ▼
┌─────────────────────────────────┐
│     4. Raw Key Literal          │  (e.g., "dashboard.welcome")
└─────────────────────────────────┘
```

### Fallback Chain Construction
The `I18nProvider` dynamically creates this chain when loading or switching locales:
1. If the locale contains a regional subtags (e.g., `pt-BR`), the chain begins with `pt-BR`, followed by the root language `pt`.
2. The canonical fallback `en` is appended to every chain unless the requested locale is already English.
3. Translations are loaded in reverse priority order (`en` -> root -> regional) so that more specific localizations cleanly overwrite lower-priority fallbacks.
4. The provider maintains an in-memory `keyLocaleMap` identifying the exact locale tier that satisfied each key.

---

## 2. Pluralization Fallback Policy

Different languages observe distinct grammatical pluralization categories defined by the Unicode Common Locale Data Repository (CLDR):

| CLDR Category | Description | Example Languages |
| :--- | :--- | :--- |
| `zero` | Count is zero or matches zero-pattern | Arabic, Latvian |
| `one` | Singular count | English, Spanish, German, French, Hindi |
| `two` | Dual count | Arabic, Hebrew, Welsh |
| `few` | Small plural group (e.g. 2–4 or 3–10) | Russian, Polish, Arabic, Czech |
| `many` | Large plural group | Russian, Polish, Arabic |
| `other` | General plural or unclassified count | All languages (universal baseline) |

### 2.1 Resolution Algorithm

```
                  ┌───────────────────────────────┐
                  │ Evaluate Number & Locale      │
                  └──────────────┬────────────────┘
                                 │
             ┌───────────────────┴───────────────────┐
             │ Exact match defined? (=0, =1)         │
             ├───────────────────┬───────────────────┤
             │       YES         │        NO         │
             ▼                   ▼                   │
    ┌─────────────────┐ ┌─────────────────────────┐  │
    │ Return exact    │ │ Intl.PluralRules(locale)│  │
    │ matched branch  │ │ selects CLDR category   │  │
    └─────────────────┘ └────────────┬────────────┘  │
                                     │               │
                 ┌───────────────────┴───┐           │
                 │ Category in template? │           │
                 ├───────────┬───────────┤           │
                 │    YES    │    NO     │           │
                 ▼           ▼           │           │
        ┌─────────────┐ ┌─────────────┐  │           │
        │ Return CLDR │ │ Fallback to │  │           │
        │ category    │ │ "other"     │  │           │
        │ branch      │ └──────┬──────┘  │           │
        └─────────────┘        │         │           │
                               │ (missing)           │
                               ▼                     │
                        ┌─────────────┐              │
                        │ First branch│◄─────────────┘
                        └─────────────┘
```

1. **Exact Count Preference**: If the template defines an explicit number branch (`=0`, `=1`), this exact branch is used over grammatical rules.
2. **CLDR Grammatical Evaluation**: The system queries standard browser `Intl.PluralRules(locale).select(count)`.
3. **Intra-Locale Category Fallback**:
   - If the target locale's template does not define the evaluated category (e.g., a Polish string missing `few`), the evaluator falls back to the `other` branch within the **same** locale.
   - If `other` is also missing, it selects the first available branch.
4. **Inter-Locale Chain Fallback**:
   - If an entire translation key is missing in the target locale, the entire template is retrieved from the fallback tier (`en`).
   - The plural rule is then re-evaluated using the fallback locale's rules (`Intl.PluralRules("en")`) to ensure grammatical coherence.
5. **Number Interpolation**: The `#` symbol inside any plural branch is automatically replaced with the formatted localized number: `new Intl.NumberFormat(locale).format(count)`.

---

## 3. ICU Message Formatting Fallback Policy

The system supports standard ICU MessageFormat patterns:

```icu
// Plural
{count, plural, =0 {No lessons remaining} one {# lesson remaining} other {# lessons remaining}}

// Select
{gender, select, male {He published a post} female {She published a post} other {They published a post}}

// Interpolation & Nested Tags
Welcome back, {username}! View your <link>badges</link>.
```

### 3.1 Error Recovery & Graceful Degradation

> [!IMPORTANT]
> **Zero UI Crashing Guarantee**: An error in a translation template must never trigger an uncaught runtime exception or unmount React component trees.

1. **Syntax Error Catching**: When malformed ICU syntax is encountered (e.g. mismatched braces, unrecognized formatting verbs):
   - The parser catches the error without bubbling.
   - An `icu_format_error` event is dispatched to the runtime telemetry buffer.
   - The formatter falls back to raw string replacement of simple `{param}` tokens.
2. **Missing Argument Fallback**: If an expected placeholder parameter is omitted from `values`:
   - The token remains intact (e.g. `{name}`) rather than rendering `undefined`.

---

## 4. Runtime Telemetry

Runtime telemetry identifies translation gaps, missing keys, and locale drift in production and development.

### 4.1 Telemetry Classification

| Event Type | Condition | Action in Development | Action in Production |
| :--- | :--- | :--- | :--- |
| `missing_key` | Key does not exist in any locale in the chain | `console.warn` with stack trace; stored in `__I18N_TELEMETRY__` | Recorded in buffer; dispatched via sampled beacon (10%) |
| `fallback_hit` | Key was served from a fallback locale (e.g. requested `es`, resolved `en`) | `console.info` logging resolution path | Aggregated in buffer; dispatched via sampled beacon (10%) |
| `icu_format_error` | Malformed ICU syntax or plural rule failure | `console.error` with error details | Recorded; dispatched via sampled beacon |

### 4.2 Browser Inspection API
In non-production environments, maintainers can inspect telemetry directly in the browser console:

```javascript
// Retrieve all captured telemetry events
window.__I18N_TELEMETRY__.getReport();

// Filter only completely missing keys
window.__I18N_TELEMETRY__.getMissingKeys();

// Filter keys resolved via fallback
window.__I18N_TELEMETRY__.getFallbackHits();

// Manually flush buffer to backend
window.__I18N_TELEMETRY__.flush();
```

### 4.3 Backend Endpoints & Prometheus Metrics
- **Ingestion**: `POST /api/i18n/telemetry/` receives batched beacons from browsers.
- **Admin Summary**: `GET /api/i18n/telemetry/summary/` (staff-only) returns top missing keys and volume per locale.
- **Prometheus Metrics**:
  - `i18n_missing_translation_keys_total{locale="...", type="..."}`
  - `i18n_fallback_resolution_total{requested_locale="...", resolved_locale="..."}`

---

## 5. Build-Time Key Parity CI Reporting

Key parity verification runs during CI/CD to prevent shipping code with missing translations.

### 5.1 Running the Report
```bash
# Run key parity report via npm (from frontend/)
npm run test:i18n-parity

# Or directly with python (from repository root)
python scripts/ci/translation_key_parity_report.py --threshold 90.0 --strict
```

### 5.2 Generated Report Artifacts
- **JSON Report**: `reports/i18n-parity-report.json` (machine-readable coverage metrics, missing keys list, placeholder comparisons).
- **Markdown Summary**: `reports/i18n-parity-report.md` (summary table suitable for GitHub Actions step summaries or pull request comments).

### 5.3 CI Enforcement Thresholds
- **Threshold Failure**: Any locale with key parity below `--threshold` (default: 90%) fails the build with exit code 1.
- **Strict Mode (`--strict`)**: Exits with code 1 if any missing keys or mismatched placeholder parameters (`{count}` vs `{number}`) are detected.
