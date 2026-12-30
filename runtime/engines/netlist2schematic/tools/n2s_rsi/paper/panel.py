"""Immutable public inputs. The running experiment never reads the owner's directory."""
from __future__ import annotations

from pathlib import Path

from n2s_judge.evidence import check, digest, packed
from n2s_judge.release import parse

REGISTER = "78a0852fd50c3f954208daa5257a4281810894794e9d01455659a76e9abc584e"
LOCK = "1e8e3ae7830054a6c91d8d8e3b0c9d71c3b21361e3c865b2714483b5a2eb00cc"
MIN_DEVICES = 5
MAX_DEVICES = 20
SET = {"X": 40, "R": 30}
SEED = Path(__file__).parent / "seed"


def _check_count(key, count):
    check(type(count) is int and MIN_DEVICES <= count <= MAX_DEVICES,
          f"expected {MIN_DEVICES} to {MAX_DEVICES} devices in {key}")


def load(public):
    raw = (public / "register.json").read_bytes()
    check(digest(raw) == REGISTER, "different frozen paper register")
    registration = parse(raw)
    check(registration["schema"] == "paper90.v3" and registration["max_devices"] == MAX_DEVICES,
          "different cohort specification")
    table = registration["public"]
    expected = {f"{g}{i+1:03}" for g, n in SET.items() for i in range(n)}
    check(set(table) == expected, "missing public input")
    for key, row in table.items():
        _check_count(key, row["devices"])
    check(len({r["family"] for r in table.values()}) == len(table), "overlapping topology family")
    return table


def get(public, rows, key, *, image=False):
    check(key in rows and key[:1] in SET, "input unavailable in paper study")
    item = rows[key]
    prefix = public / ("explore" if key.startswith("X") else "regression")
    check(not image or key.startswith("X"), "only exploratory references are available")
    path = prefix / (key + (".svg" if image else ".cir"))
    check(not path.is_symlink() and path.resolve().parent == prefix.resolve(), "linked input")
    raw = path.read_bytes()
    check(digest(raw) == item["gt" if image else "source"], "input drift: " + key)
    return raw


def verify(public):
    table = load(public)
    for key in table:
        get(public, table, key)
        if key.startswith("X"):
            get(public, table, key, image=True)
    return table


def _verify_sizes(folder, entries):
    """Count real devices in the selected cells, never dots, terminals or rail markers."""
    from . import engine

    directories = {"X": "public/explore", "R": "public/regression", "T": "owner/sealed"}
    with engine.foundation():
        for key, row in entries.items():
            _check_count(key, row["devices"])
            path = folder / directories[key[0]] / (key + ".cir")
            components = engine.circuit(path, row["cell"])[0]
            check(len(components) == row["devices"], "parsed device count differs: " + key)


def verify_owner(panel):
    """One-way data-integrity audit for the curator only. Does not draw anything."""
    raw = (panel / "lock.json").read_bytes()
    check(digest(raw) == LOCK, "replaced owner lock")
    for rel, sha in parse(raw).items():
        path = panel / rel
        check(not path.is_symlink() and path.resolve().is_relative_to(panel.resolve())
              and digest(path.read_bytes()) == sha, "panel changed: " + rel)
    entries = parse((panel / "owner/panel.json").read_bytes())["entries"]
    check(len(entries) == len({r["family"] for r in entries.values()}) == 90,
          "incomplete panel or repeated family")
    keys = [r["skeleton"] for r in entries.values() if r["skeleton"]]
    check(len(set(keys)) == len(keys), "duplicated skeleton")
    groups = {**SET, "T": 20}
    check(set(entries) == {f"{g}{i+1:03}" for g, n in groups.items() for i in range(n)},
          "invalid study identifiers")
    _verify_sizes(panel, entries)
    for split, n in groups.items():
        for code in range(10):
            check(sum(key.startswith(split) and row["primary"] == code for key, row in entries.items())
                  == n // 10, "unbalanced registration")
    return entries


def seed():
    return {k: (SEED / (k + ".py")).read_text("utf-8") for k in ("generator", "judge")}
