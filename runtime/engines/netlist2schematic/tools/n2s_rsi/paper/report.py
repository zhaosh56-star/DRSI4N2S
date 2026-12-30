"""Offline curator report. Only the curator may call this on the study root."""
from __future__ import annotations

import base64
import csv
from io import StringIO
import json
from pathlib import Path
from statistics import median, mean
import sys

from n2s_judge.evidence import check
from n2s_judge.release import parse
from n2s_rsi import storage
from . import panel, receipts, reference


def retrieval_stats(table):
    """First review only. No target GT, reserve or holdout features."""
    coverage = {}
    for key in sorted(k for k in table if k.startswith("R")):
        refs = reference.retrieve(table, [key])
        edges = {e for e in table[key]["topology"][2] if "=" not in e}
        shared = set().union(*(table[r["name"]]["topology"][2].keys() for r in refs))
        coverage[key] = dict(names=[r["name"] for r in refs],
                             covered=len(edges & shared), total=len(edges))
    return coverage


def collect(root):
    frozen = root / "panel"
    public = frozen / "public"
    entries = panel.verify_owner(frozen)
    meta = parse((frozen / "owner/panel.json").read_bytes())
    public_rows = panel.verify(public)
    new = receipts.baseline(public, root / "baseline-v2", replay=True)
    repeated = receipts.verified(root / "repeat-check.json", receipts.REPEAT)
    first, second = repeated["runs"]
    pairs = repeated["comparison"]
    check(first == new and len(new) == len(second) == len(pairs), "incomplete repeat")
    for a, b, pair in zip(first, second, pairs, strict=True):
        check(a["id"] == b["id"] == pair["id"] and a["source"] == b["source"]
              and a["status"] == b["status"] == "ok" and pair["match"]
              and pair["first"] == pair["second"], "inconsistent repeat")
    stats = {m: sum(row[m] for row in new) for m in ("length", "crossings", "bends", "seconds")}
    stats.update(median=median(row["seconds"] for row in new),
                 cost=mean(row["cost"] for row in new),
                 repeat=sum(row["seconds"] for row in second))
    ranges = {}
    for group in ("X", "R", "T"):
        sizes = [r["devices"] for key, r in entries.items() if key.startswith(group)]
        ranges[group] = [min(sizes), max(sizes)]
    notes = parse((root / "curation/notes.json").read_bytes())
    results = {item["id"]: item for item in new}
    check(set(notes) == set(results), "missing observations")
    rows = []
    for k in sorted(public_rows):
        data = entries[k]
        gt = (panel.get(public, public_rows, k, image=True) if k.startswith("X")
              else (frozen / "owner/references" / (k+".svg")).read_bytes())
        card = {x: data[x] for x in ("id", "primary", "ink", "devices", "passives",
                                     "has_bjt", "cell", "key", "family")}
        card.update(gt=base64.b64encode(gt).decode("ascii"),
                    netlist=panel.get(public, public_rows, k).decode("utf-8-sig").strip())
        if k in results:
            item = results[k]
            record = receipts.read(root / "baseline-v2", item)
            card.update(metrics=item, generated=record["proof"]["image"], note=notes[k])
        rows.append(card)
    return dict(cards=rows, stats=stats, ranges=ranges, names=meta["categories"], hints=meta["guidance"],
                groups=meta["balance"], retrieval=retrieval_stats(public_rows),
                hash=receipts.G0, register=panel.REGISTER, lock=panel.LOCK)


def write(root):
    data = collect(root)
    # The images are local <img> data. No SVG or SPICE snippet is parsed as HTML.
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    template = Path(__file__).with_name("page.html").read_text(encoding="utf-8")
    check(template.count("__P90__") == 1, "template data slot missing")
    storage.atomic(root / "index.html", template.replace("__P90__", payload).encode())
    f = StringIO(newline="")
    fields = "id devices length crossings bends connections cost seconds status source digest".split()
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(r["metrics"] for r in data["cards"] if "metrics" in r)
    storage.atomic(root / "G0.csv", f.getvalue().encode("utf-8-sig"))
    print(root / "index.html", data["stats"])


if __name__ == "__main__":
    write(Path(sys.argv[1]).resolve(strict=True))
