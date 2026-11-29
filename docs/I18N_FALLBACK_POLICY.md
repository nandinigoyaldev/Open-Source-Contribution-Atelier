# Internationalization (i18n) Fallback & Telemetry Policy

The complete documentation for translation key parity reporting, runtime telemetry, pluralization fallback, and ICU formatting policies is located at:

👉 **[docs/frontend/I18N_FALLBACK_POLICY.md](frontend/I18N_FALLBACK_POLICY.md)**

### Key Highlights
- **Hierarchical Chain**: `requested_locale` (`pt-BR`) -> `base_language` (`pt`) -> `canonical_base` (`en`) -> `raw_key`.
- **Pluralization Standards**: CLDR plural rules evaluation with intra-locale category fallback (`other`) and inter-locale chain fallback.
- **ICU Formatting Fault Tolerance**: Syntax error recovery preventing runtime crashes, with graceful degradation to raw parameters.
- **Runtime Telemetry**: Missing keys and fallback hits tracked via `i18nTelemetry`, exposed on `window.__I18N_TELEMETRY__` in development and reported via sampled beacon (`POST /api/i18n/telemetry/`) in production.
- **Build-Time Key Parity**: Automated CI report via `python scripts/ci/translation_key_parity_report.py` and `npm run test:i18n-parity`.
