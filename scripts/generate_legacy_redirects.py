#!/usr/bin/env python3
"""Generate the 45 retired project-page redirects, without altering maintained pages."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from html import escape
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "https://landscapecalc.com.au"
MANIFEST_PATH = ROOT / "scripts" / "legacy_redirects.json"
EXPECTED_COUNTS = {"gravel": 9, "mulch": 12, "roadbase": 8, "sand": 7, "soil": 9}
SOURCE_PATTERN = re.compile(r"^/(gravel|mulch|roadbase|sand|soil)-calculator/[a-z0-9]+(?:-[a-z0-9]+)*/$")


def validate_manifest(manifest: object) -> list[dict[str, str]]:
    if not isinstance(manifest, dict) or set(manifest) != {"version", "redirects"}:
        raise ValueError("Manifest must contain only version and redirects")
    if type(manifest["version"]) is not int or manifest["version"] != 1:
        raise ValueError("Unsupported redirect manifest version")
    redirects = manifest["redirects"]
    if not isinstance(redirects, list) or len(redirects) != sum(EXPECTED_COUNTS.values()):
        raise ValueError("Manifest must declare exactly 45 retired routes")

    seen: set[str] = set()
    counts: Counter[str] = Counter()
    for item in redirects:
        if not isinstance(item, dict) or set(item) != {"source", "target"}:
            raise ValueError("Each redirect must contain only source and target")
        source, target = item["source"], item["target"]
        match = SOURCE_PATTERN.fullmatch(source) if isinstance(source, str) else None
        if not match or source.endswith("/cubic-metre-weight/"):
            raise ValueError(f"Invalid retired route: {source!r}")
        if source in seen:
            raise ValueError(f"Duplicate retired route: {source}")
        material = match.group(1)
        if target != f"/{material}-calculator/":
            raise ValueError(f"{source}: destination must be its material calculator, without query presets")
        seen.add(source)
        counts[material] += 1
    if dict(counts) != EXPECTED_COUNTS:
        raise ValueError(f"Retired route counts differ from the approved inventory: {dict(counts)}")
    return sorted(redirects, key=lambda item: item["source"])


def load_redirects(path: Path = MANIFEST_PATH) -> list[dict[str, str]]:
    return validate_manifest(json.loads(path.read_text(encoding="utf-8")))


def render_redirect(target: str) -> str:
    if target not in {f"/{material}-calculator/" for material in EXPECTED_COUNTS}:
        raise ValueError(f"Invalid calculator destination: {target!r}")
    # Root-relative refresh works on GitHub Pages and local previews. The canonical
    # identifies the production destination. Queries and old project presets are
    # deliberately not forwarded: users must enter/check their own measurements.
    material = target.split("-")[0].lstrip("/")
    label = f"{material.capitalize()} calculator"
    return f'''<!DOCTYPE html>
<html lang="en-AU">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="refresh" content="0; url={escape(target, quote=True)}">
  <link rel="canonical" href="{DOMAIN}{escape(target, quote=True)}">
  <title>{label} moved | LandscapeCalc</title>
</head>
<body>
  <h1>This calculation has moved</h1>
  <p><a href="{escape(target, quote=True)}">Continue to the {material} calculator</a> to enter or check your own measurements.</p>
</body>
</html>
'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Fail if any generated redirect is missing or modified")
    mode.add_argument("--preview", action="store_true", help="Show planned replacements without writing files")
    args = parser.parse_args()
    try:
        redirects = load_redirects()
        # Validate all destinations before writing anything.
        for item in redirects:
            if not (ROOT / item["target"].strip("/") / "index.html").is_file():
                raise ValueError(f"Missing maintained destination: {item['target']}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    changed: list[str] = []
    for item in redirects:
        path = ROOT / item["source"].strip("/") / "index.html"
        expected = render_redirect(item["target"])
        actual = path.read_text(encoding="utf-8") if path.is_file() else None
        if actual == expected:
            continue
        changed.append(item["source"])
        if args.preview:
            old_size = len(actual.encode("utf-8")) if actual is not None else 0
            print(f"{item['source']} -> {item['target']} ({old_size:,} -> {len(expected.encode('utf-8')):,} bytes)")
        elif not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(expected, encoding="utf-8")

    if args.check and changed:
        print("FAIL: generated redirects differ from the approved template:")
        for source in changed:
            print(f"- {source}")
        return 1
    if args.preview:
        print(f"PREVIEW: {len(changed)} replacements; no files written. Example output:")
        print(render_redirect(redirects[0]["target"]))
    else:
        verb = "validated" if args.check else "generated"
        print(f"PASS: {len(redirects)} redirects {verb}; {len(changed)} changed. Maintained pages and sitemap untouched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
