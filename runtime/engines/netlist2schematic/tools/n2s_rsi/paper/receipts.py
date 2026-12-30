"""Accepted preparation receipts. A new PC may replay but not replace the timing sample."""
from __future__ import annotations

import gzip
from n2s_judge.evidence import check, digest
from n2s_judge.release import parse
from . import panel, batch

G0 = "3560418e831c880861d5e12eaf06b737cf9e35a61d4111da01cee9594dc85705"
CONFIG = "6204fc1d92862481b4faea6aa189515a1cff7836be6c0da904bc38b2c5619f36"
REPEAT = "98201171cf51ea049ff0fb99898fa18293e7af810e9c8f8c49c96d13e8c487a0"


def verified(path, expected):
    data = path.read_bytes()
    check(digest(data) == expected, "paper receipt mismatch: " + path.name)
    return parse(data)


def read(directory, row):
    data = (directory / (row["id"] + ".json.gz")).read_bytes()
    check(digest(data) == row["digest"], "baseline artifact mismatch")
    return parse(gzip.decompress(data))


def baseline(public, directory, *, replay):
    config = verified(directory / "configuration.json", CONFIG)
    seeds = panel.seed()
    check(config["foundation"] == batch.signature()
          and all(config[k] == digest(code.encode()) for k, code in seeds.items()),
          "research foundation or seed changed")
    rows = verified(directory / "baseline.json", G0)
    check(config["cases"] == [r["id"] for r in rows] and all(r["status"] == "ok" for r in rows),
          "missing original outcome")
    if replay:
        batch.baseline(public, directory, verify=True)
    return rows
