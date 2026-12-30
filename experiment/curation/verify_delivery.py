"""Researcher-only intactness checks. No synthesis or dispatch."""
from n2s_rsi.paper import study, panel
from n2s_rsi import storage
from n2s_judge.evidence import digest
from pathlib import Path
import json, csv, re, sys, struct
r=Path(__file__).resolve().parents[1]
w=Path(sys.argv[1]).resolve(strict=True)
full=panel.verify_owner(r/"panel")
dev=panel.verify(r/"panel/public")
assert all(v['match']=="isomorphic" for v in full.values())
assert all(5<=v['devices']<=20 for v in full.values()) and len(full)==90
assert set(dev)=={k for k in full if not k.startswith('T')}
files={p.relative_to(w).as_posix() for p in w.rglob('*') if p.is_file()}
expect={f'explore/X{i:03d}.{ext}' for i in range(1,41) for ext in ('cir','json','png')}|{'README.md','generator.py','judge.py'}
assert files==expect
frozen=json.loads((r/'curation/learner-v3.json').read_bytes())
assert {k:digest((w/k).read_bytes()) for k in files}==frozen
for k in sorted(study.State.reference_ids):
 p=w/'explore'/k
 assert digest(p.with_suffix('.cir').read_bytes())==dev[k]["source"]
 assert len(json.loads(p.with_suffix('.json').read_bytes()))==dev[k]["devices"]
 raw=p.with_suffix('.png').read_bytes()
 assert raw.startswith(b'\x89PNG\r\n\x1a\n') and len(raw)>5000
 width,height=struct.unpack('>II',raw[16:24])
 assert width>=1000 and height>=600
all_frames=sorted(digest(p.read_bytes()) for p in w.rglob('*.png'))
assert len(set(all_frames))==40
html=(r/'index.html').read_text('utf-8')
cards=json.loads(re.search(r'<script type="application/json" id="dataset">(.*)</script>',html).group(1))["cards"]
assert set(k['id'] for k in cards)==set(dev)
assert all(5<=card['devices']==dev[card['id']]['devices']<=20 for card in cards)
assert all(card['metrics']['devices']==card['devices'] for card in cards if card['id'][0]=='R')
assert not any(v['key'] in html for k,v in full.items() if k.startswith('T'))
assert {i["id"] for i in csv.DictReader((r/'G0.csv').open(encoding="utf-8-sig"))}=={k for k in dev if k.startswith('R')}
with study.neutral(),storage.Ledger(r/'study',readonly=True) as db:
 s=study.State(db);s.compatible();print(db.audit())
 assert not s.runs and len(db.events)==1 and len(db.objects)==30
 assert not s.seen and not s.spent and not s.consumed and not s.human
 for key,src in panel.seed().items():
  assert (w/(key+'.py')).read_text(encoding='utf-8')==src
print('new study and all image/owner boundaries verified')
print([(d.name,sum(p.stat().st_size for p in d.rglob('*') if p.is_file())) for d in (r,w)])
