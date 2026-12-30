"""Offline preflight for the P90 copy. No voting, private test cases, or state changes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import networkx
from n2s_judge.evidence import check
from n2s_rsi import codex_ballot, storage
from n2s_rsi.paper import study, panel
from n2s_rsi import model

root = Path(__file__).resolve().parents[1]
data = root / "experiment"
cfg = root / "config"
home = data / "study"
source = root / "runtime" / "engines" / "netlist2schematic"
expected = json.loads((cfg / "protocol.json").read_bytes())
check(sys.version_info[:2] == (3, 12) and networkx.__version__ == "3.7", "check Python and networkx")
check(Path(study.__file__).resolve().is_relative_to(source), "unexpected controller location")
check((home / "journal.sqlite3").is_file(), "P90 ledger missing")
with study.neutral(), storage.Ledger(home, readonly=True) as db:
    db.audit()
    state = study.State(db)
    state.compatible()
    env = study.environment()
    for key in ("profile", "tool", "foundation", "register", "prompt", "independent"):
        check(env[key] == expected[key], "unexpected " + key)
    check(env["policy"]["version"] == expected["protocol"] and
          env["policy"]["judge"]["protocol"] == expected["judge_protocol"], "wrong protocol")
    check(model.fingerprint(env) == expected["contract"] and
          state.policy["paper_rules"] == expected["rule_version"], "unexpected P90 rules")
    check(state.study == (data / "panel/public").resolve(), "wrong public dataset")
    for axis, item in study.initial().items():
        check(item["id"] == expected[axis], "seed changed")
    panel.verify(state.study)
    summary = state.summary(db)
materials = root / "workspace/materials"
files = json.loads((data / "curation/learner-v3.json").read_bytes())
check(len(files) == 123, "incomplete materials manifest")
for name, digest in files.items():
    path = materials / name
    check(path.resolve().is_relative_to(materials) and sha256(path.read_bytes()).hexdigest() == digest,
          "P90 starter file changed: " + name)
node, chrome, modules = [os.environ[x] for x in ("JUDGE_NODE","JUDGE_CHROMIUM","JUDGE_PLAYWRIGHT_ROOT")]
check(Path(chrome).is_file(), "Chrome unavailable")
test = "const m=require.resolve('@playwright/test',{paths:[process.env.JUDGE_PLAYWRIGHT_ROOT]});" \
       "if(!require(m).chromium)process.exit(1);process.stdout.write(process.version)"
version = subprocess.check_output([node, "-e", test], cwd=modules, timeout=15, text=True)
try:
    codex_ballot.identity(parent=True)
    host = "parent context detected (no votes requested)"
except ValueError:
    host = "outside a Codex parent session; dispatch requires a fresh Codex parent"
print(json.dumps(dict(verified=True, profile=summary["profile"], current=summary["current"],
    rules=summary["rules"], inputs=summary["inputs"], formal=summary["formal"], pilots=summary["pilots"],
    status=summary["status"], materials=len(files), python=sys.version.split()[0],
    node=version, playwright="available", codex=host, readers=summary["readers"]),
    ensure_ascii=False, indent=2))
