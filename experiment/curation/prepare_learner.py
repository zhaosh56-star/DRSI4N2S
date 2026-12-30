from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile,sys
from n2s_rsi.paper import study,runner,workspace,reference
from n2s_rsi import storage
from n2s_judge.evidence import digest,packed
from n2s_judge.release import parse
root=Path(__file__).resolve().parents[1]
dest=root/'prep/learner'
with tempfile.TemporaryDirectory(dir=root) as td,study.neutral():
    home=Path(td)
    with storage.writer(home),storage.Ledger(home,new=True) as db:
        with redirect_stdout(StringIO()):
            study.initialize(db,root/'panel/public',root/'baseline-v2')
        s=study.State(db);s.compatible()
        print(runner.replay(db,s))
        print(reference.memory(db,s))
        print(workspace.export(s,dest))
        assert len(db.events)==1
manifest={p.relative_to(dest).as_posix():digest(p.read_bytes()) for p in dest.rglob('*') if p.is_file()}
before=Path(sys.argv[1])
old=parse((before/'curation/learner-v2.json').read_bytes())
assert len(manifest)==123 and set(manifest)==set(old)
moved={v['id'] for v in parse((root/'panel/owner/panel.json').read_bytes())['amendment'] if v['id'].startswith('X')}
assert len(moved)==17
assert all(manifest[k]==old[k] for k in ('generator.py','judge.py','README.md'))
for k in s.reference_ids:
    key='explore/'+k+'.cir'
    assert manifest[key]==s.table[k]['source'] and (manifest[key]!=old[key])==(k in moved)
(root/'curation/learner-v3.json').write_bytes(packed(manifest))
print('Verified old/new X transition. No change to G0/E0.')
