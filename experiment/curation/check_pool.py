"""Read-only retrieval dry runs. No circuits outside X/R, no ledger writes."""
from itertools import combinations, chain
from pathlib import Path
from n2s_rsi.paper import panel,reference,report
from statistics import mean
root=Path(__file__).resolve().parents[1]
table=panel.verify(root/'panel/public')
count=0
for cases in chain(combinations(table,1),combinations(table,2)):
    refs=reference.select(table,list(cases))
    assert len(refs)==8 and len(set(r["name"] for r in refs))==8
    assert len(set(r["sha"] for r in refs))==8
    assert all(r['name'].startswith('X') for r in refs)
    assert all(r["kind"]=="explore" for r in refs[4:])
    assert {r["case"] for r in refs[:4]}==set(cases)
    assert all(r['kind']=='original' or (r['shared'] and all('=' not in s for s in r['shared'])) for r in refs[:4])
    count+=1
assert count==2485
rows=report.retrieval_stats(table)
print(count,'valid first-review sets.',len(rows),'R cases.',round(mean(r['covered']/r['total'] for r in rows.values())*100,1),'percent')
