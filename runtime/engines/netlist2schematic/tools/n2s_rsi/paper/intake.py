"""Curator-only, offline import. No generator, current judge or winner is run here."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import tempfile

from n2s_judge import prospect
from n2s_judge.evidence import check, digest, packed
from n2s_judge.material import archive, compressed, rows
from n2s_rsi.gallery import ASSIGNMENT
from n2s_rsi.model import fingerprint
from .panel import MAX_DEVICES, MIN_DEVICES


def historical_exclusions(data, old):
    check(fingerprint(old) == ASSIGNMENT, "unknown historical reference panel")
    archived = {v[0] for v in old.values()}
    # In addition to the 602, exclude all historical/project families including
    # near-duplicates in other partitions. The independent reserve remains unused.
    return {r["family"] for r in data if r["id"] in archived or r["partition"] not in ("fit", "holdout")}


def screen(path, projects, old_index):
    check(not path.exists(), "keep a new intake separate")
    path.parent.mkdir(parents=True, exist_ok=True)
    annotations = list(rows(archive("data/r21-gallery.csv")))
    old = json.loads(gzip.decompress(old_index.read_bytes()))
    excluded = historical_exclusions(annotations, old)
    excluded.update(r["family"] for r in annotations if r["partition"] == "holdout")
    pool = {
        r["id"]: r for r in annotations
        if r["partition"] == "fit" and r["family"] not in excluded
        and r["state"] == "full" and MIN_DEVICES <= int(r["n"]) <= MAX_DEVICES
    }
    pending, eligible = {}, {}
    counts = Counter()
    n = 0
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        scratch = Path(tmp)

        def flush():
            if not pending:
                return
            for req in prospect.export(pending, projects):
                key = req["id"]
                why, source = prospect.preflight(pending[key], req, scratch)
                counts[why] += 1
                if source:
                    check(source["family"] == pool[key]["family"], "family changed")
                    check(source["devices"] == int(pool[key]["n"]), "device count changed")
                    eligible[key] = source
            print("export", sum(counts.values()), "/", len(pool), "ok", len(eligible), flush=True)
            pending.clear()

        raw = archive("_local/gt.jsonl.gz")
        for ref in compressed(raw):
            n += 1
            if ref["id"] in pool:
                pending[ref["id"]] = ref
            if len(pending) >= 280:
                flush()
        flush()
        check(sum(counts.values()) == len(pool), "incomplete gallery extraction")
        with gzip.open(scratch / "eligible.gz", "wb", compresslevel=5) as stream:
            stream.write(packed(dict(
                total=n, annotated=len(annotations), eligible=len(eligible), intake=dict(counts),
                history=len(old), families=len({r['family'] for r in eligible.values()}),
                source_hash=digest(raw.read_bytes()), rows=eligible,
            )))
        (scratch / "eligible.gz").rename(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--projects", type=Path, required=True, help="Auto Canvas local data root")
    parser.add_argument("--old-index", required=True, type=Path)
    args = parser.parse_args()
    screen(args.output, args.projects, args.old_index)
