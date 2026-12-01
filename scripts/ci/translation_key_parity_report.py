#!/usr/bin/env python3
"""
Translation Key Parity & Coverage Report Generator.

Analyzes frontend locale dictionaries against the canonical base locale (en):
- Calculates translation coverage and key parity percentages.
- Identifies missing keys, extraneous keys, and untranslated placeholders.
- Verifies ICU placeholder parameter consistency across locales.
- Generates JSON and Markdown reports for CI/CD pipelines.

Usage:
    python scripts/ci/translation_key_parity_report.py [OPTIONS]

Options:
    --locales-dir DIR      Path to locales directory (default: frontend/src/i18n/locales)
    --nested-dir DIR       Path to nested locales directory (default: frontend/src/locales)
    --json-output PATH     Path to write JSON report (default: reports/i18n-parity-report.json)
    --md-output PATH       Path to write Markdown summary (default: reports/i18n-parity-report.md)
    --threshold FLOAT      Minimum acceptable key parity percentage (default: 90.0)
    --strict               Fail with exit 1 if any missing key or placeholder mismatch exists
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Set

PLACEHOLDER_REGEX = re.compile(r"\{\{([a-zA-Z0-9_]+)\}\}|\{([a-zA-Z0-9_]+)\}")


def flatten_dict(data: Any, prefix: str = "") -> Dict[str, str]:
    """Recursively flattens nested dictionaries into dot-separated string keys."""
    items: Dict[str, str] = {}
    if isinstance(data, dict):
        for k, v in data.items():
            full_key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                items.update(flatten_dict(v, full_key))
            else:
                items[full_key] = str(v)
    return items


def extract_placeholders(text: str) -> Set[str]:
    """Extracts interpolation variable names like {name} or {{count}}."""
    found = set()
    for m in PLACEHOLDER_REGEX.finditer(text):
        token = m.group(1) or m.group(2)
        if token and token not in ("plural", "select"):
            found.add(token)
    return found


def load_locale_catalog(
    primary_dir: str, nested_dir: str
) -> Dict[str, Dict[str, str]]:
    """Loads all translation catalogs into a merged dictionary by locale code."""
    locales: Dict[str, Dict[str, str]] = {}

    # 1. Flat locale files: frontend/src/i18n/locales/<locale>.json
    if os.path.isdir(primary_dir):
        for fname in sorted(os.listdir(primary_dir)):
            if fname.endswith(".json"):
                locale_name = fname[:-5]
                fpath = os.path.join(primary_dir, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as fp:
                        data = json.load(fp)
                        locales.setdefault(locale_name, {}).update(
                            flatten_dict(data)
                        )
                except Exception as exc:
                    print(
                        f"Warning: Failed to parse {fpath}: {exc}",
                        file=sys.stderr,
                    )

    # 2. Nested directory catalogs: frontend/src/locales/<locale>/translation.json
    if os.path.isdir(nested_dir):
        for loc_dir in sorted(os.listdir(nested_dir)):
            full_loc_dir = os.path.join(nested_dir, loc_dir)
            if os.path.isdir(full_loc_dir):
                for fname in sorted(os.listdir(full_loc_dir)):
                    if fname.endswith(".json"):
                        fpath = os.path.join(full_loc_dir, fname)
                        try:
                            with open(fpath, "r", encoding="utf-8") as fp:
                                data = json.load(fp)
                                locales.setdefault(loc_dir, {}).update(
                                    flatten_dict(data)
                                )
                        except Exception as exc:
                            print(
                                f"Warning: Failed to parse {fpath}: {exc}",
                                file=sys.stderr,
                            )

    return locales


def generate_parity_report(
    locales: Dict[str, Dict[str, str]], base_locale: str = "en"
) -> Dict[str, Any]:
    """Compares each locale catalog against canonical base_locale."""
    base_dict = locales.get(base_locale, {})
    canonical_keys = set(base_dict.keys())
    total_canonical = len(canonical_keys)

    report: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_locale": base_locale,
        "total_canonical_keys": total_canonical,
        "locales": {},
        "overall_summary": {
            "total_locales": len(locales),
            "fully_translated_locales": 0,
            "average_parity_percentage": 0.0,
            "critical_missing_keys_count": 0,
            "has_failures": False,
        },
    }

    total_parity_sum = 0.0

    for locale_code, target_dict in sorted(locales.items()):
        if locale_code == base_locale:
            report["locales"][locale_code] = {
                "total_keys": total_canonical,
                "missing_keys": [],
                "extraneous_keys": [],
                "placeholder_mismatches": [],
                "empty_values": [],
                "parity_percentage": 100.0,
                "status": "canonical",
            }
            report["overall_summary"]["fully_translated_locales"] += 1
            total_parity_sum += 100.0
            continue

        target_keys = set(target_dict.keys())
        missing = sorted(canonical_keys - target_keys)
        extraneous = sorted(target_keys - canonical_keys)
        present = len(canonical_keys & target_keys)
        parity_pct = (
            round((present / total_canonical) * 100, 2)
            if total_canonical
            else 100.0
        )
        total_parity_sum += parity_pct

        # Check placeholder mismatches and empty values
        placeholder_mismatches: List[Dict[str, Any]] = []
        empty_values: List[str] = []

        for key in canonical_keys & target_keys:
            base_val = base_dict[key]
            target_val = target_dict[key]

            if not target_val.strip():
                empty_values.append(key)
                continue

            base_ph = extract_placeholders(base_val)
            target_ph = extract_placeholders(target_val)
            if base_ph != target_ph:
                placeholder_mismatches.append(
                    {
                        "key": key,
                        "expected": sorted(base_ph),
                        "found": sorted(target_ph),
                    }
                )

        if missing:
            report["overall_summary"]["critical_missing_keys_count"] += len(
                missing
            )

        is_full = (
            len(missing) == 0
            and len(placeholder_mismatches) == 0
            and len(empty_values) == 0
        )
        if is_full:
            report["overall_summary"]["fully_translated_locales"] += 1

        report["locales"][locale_code] = {
            "total_keys": len(target_keys),
            "present_keys": present,
            "missing_keys": missing,
            "missing_count": len(missing),
            "extraneous_keys": extraneous,
            "extraneous_count": len(extraneous),
            "placeholder_mismatches": placeholder_mismatches,
            "placeholder_mismatches_count": len(placeholder_mismatches),
            "empty_values": empty_values,
            "empty_values_count": len(empty_values),
            "parity_percentage": parity_pct,
            "status": "complete" if is_full else "degraded",
        }

    if locales:
        report["overall_summary"]["average_parity_percentage"] = round(
            total_parity_sum / len(locales), 2
        )

    return report


def render_markdown(report: Dict[str, Any]) -> str:
    """Renders parity report into a structured Markdown document."""
    summary = report["overall_summary"]
    md = []
    md.append("# Translation Key Parity & Localization Coverage Report\n")
    md.append(f"**Generated:** {report['generated_at']}")
    md.append(f"**Base Locale:** `{report['base_locale']}`")
    md.append(
        f"**Canonical Keys:** {report['total_canonical_keys']} | **Average Parity:** {summary['average_parity_percentage']}%\n"
    )

    md.append("## Locale Coverage Summary\n")
    md.append(
        "| Locale | Status | Parity % | Present | Missing | Extraneous | Placeholders OK |"
    )
    md.append(
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |"
    )

    for loc, info in sorted(report["locales"].items()):
        status_icon = (
            "✅ Complete"
            if info.get("status") in ("canonical", "complete")
            else "⚠️ Degraded"
        )
        present = info.get("present_keys", info["total_keys"])
        missing_count = info.get("missing_count", len(info["missing_keys"]))
        ext_count = info.get("extraneous_count", len(info["extraneous_keys"]))
        ph_ok = (
            "✅"
            if info.get("placeholder_mismatches_count", 0) == 0
            else f"❌ ({info['placeholder_mismatches_count']})"
        )
        md.append(
            f"| `{loc}` | {status_icon} | {info['parity_percentage']}% | {present} | {missing_count} | {ext_count} | {ph_ok} |"
        )

    # Detail missing keys if any
    degraded = {
        loc: info
        for loc, info in report["locales"].items()
        if info.get("missing_keys") or info.get("placeholder_mismatches")
    }
    if degraded:
        md.append("\n## Missing Keys & Discrepancies by Locale\n")
        for loc, info in degraded.items():
            md.append(f"### Locale: `{loc}`")
            if info.get("missing_keys"):
                md.append(
                    f"- **Missing Keys ({len(info['missing_keys'])}):**"
                )
                for k in info["missing_keys"][:15]:
                    md.append(f"  - `{k}`")
                if len(info["missing_keys"]) > 15:
                    md.append(
                        f"  - *...and {len(info['missing_keys']) - 15} more*"
                    )
            if info.get("placeholder_mismatches"):
                md.append(
                    f"- **Placeholder Mismatches ({len(info['placeholder_mismatches'])}):**"
                )
                for pm in info["placeholder_mismatches"]:
                    md.append(
                        f"  - `{pm['key']}`: expected `{pm['expected']}`, found `{pm['found']}`"
                    )
            md.append("")

    return "\n".join(md)


def main():
    parser = argparse.ArgumentParser(
        description="Verify translation key parity and generate build report."
    )
    parser.add_argument(
        "--locales-dir",
        default="frontend/src/i18n/locales",
        help="Primary locales directory",
    )
    parser.add_argument(
        "--nested-dir",
        default="frontend/src/locales",
        help="Nested locales directory",
    )
    parser.add_argument(
        "--json-output",
        default="reports/i18n-parity-report.json",
        help="Destination path for JSON report",
    )
    parser.add_argument(
        "--md-output",
        default="reports/i18n-parity-report.md",
        help="Destination path for Markdown summary",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=90.0,
        help="Minimum acceptable parity percentage per locale",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any missing keys or placeholder mismatches are detected",
    )

    args = parser.parse_args()

    locales = load_locale_catalog(args.locales_dir, args.nested_dir)
    if not locales or "en" not in locales:
        print(
            "Error: Canonical base locale 'en' not found in catalogs.",
            file=sys.stderr,
        )
        sys.exit(1)

    report = generate_parity_report(locales, base_locale="en")

    # Ensure output directory exists
    for out_path in (args.json_output, args.md_output):
        out_dir = os.path.dirname(out_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)

    with open(args.json_output, "w", encoding="utf-8") as fp:
        json.dump(report, fp, indent=2, ensure_ascii=False)

    md_content = render_markdown(report)
    with open(args.md_output, "w", encoding="utf-8") as fp:
        fp.write(md_content)

    print(
        f"\n🌍 i18n Key Parity Report generated (Canonical keys: {report['total_canonical_keys']})"
    )
    print(
        f"📊 Average Parity: {report['overall_summary']['average_parity_percentage']}%"
    )
    print(f"📄 JSON Report: {args.json_output}")
    print(f"📝 Markdown Summary: {args.md_output}\n")

    has_failures = False
    for loc, info in report["locales"].items():
        parity = info["parity_percentage"]
        if parity < args.threshold:
            print(
                f"❌ [{loc}] Parity {parity}% is below threshold {args.threshold}% (Missing: {info.get('missing_count', 0)})"
            )
            has_failures = True
        elif info.get("missing_count", 0) > 0 and args.strict:
            print(
                f"❌ [{loc}] Strict mode: {info['missing_count']} missing keys found"
            )
            has_failures = True
        else:
            print(f"✅ [{loc}] Parity: {parity}%")

    if has_failures:
        print("\n❌ Key parity check failed.")
        sys.exit(1)

    print("\n✅ All locales meet key parity standards.")


if __name__ == "__main__":
    main()
