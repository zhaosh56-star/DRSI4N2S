"""Independent readout of the frozen restricted-language estimator. Never execute proposals."""
import ast
import hashlib
import math
import re
from collections import Counter
from statistics import fmean

from n2s_rsi.paper import panel, program

E0 = panel.seed()["judge"]
MARK = re.compile(r"^\s*#\s*@metric\s+([A-Za-z_]\w*)\s+(lower|higher|neutral)"
                  r"(?:\s+([A-Za-z_]\w*|-))?(?:\s*\|\s*([^|]*))?(?:\|([^|]*))?\s*$")


def _terms(node):
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        yield from _terms(node.left)
        yield from _terms(node.right)
    else:
        yield node


def _value(x):
    return type(x) in (int, float) and -1e10 <= x <= 1e10 and math.isfinite(x)


class Formula:
    """Use the original machine, its budgets, and its final local scope in one pass."""
    def __init__(self, code):
        self.code = code
        self.sha = hashlib.sha256(code.encode()).hexdigest()
        self.fn = fn = program.parse(code, "cost")
        self.warnings = []
        self.fields = {}
        self.terms = {}
        last = fn.body[-1].value
        self.fields["cost"] = dict(key="cost", label="综合代价", direction="lower",
                                   unit="分", kind="score", expr=ast.unparse(last))
        if code == E0:
            return
        marks = {}
        for i, line in enumerate(code.splitlines(), 1):
            if not line.lstrip().startswith("# @metric"):
                continue
            m = MARK.fullmatch(line)
            if not m or m[1] == "cost" or m[1] in marks:
                self.warnings.append(f"第 {i} 行的指标声明重复或格式无效")
                continue
            marks[m[1]] = m.groups()[1:]
        assignments = [x for x in ast.walk(fn) if isinstance(x, ast.Assign)]
        top = [x.targets[0].id for x in fn.body if isinstance(x, ast.Assign)]
        for key in dict.fromkeys([*marks, *top]):
            if key == "cost":
                continue
            lines = sorted((x for x in assignments if x.targets[0].id == key), key=lambda x: x.lineno)
            if not lines:
                self.warnings.append(f"{key} 没有对应的赋值")
                continue
            direction, mask, label, unit = marks.get(key, ("neutral", "", "", ""))
            expr = "\n".join(f"L{x.lineno}  {ast.unparse(x)}" for x in lines)
            self.fields[key] = dict(key=key, label=(label or "").strip() or key,
                                    direction=direction, mask=mask if mask != "-" else "",
                                    unit=(unit or "").strip(), expr=expr,
                                    kind="named" if key in marks else "auto")
        # Show actual subexpressions (not claimed marginal contributions) for inline additions.
        branch = last.left if isinstance(last, ast.BinOp) and isinstance(last.op, ast.Div) else last
        parts = list(_terms(branch))
        if len(parts) > 1:
            for n, term in enumerate(parts, 1):
                if isinstance(term, (ast.Name, ast.Constant)):
                    continue
                key = f"@term{n}"
                self.terms[key] = term
                self.fields[key] = dict(key=key, label=f"表达式 {n}", direction="neutral",
                                        unit="", expr=ast.unparse(term), kind="term")

    def extract(self, obs):
        env = {"drawing": obs}
        machine = program.Machine()
        try:
            machine.statements(self.fn.body[:-1], env)
            score = program.number(machine.value(self.fn.body[-1].value, env))
        except (ArithmeticError, KeyError, TypeError, ValueError, IndexError, OverflowError) as exc:
            return {}, str(exc)[:150]
        values = {"cost": score}
        for k, f in self.fields.items():
            if f["kind"] not in ("auto", "named"):
                continue
            mask = f.get("mask")
            if mask:
                valid = env.get(mask)
                if not (valid is True or (_value(valid) and valid > 0)):
                    continue
            if _value(env.get(k)):
                values[k] = env[k]
        # Separate budget for display only. Never execute Python source, never modify a vote.
        extra = program.Machine()
        for k, node in self.terms.items():
            try:
                x = extra.value(node, env)
                if _value(x):
                    values[k] = x
            except (ArithmeticError, KeyError, TypeError, ValueError, IndexError):
                continue
        return values, None


def definitions(formula, samples):
    found = Counter(k for r in samples for k in r)
    return [dict(f, observed=found[k]) for k, f in formula.fields.items()
            if f["kind"] != "auto" or found[k]]


def aggregate(records, keys):
    """Missing/failed cases never enter a mean as zero. Expose common valid subsets too."""
    result = {}
    for key in keys:
        series = [{k: r[key] for k, r in row.items() if key in r} for row in records]
        shared = set.intersection(*(set(s) for s in series)) if series else set()
        result[key] = [dict(n=len(s), mean=fmean(s.values()) if s else None,
                            common=fmean(s[k] for k in sorted(shared)) if shared else None,
                            commonN=len(shared)) for s in series]
    return result
