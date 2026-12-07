#!/usr/bin/env python3
"""Recount local research corpora and verify their recorded SHA-256 hashes.

Uses only Python's standard library. No comments or account/session data are
printed. Downloading is optional and limited to the public archived HTML URLs
listed in corpus_manifest.json.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

HERE = Path(__file__).resolve().parent
COMMENT_ID = re.compile(r'''id=["']comment-(\d+)["']''')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, action="append", default=[],
                        help="Directory containing original corpus files; may be repeated.")
    parser.add_argument("--download-archives", type=Path,
                        help="Download missing public archived HTML into this directory.")
    parser.add_argument("--require-all", action="store_true",
                        help="Fail if any of the 30 recorded files is unavailable.")
    args = parser.parse_args()
    if not args.source_root and not args.download_archives:
        parser.error("provide --source-root and/or --download-archives")
    roots = list(args.source_root)
    if args.download_archives:
        args.download_archives.mkdir(parents=True, exist_ok=True)
        roots.append(args.download_archives)
    manifest = json.loads((HERE / "corpus_manifest.json").read_text(encoding="utf-8"))
    expected = json.loads((HERE / "coverage.json").read_text(encoding="utf-8"))
    report = {"files": [], "youtube": [], "discussiya": {}}
    disc_ids: set[str] = set()
    expected_disc = {x["filename"] for x in expected["discussiya"]["files_in_union_order"]}
    found_disc: set[str] = set()
    mismatch = False
    missing = 0
    for entry in manifest["files"]:
        name = entry["filename"]
        path = next((base / name for base in roots if (base / name).is_file()), None)
        item = {"filename": name}
        url = entry["source_url"]
        if path is None and args.download_archives and url.startswith("https://web.archive.org/"):
            request = urllib.request.Request(url, headers={"User-Agent": "NibiruResearchAudit/1.0"})
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    body = response.read()
                path = args.download_archives / name
                path.write_bytes(body)
            except (OSError, urllib.error.URLError) as exc:
                item["download_error"] = str(exc)
        if path is None:
            item["status"] = "missing"
            missing += 1
            report["files"].append(item)
            continue
        data = path.read_bytes()
        sha256 = hashlib.sha256(data).hexdigest()
        item.update({"status": "present", "sha256": sha256,
                     "matches_recorded_sha256": sha256 == entry["sha256"]})
        if not item["matches_recorded_sha256"]:
            mismatch = True
        if name in expected_disc:
            ids = set(COMMENT_ID.findall(data.decode("utf-8")))
            item["unique_comment_ids"] = len(ids)
            disc_ids.update(ids)
            found_disc.add(name)
        elif entry["format"] == "derived_comment_json":
            comments = json.loads(data)
            ids = {x["id"] for x in comments}
            levels = collections.Counter(x["reply_level"] for x in comments)
            report["youtube"].append({"filename": name, "unique_comments_and_replies": len(ids),
                                       "top_level": levels[0], "replies": len(ids) - levels[0]})
        elif name.startswith("dahr_archive_"):
            item["unique_comment_ids"] = len(set(COMMENT_ID.findall(data.decode("utf-8"))))
        report["files"].append(item)
    complete = found_disc == expected_disc
    report["discussiya"] = {"available_files": len(found_disc),
                             "recorded_files": len(expected_disc),
                             "complete_recorded_file_set": complete,
                             "unique_comment_ids_in_available_files": len(disc_ids)}
    if complete:
        correct = len(disc_ids) == expected["discussiya"]["retrieved_unique_comment_ids"]
        report["discussiya"]["matches_recorded_count"] = correct
        mismatch = mismatch or not correct
    report["missing_files"] = missing
    report["hash_or_count_mismatch"] = mismatch
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if mismatch or (args.require_all and missing) else 0


if __name__ == "__main__":
    sys.exit(main())
