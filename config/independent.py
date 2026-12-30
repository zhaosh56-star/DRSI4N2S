"""P90 local entry point for the model-validation stage only."""
import json
from pathlib import Path
from n2s_rsi import storage
from n2s_rsi.paper import iteration, runner, study

root = Path(__file__).resolve().parents[1] / "experiment"
home = root / "study"
if not (home / "journal.sqlite3").is_file():
    raise SystemExit("No initialized P90 study.")
with study.neutral(), storage.writer(home), storage.Ledger(home) as db:
    state = study.State(db)
    state.compatible()
    if iteration.shared(state.policy):
        raise SystemExit("P90 uses existing pilot and formal ballots. No independent batch.")
    t = state.active
    if (state.paused or not t or t["axis"] != "judge" or t["scope"] != "full"
            or t["phase"] != "screened" or t["screen"]["reasons"]):
        raise SystemExit("P90: independent-validation is not due. No validation cases used.")
    answer = runner.advance(db, state, reserve=root / "panel/owner/reserve.gz")
    print(json.dumps(answer, ensure_ascii=False, indent=2))
