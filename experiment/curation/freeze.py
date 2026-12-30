"""Curator-only change of slots. Run against v2 before the new G0."""
from balance import *
from datetime import datetime,timezone
import tempfile
from collections import Counter
from n2s_rsi import storage
with storage.Ledger(old.parent/'study',readonly=True) as db:
    assert db.audit()['tip']=='471867cb0071f20e467be9c600d8a6938083e0a60c889354f0c2a86596d9fbb0' and len(db.events)==1
assert len(filemap)==183
for k,h in filemap.items():
    assert digest((old/k).read_bytes())==h
dest=json.loads((BASE/'prep/assignment.json').read_bytes())
g=[labels.index(dest[k][0]) for k in keys]
assert assign(g)==dest and covered(sum(1<<i for i,j in enumerate(g) if j==0))
owners={};public={};sealed={}
def paths(k):
    src={'X':'public/explore','R':'public/regression','T':'owner/sealed'}[k[0]]
    pic=src if k[0]!='R' else 'owner/references'
    return src+'/'+k+'.cir',pic+'/'+k+'.svg'
with tempfile.TemporaryDirectory(dir=BASE) as tmp:
    out=Path(tmp)/'panel'
    for k,t in sorted(dest.items()):
        row=rows[k]; assert row['primary']==rows[t]['primary'] and str(row['primary']) in row['backup']
        for name,target,field in zip(paths(k),paths(t),('source','gt')):
            raw=(old/name).read_bytes()
            assert digest(raw)==row[field]
            (out/target).parent.mkdir(parents=True,exist_ok=True)
            (out/target).write_bytes(raw)
        owners[t]=dict(row,id=t,slot=rows[t]['slot'])
        rec={j:owners[t][j] for j in ('cell','devices','family','id','source','topology')}
        full=dict(rec,gt=row['gt'])
        if t.startswith('T'):sealed[t]=digest(packed(full))
        else:public[t]=full if t.startswith('X') else rec
    for field in ('source','gt','family','key'):
        assert sorted(r[field] for r in owners.values())==sorted(set(r[field] for r in rows.values()))
    assert len(set(r['skeleton'] for r in owners.values() if r['skeleton']))==79
    summary=dict(before=summaries(orig),after=summaries(g),flow=Counter(k[0]+t[0] for k,t in dest.items()))
    amendments=[dict(previous=k,id=t,slot=rows[t]['slot']) for k,t in sorted(dest.items()) if t!=k]
    data=dict(meta,entries=owners,prior=filemap['public/register.json'],amendment=amendments,balance=summary,
        method=digest((BASE/'curation/balance.py').read_bytes()))
    (out/'owner/panel.json').write_bytes(packed(data))
    (out/'owner/reserve.gz').write_bytes((old/'owner/reserve.gz').read_bytes())
    reg=dict(schema='paper90.v3',created=datetime.now(timezone.utc).isoformat(),made_before='G0-v3-replay',
        events=0,max_devices=20,public=public,heldout_count=len(sealed),sealed=digest(packed(sealed)),owner=digest(packed(data)))
    (out/'public/register.json').write_bytes(packed(reg))
    files={q.relative_to(out).as_posix():digest(q.read_bytes()) for q in out.rglob('*') if q.is_file()}
    assert len(files)==183 and len(public)==70 and len(sealed)==20
    (out/'lock.json').write_bytes(packed(files))
    out.rename(BASE/'panel')
    print('register',digest(packed(reg)),'lock',digest(packed(files)))
    for h in labels:
        n=[r['devices'] for k,r in owners.items() if k[0]==h]
        print(h,min(n),max(n),sum(n)/len(n))
