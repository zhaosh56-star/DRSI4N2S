"""Issue-driven references. R cases are query anchors only. Never open their GT."""
from __future__ import annotations

from collections import Counter
from html import escape

from n2s_judge.evidence import check, packed
from n2s_rsi import gt_index, gt_review, model, solver, storage
from . import iteration, panel


TARGETED = 4
DISCOVERY = 4
POLICY = "paper90-reference-v3"

# Only for the proposing agent. The three readers continue to get the same neutral prompt.
QUESTIONS = {
    "discover": "发现。哪些可重复观察的差异影响理解，现有公式却分不出来？",
    "correct": "修正。已有计算在哪些条件下失真，怎样修改定义或适用范围？",
    "weight": "调整。各项影响是否合适，有没有一项掩盖另一项的证据？",
    "simplify": "精简。哪些项重复或误导，能否删减、合并并保留已有能力？",
    "redesign": "创新。现有比较方法本身有何局限，换一种方法能否消除它？",
}
GUIDE = ("先逐图记录可见事实，再归纳规律、缺口、反例和能推翻预测的条件。"
         "逐项考虑五种选择，记录理由，没有依据时可以保留原公式。"
         "每次只检验一个假设。不要为增加项数而改公式，也不要把图号或答案写进程序。"
         "choice 填一种选择的英文名或 keep，support 列出本页的依据编号。"
         "如需追踪新指标，在 metric 填写 @metric 声明的变量名，其他情况留空。"
         "登记后只比较本周期的先导与正式盲评。有效题上持平或领先即晋级，落后或无题保留原版。")


def _visits(history):
    last, counts = {}, Counter()
    for i, plan in enumerate(history, 1):
        for ref in plan["references"]:
            name = ref["name"]
            last[name] = i
            counts[name] += 1
    return last, counts


def retrieve(table, cases, history=()):
    """Four related X references total, including any accessible originals."""
    check(1 <= len(cases) <= 2 and len(set(cases)) == len(cases)
          and all(k in table and k[:1] in panel.SET for k in cases), "unknown development examples")
    used = {table[k]["family"] for k in cases}
    refs = [dict(case=k, name=k, sha=table[k]["gt"], kind="original")
            for k in cases if k.startswith("X")]
    last, counts = _visits(history)
    ranked = []
    for name, entry in table.items():
        if not name.startswith("X") or entry["family"] in used:
            continue
        for k in cases:
            a, b = table[k]["topology"], entry["topology"]
            if not a[0].keys() & b[0].keys():
                continue
            # "=" records a connection within one component, not a shared branch.
            shared = sorted(edge for edge in a[2].keys() & b[2].keys() if "=" not in edge)
            if not shared:
                continue
            score = gt_index.similarity(a, b, "organization")
            ranked.append((last.get(name, 0), counts[name], -score, name, k, shared[:3]))
    ranked.sort()
    # Guarantee consideration of both topics even when their nearest examples overlap.
    for target in [*cases, None]:
        for _, _, score, name, k, edges in ranked:
            entry = table[name]
            if entry["family"] in used or (target is not None and k != target):
                continue
            used.add(entry["family"])
            refs.append(dict(case=k, name=name, sha=entry["gt"], kind="similar",
                             shared=edges, similarity=-score))
            if len(refs) == TARGETED:
                return refs
            if target is not None:
                break
    check(refs, "no connected examples in X; keep R and T sealed")
    return refs


def select(table, cases, history=()):
    """Fill a separate discovery quota without using case labels or GT coordinates."""
    refs = retrieve(table, cases, history)
    last, counts = _visits(history)
    used = {table[r["name"]]["family"] for r in refs}
    pool = {k for k, r in table.items() if k.startswith("X") and r["family"] not in used}
    free = []

    def priority(k):
        near = max((gt_index.similarity(table[k]["topology"], table[j]["topology"],
                                        "organization") for j in free), default=0)
        return last.get(k, 0), counts[k], near, model.fingerprint([POLICY, k])

    for _ in range(DISCOVERY):
        check(pool, "exploration pool exhausted; do not borrow evaluation references")
        k = min(pool, key=priority)
        free.append(k)
        refs.append(dict(name=k, sha=table[k]["gt"], kind="explore"))
        pool = {j for j in pool if table[j]["family"] != table[k]["family"]}
    return refs


def check_selection(table, plan, history):
    check(plan.get("policy") == POLICY and plan["metric"] == "organization"
          and plan["references"] == select(table, plan["topic"]["cases"], history),
          "different reference selection")


