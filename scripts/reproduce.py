#!/usr/bin/env python3
"""Check both corpora and produce the observed mapping and verification JSON."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from nibiru_decode import analyze_cyrillic_shift, decode_nibiru, encode_nibiru


def read(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def reproduce() -> dict[str, str]:
    corpora = {}
    for name in ("main", "additional"):
        raw_path = ROOT / "data" / f"{name}.raw.txt"
        decoded_path = ROOT / "data" / f"{name}.decoded.txt"
        raw, expected = read(raw_path), read(decoded_path)
        if decode_nibiru(raw) != expected:
            raise ValueError(f"{name}: decoded text differs from the checked corpus")
        if encode_nibiru(expected) != raw:
            raise ValueError(f"{name}: inverse transformation differs from transcription")
        corpora[name] = {
            "lines": len(raw.splitlines()),
            "non_layout_characters": len(raw.replace("\r", "").replace("\n", "")),
            "raw_utf8_sha256": hashlib.sha256(raw_path.read_bytes()).hexdigest(),
            "decoded_utf8_sha256": hashlib.sha256(decoded_path.read_bytes()).hexdigest(),
            "decoded_matches_checked_text": True,
            "inverse_matches_transcription": True,
        }

    main = read(ROOT / "data" / "main.raw.txt")
    analysis = analyze_cyrillic_shift(main)
    independently_checked = {
        "non_layout_characters": 149,
        "unique_non_layout_characters": 40,
        "non_ascii_characters": 92,
        "min_non_ascii_byte": "0x9B",
        "max_non_ascii_byte": "0xD9",
        "candidate_shifts": [37, 38],
    }
    for key, expected in independently_checked.items():
        if analysis[key] != expected:
            raise ValueError(f"main: unexpected {key}: {analysis[key]!r}")

    table = io.StringIO(newline="")
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(["glyph", "cp437_hex", "operation", "cp1251_hex", "decoded_character"])
    for byte in sorted(set(main.encode("cp437")) - {10, 13}):
        glyph = bytes([byte]).decode("cp437")
        decoded = decode_nibiru(glyph)
        result_byte = decoded.encode("cp1251")[0]
        writer.writerow([
            glyph,
            f"0x{byte:02X}",
            "-3 (0x03)" if byte < 0x80 else "+38 (0x26)",
            f"0x{result_byte:02X}",
            decoded,
        ])

    verification = {
        "schema_version": 1,
        "scope": "Manually transcribed visible glyphs; original file and printer state are unavailable.",
        "model": {
            "glyph_encoding": "cp437",
            "result_encoding": "cp1251",
            "ascii_input_range": ["0x23", "0x7F"],
            "ascii_shift": -3,
            "cyrillic_input_range": ["0x9A", "0xD9"],
            "cyrillic_shift": 38,
            "layout_bytes_preserved": ["0x0A", "0x0D"],
            "unobserved_extension": "The Cyrillic lower bound 0x9A and all unobserved characters are model extensions, not new readings of the image.",
        },
        "main_shift_analysis": analysis,
        "corpora": corpora,
        "mapping_scope": "40 distinct non-layout glyphs in main.raw.txt only",
        "additional_scope": "Three confidently transcribed lines; not the entire additional image.",
    }
    return {
        "character_map.csv": table.getvalue(),
        "verification.json": json.dumps(verification, ensure_ascii=False, indent=2) + "\n",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Compare generated artifacts without rewriting them"
    )
    args = parser.parse_args()
    try:
        artifacts = reproduce()
        for name, contents in artifacts.items():
            path = ROOT / "data" / name
            if args.check:
                if not path.exists() or read(path) != contents:
                    raise ValueError(f"Generated artifact is missing or outdated: {path.name}")
            else:
                with path.open("w", encoding="utf-8", newline="") as handle:
                    handle.write(contents)
    except (ValueError, OSError, UnicodeError) as exc:
        parser.exit(1, f"Verification failed: {exc}\n")
    action = "checked" if args.check else "written"
    print(f"Both corpora verified; 149 characters, 40 glyphs; candidate shifts 37, 38; artifacts {action}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
