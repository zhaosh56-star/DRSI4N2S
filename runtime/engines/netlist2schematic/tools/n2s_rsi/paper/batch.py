"""Sequential, individually check-pointed baseline, with genuine replay validation."""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
from time import perf_counter

from n2s_judge.evidence import check, digest, packed
from n2s_judge.release import parse
from n2s_rsi import model, storage
from . import engine, panel, program


def signature():
    root = Path(__file__).resolve().parent
    engine_root = root.parents[2]
    foundation = [
        *sorted((engine_root / 'netlist2schematic').rglob('*.py')),
        engine_root / 'symbol-geometry.json', root / 'engine.py', root / 'program.py',
        root / 'wiring.py', root.parent / 'rubric.py',
    ]
    return digest(packed([(str(p.relative_to(engine_root).as_posix()),
                           digest(p.read_bytes().replace(b'\r\n', b'\n'))) for p in foundation]))


def one(source, record, generator, *, replay=None):
    check(digest(source) == record["source"], "different circuit")
    started = perf_counter()
    try:
        result = engine.solve(source, record["cell"], generator, replay=replay)
        check(len(result["poses"]) == record["devices"], "changed terminal population")
    except (ValueError, TimeoutError) as exc:
        if replay is not None:
            raise
        status = type(exc).__name__
        return dict(status=status, message=str(exc)[:400], seconds=round(perf_counter()-started, 6))
    return dict(status="ok", proof=result, seconds=round(perf_counter()-started, 6))


def baseline(public, out, *, verify=False):
    table = panel.verify(public)
    seed = panel.seed()
    cases = sorted(k for k in table if k.startswith("R"))
    identity = dict(register=panel.REGISTER, foundation=signature(), seconds=engine.SECONDS,
                    generator=digest(seed["generator"].encode()), judge=digest(seed["judge"].encode()),
                    cases=cases)
    if not verify:
        out.mkdir(exist_ok=True, parents=True)
    identity_path = out / "configuration.json"
    limits = model.source_policy()["limits"]
    summary = []
    if verify or identity_path.exists():
        check(identity_path.read_bytes() == packed(identity), "baseline version mismatch")
    else:
        check(not any(out.iterdir()), "refuse to overwrite existing results")
        storage.atomic(identity_path, packed(identity))
    for key in cases:
        record = table[key]
        source = panel.get(public, table, key)
        tmp = out / (key + ".json.gz")
        if tmp.exists() or verify:
            data = parse(gzip.decompress(tmp.read_bytes()))
            check(data["id"] == key and data["source"] == record["source"], "different result")
            if data["status"] == "ok":
                proof = one(source, record, seed["generator"], replay=data["proof"])["proof"]
                check(data["cost"] == program.evaluate(seed["judge"], "cost", proof["observation"]),
                      "E0 score drift")
        else:
            info = storage.resources(out, limits)
            check(not info['risks'], 'resource pause ' + str(info))
            data = one(source, record, seed["generator"])
            data.update(id=key, source=record["source"])
            if data["status"] == "ok":
                data["cost"] = program.evaluate(seed["judge"], "cost", data["proof"]["observation"])
            storage.atomic(tmp, gzip.compress(packed(data), mtime=0))
        row = {k: v for k, v in data.items() if k != 'proof'}
        row.update(devices=record["devices"], digest=digest(tmp.read_bytes()))
        if 'proof' in data:
            obs = data['proof']['observation']
            row.update({k: obs[k] for k in ('connections', 'length', 'crossings', 'bends')})
        summary.append(row)
        print(key, row["status"], row["seconds"], row.get("message", "")[:110], flush=True)
    raw = packed(summary)
    report = out / 'baseline.json'
    if verify or report.exists():
        check(report.read_bytes() == raw, 'baseline results changed')
    else:
        storage.atomic(report, raw)
    print('replayed' if verify else 'completed', len(cases), 'ok',
          sum(s['status']=='ok' for s in summary), 'seconds', round(sum(s['seconds'] for s in summary), 3),
          'receipt', digest(raw))
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    o = parser.parse_args()
    baseline(o.public.resolve(), o.out.resolve(), verify=o.verify)