def memory(db, state):
    """Derive a read-only study notebook from the same authenticated journal."""
    last, counts = _visits(state.gt_history)
    trials = {}
    for rid, t in state.runs.items():
        receipt = t.get("gt_review")
        if receipt:
            trials.setdefault(receipt["plan"], []).append(
                dict(trial=rid, outcome=t.get("outcome") or "pending"))
    entries = []
    kept = {r["plan"]: r for r in getattr(state, "kept_reviews", ())}
    for i, plan in enumerate(state.gt_history, 1):
        attempts = trials.get(model.fingerprint(plan), [])
        item = dict(review=i, issue=plan["issue"], cases=plan["topic"]["cases"],
                    references=[dict(name=r["name"], kind=r["kind"]) for r in plan["references"]],
                    trials=attempts)
        if attempts:
            for trial in attempts:
                trial["decisions"] = [r for r in state.comparisons if r["proposal"] == trial["trial"]]
            notes = db.read(attempts[-1]["trial"] + "/gt-notes")
            check(gt_review.validate(plan, notes) == state.runs[attempts[-1]["trial"]]["gt_review"],
                  "GT observations changed")
            item["notes"] = notes
        key = model.fingerprint(plan)
        if key in kept:
            record = kept[key]
            note = db.read(record["path"])
            check(gt_review.validate(plan, note) == record["receipt"] and note["choice"] == "keep",
                  "GT observation-only record changed")
            item.update(notes=note, kept=True, after=record["after"])
        entries.append(item)
    seen = {k: dict(visits=counts[k], last=last[k]) for k in sorted(last)}
    return dict(policy=POLICY, seen=seen, unseen=len(state.reference_ids)-len(seen), reviews=entries)


def plan_for(state, cases, issue, previous):
    plan = dict(version=state.gt_review, index=gt_index.INDEX, metric="organization", policy=POLICY,
                topic=gt_review.inputs(state, cases), issue=model.explain(issue),
                previous=previous, judge=state.current["judge"]["id"],
                references=select(state.table, cases, state.gt_history))
    if iteration.shared(state.policy):
        plan["study_questions"] = QUESTIONS
    return plan


def present(db, state, cases, issue):
    check(state.schedule() in ("targeted-GT", "judge-proposal", "judge-notes"),
          "resolve the pending comparison before GT study")
    plan = state.gt_plan or plan_for(state, cases, issue, db.tip)
    if not state.gt_plan:
        gt_review.check_plan(state, plan, db.tip)
    sections = []
    for ref in plan["references"]:
        src = panel.get(state.study, state.table, ref["name"], image=True)
        label = {"original": "针对性 · 原图", "similar": "针对性 · 连接相似",
                 "explore": "自主探索"}[ref["kind"]]
        why = escape("、".join(ref.get("shared", [])))
        if why:
            why = f'与 {escape(ref["case"])} 共有 {why}'
        sections.append(f'<section><h2>{label} · {escape(ref["name"])}</h2><small>{why}</small>'
                        f'<img alt="参考图" src="data:image/svg+xml;base64,{solver.encoded(src)}"></section>')
    advice = ""
    if plan.get("study_questions"):
        advice = "<p>" + escape(GUIDE) + "</p><ul>" + "".join(
            f"<li><b>{name}</b>　{escape(q)}</li>" for name, q in QUESTIONS.items()) + "</ul>"
        if state.match:
            advice += "<p>已有两份公式在比较。本次记录观察和后续想法，choice 填 keep。</p>"
    page = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>本次复核</title>'
            '<style>body{font:16px system-ui;color:#142c42;margin:auto;width:95%}'
            'main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,465px),1fr));gap:18px}'
            'section{border:1px solid #cfdadf;padding:12px}img{display:block;width:100%;height:55vh;'
            'object-fit:contain}h2{font-size:16px}</style>'
            f'<h1>{escape(plan["issue"])}</h1>针对性参考 {len(sections)-DISCOVERY} 张，自主探索 {DISCOVERY} 张。'
            '前者核对争议和反例，后者独立检验规律及其边界。连接相似不保证功能一致。'
            + advice + '<main>' + "".join(sections) + '</main></html>')
    dest = db.home / "references" / model.fingerprint(plan)[:16]
    path = dest / "notes.json"
    if not state.gt_plan:
        db.record("gt_reference", plan)
        state.apply(db.events[-1])
    if not path.exists():
        storage.atomic(path, packed(gt_review.template(plan)))
    storage.atomic(dest / "index.html", page)
    result = dict(page=str(dest / "index.html"), notes=str(path), cases=plan["topic"]["cases"],
                  targeted=len(sections)-DISCOVERY, exploration=DISCOVERY)
    if advice:
        result.update(guide=GUIDE, questions=QUESTIONS, next=state.schedule(),
                      allowed=["keep"] if state.match else [*QUESTIONS, "keep"])
    return result
