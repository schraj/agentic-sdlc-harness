#!/usr/bin/env python3
"""Knowledge base health: entries, provenance coverage, staleness.

Usage: kb_stats.py <kb dir> [--days 30] [--json]
Exit code 1 when any entry lacks a valid provenance header (so it can gate a commit or CI).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

REQUIRED = ("source", "ref", "captured", "last_verified", "verified_by", "confidence")
EXEMPT = {"INDEX.md", "README.md"}  # anywhere in the KB
SOURCES = {"code", "db", "system", "tracker", "email", "doc", "human"}
INBOX_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{4}-.+-.+\.md$")  # YYYY-MM-DD-HHMM-<slot>-<topic>.md (kb-contract)


def header(text: str) -> dict | None:
    """Parse a leading '---' YAML block into a flat dict (enough for this contract: scalars and simple lists)."""
    m = re.match(r"\A---\s*\n(.*?)\n---\s*(\n|\Z)", text, re.S)
    if not m:
        return None
    out, key = {}, None
    for line in m.group(1).splitlines():
        if re.match(r"^\s*#", line) or not line.strip():
            continue
        kv = re.match(r"^([A-Za-z_]+):\s*(.*?)\s*(#.*)?$", line)
        if kv:
            key, val = kv.group(1), kv.group(2)
            out[key] = val if val else []
        elif key and re.match(r"^\s*-\s+", line):
            if not isinstance(out[key], list):
                out[key] = [out[key]]
            out[key].append(re.sub(r"^\s*-\s+", "", line).strip())
    return out


def problems(h: dict | None) -> list[str]:
    if h is None:
        return ["no provenance header"]
    errs = [f"missing {k}" for k in REQUIRED if not h.get(k)]
    if h.get("source"):
        bad = {s.strip() for s in str(h["source"]).split(",")} - SOURCES
        if bad:
            errs.append(f"unknown source {sorted(bad)}")
    for k in ("captured", "last_verified"):
        if h.get(k) and not re.match(r"^\d{4}-\d{2}-\d{2}$", str(h[k])):
            errs.append(f"{k} not YYYY-MM-DD")
    if h.get("confidence") and h["confidence"] not in ("high", "medium", "low"):
        errs.append("confidence not high|medium|low")
    return errs


def scan(kb: Path, days: int) -> dict:
    """Authored entries (everything outside sources/) are counted separately from source conversions
    (sources/md/), so the numbers show how much surveyed knowledge exists. Both must carry headers."""
    entries, sources, bad, fresh, by_conf, by_dir = 0, 0, {}, 0, {"high": 0, "medium": 0, "low": 0}, {}
    cutoff = date.today() - timedelta(days=days)
    for p in sorted(kb.rglob("*.md")):
        rel = p.relative_to(kb)
        if rel.parts[0].startswith(".") or rel.name in EXEMPT or rel.parts[:2] == ("sources", "raw"):
            continue
        is_source = rel.parts[0] == "sources"
        if is_source:
            sources += 1
        else:
            entries += 1
            top = rel.parts[0] if len(rel.parts) > 1 else "(root)"
            by_dir[top] = by_dir.get(top, 0) + 1
        h = header(p.read_text(encoding="utf-8", errors="replace"))
        errs = problems(h)
        if rel.parts[0] == "inbox" and not INBOX_NAME.match(rel.name):
            errs.append("inbox name not YYYY-MM-DD-HHMM-<slot>-<topic>.md")
        if errs:
            bad[str(rel)] = errs
            continue
        if is_source:
            continue
        by_conf[h["confidence"]] += 1
        if date.fromisoformat(h["last_verified"]) >= cutoff:
            fresh += 1
    authored_bad = sum(1 for f in bad if not f.startswith("sources/"))
    return {
        "entries": entries,
        "sources": sources,
        "by_dir": by_dir,
        "valid": entries - authored_bad,
        "confidence": by_conf,
        f"verified_last_{days}d": fresh,
        "staleness_ok_pct": round(100 * fresh / entries, 1) if entries else None,
        "inbox_pending": len(list((kb / "inbox").glob("*.md"))) if (kb / "inbox").is_dir() else 0,
        "invalid": bad,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kb")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = scan(Path(a.kb), a.days)
    if a.json:
        print(json.dumps(r, indent=2))
    else:
        print(f"entries {r['entries']} (by dir {r['by_dir']})  sources {r['sources']}  valid {r['valid']}  confidence {r['confidence']}  "
              f"verified in last {a.days}d: {r['staleness_ok_pct']}%  inbox {r['inbox_pending']}")
        for f, errs in r["invalid"].items():
            print(f"  INVALID {f}: {'; '.join(errs)}")
    return 1 if r["invalid"] else 0


if __name__ == "__main__":
    sys.exit(main())
