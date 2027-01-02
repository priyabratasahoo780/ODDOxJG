#!/usr/bin/env python3
"""Static validator for PawCare Odoo 19.0 addons."""
import ast
import csv
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDONS_DIR = ROOT / "pawcare_addons"

FORBIDDEN_XML_PATTERNS = [
    (r"<tree[\s>]", "Use <list> instead of deprecated <tree> in Odoo 19.0"),
    (r't-name="kanban-box"', 'Use t-name="card" instead of kanban-box in Odoo 19.0'),
    (r'name="numbercall"', "ir.cron numbercall was removed in Odoo 18/19"),
    (r'name="groups_id"', "Use group_ids instead of groups_id in Odoo 19.0"),
    (r'class="oe_chatter"', "Use <chatter/> instead of oe_chatter div in Odoo 19.0"),
    (r"<field\s+name=\"view_mode\">[^<]*\btree\b", "Use list instead of tree in view_mode"),
]

FORBIDDEN_PY_PATTERNS = [
    (r"\b_sql_constraints\s*=", "Use models.Constraint(...) instead of _sql_constraints in Odoo 19.0"),
    (r"\.groups_id\b", "Use .group_ids instead of .groups_id in Odoo 19.0"),
]


def main():
    errors = []
    stats = {"addons": 0, "py": 0, "xml": 0, "csv": 0}

    addons = sorted([p for p in ADDONS_DIR.iterdir() if p.is_dir() and (p / "__manifest__.py").exists()])
    stats["addons"] = len(addons)

    for addon in addons:
        manifest_path = addon / "__manifest__.py"
        try:
            manifest = ast.literal_eval(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"[{addon.name}] Invalid __manifest__.py: {exc}")
            continue

        version = manifest.get("version", "")
        if not version.startswith("19.0."):
            errors.append(f"[{addon.name}] Manifest version must start with 19.0., got {version!r}")
        if not manifest.get("license"):
            errors.append(f"[{addon.name}] Manifest missing mandatory 'license' key")

        for section in ("data", "demo"):
            for rel_path in manifest.get(section, []):
                if not (addon / rel_path).exists():
                    errors.append(f"[{addon.name}] Missing {section} file: {rel_path}")

        for bundle, assets in manifest.get("assets", {}).items():
            for asset in assets:
                if asset.startswith(addon.name + "/"):
                    asset_path = ADDONS_DIR / asset
                    if not asset_path.exists():
                        errors.append(f"[{addon.name}] Missing asset file in {bundle}: {asset}")

        # Validate Python files
        for py_file in addon.rglob("*.py"):
            stats["py"] += 1
            text = py_file.read_text(encoding="utf-8")
            try:
                ast.parse(text, filename=str(py_file))
            except SyntaxError as exc:
                errors.append(f"[PY SYNTAX] {py_file.relative_to(ROOT)}: {exc}")
            for pat, msg in FORBIDDEN_PY_PATTERNS:
                if re.search(pat, text):
                    errors.append(f"[ODOO19 PY] {py_file.relative_to(ROOT)}: {msg}")

        # Validate XML files
        for xml_file in addon.rglob("*.xml"):
            stats["xml"] += 1
            text = xml_file.read_text(encoding="utf-8")
            try:
                root_el = ET.fromstring(text)
            except ET.ParseError as exc:
                errors.append(f"[XML PARSE] {xml_file.relative_to(ROOT)}: {exc}")
                continue
            for pat, msg in FORBIDDEN_XML_PATTERNS:
                if re.search(pat, text):
                    errors.append(f"[ODOO19 XML] {xml_file.relative_to(ROOT)}: {msg}")
            # Check res.groups records do not use category_id
            for rec in root_el.findall(".//record[@model='res.groups']"):
                for fld in rec.findall("field[@name='category_id']"):
                    errors.append(f"[ODOO19 SECURITY] {xml_file.relative_to(ROOT)}: res.groups uses category_id instead of privilege_id")

        # Validate CSV access files
        for csv_file in addon.rglob("*.csv"):
            stats["csv"] += 1
            with csv_file.open("r", encoding="utf-8", newline="") as fh:
                rows = list(csv.reader(fh))
            if not rows:
                errors.append(f"[CSV] {csv_file.relative_to(ROOT)}: empty file")
                continue
            expected_len = len(rows[0])
            if expected_len != 8:
                errors.append(f"[CSV] {csv_file.relative_to(ROOT)}: expected 8 columns, got {expected_len}")
            for idx, row in enumerate(rows[1:], start=2):
                if len(row) != expected_len:
                    errors.append(f"[CSV] {csv_file.relative_to(ROOT)}:{idx}: column count {len(row)} != {expected_len}")

    print(f"Scanned {stats['addons']} addons, {stats['py']} Python files, {stats['xml']} XML files, {stats['csv']} CSV files.")
    if errors:
        print(f"FAILED with {len(errors)} error(s):")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print("ALL CHECKS PASSED!")


if __name__ == "__main__":
    main()
