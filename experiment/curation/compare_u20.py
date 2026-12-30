"""Recheck complete, independently generated G0 deliveries. Retain digests and timings."""
from pathlib import Path
from statistics import median
from n2s_rsi.paper import panel, batch, receipts
from n2s_judge.evidence import digest, packed, check
import json
ROOT=Path(__file__).resolve().parents[1]
runs=[]
def validate(folder):
    directory=ROOT/folder
    rows=batch.baseline(ROOT/'panel/public',directory,verify=True)
    check(len(rows)==30 and all(v["status"]=='ok' for v in rows),'failed preparation')
    print(folder,len(rows),round(sum(v['seconds'] for v in rows),6),median(v['seconds'] for v in rows),
          max((v['seconds'],v['id']) for v in rows),sum(v['cost'] for v in rows)/len(rows))
    print({k: sum(row[k] for row in rows) for k in ['length','crossings','bends','devices']})
    runs.append(rows)
    return {r['id']:receipts.read(directory,r) for r in rows}
one=validate('baseline-v2')
two=validate('repeat-v2')
check(one.keys()==two.keys(),'case ids')
pairs=[]
for key, first in one.items():
    second=two[key]
    ids=[digest(packed({k:v for k,v in e.items() if k!='seconds'})) for e in (first,second)]
    check(ids[0]==ids[1],'different drawing '+key)
    pairs.append(dict(id=key,match=ids[0]==ids[1],first=ids[0],second=ids[1],
                      seconds_first=first['seconds'],seconds_second=second['seconds']))
dest=ROOT/'repeat-check.json'
raw=packed(dict(runs=runs,comparison=pairs))
if not dest.exists():dest.write_bytes(raw)
check(dest.read_bytes()==raw,'repeat evidence changed')
print("G0",digest((ROOT/'baseline-v2/baseline.json').read_bytes()))
print("CONFIG",digest((ROOT/'baseline-v2/configuration.json').read_bytes()))
print("REPEAT",digest(raw))
