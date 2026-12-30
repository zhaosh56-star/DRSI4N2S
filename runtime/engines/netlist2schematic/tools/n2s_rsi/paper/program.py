"""Small data-only extension of the research source protocol for cold starts.

A study revision is a single function in a restricted, non-importable language.
Experiments receive plain anonymous records. No process, Python code object,
image, reference answer, champion result or filesystem is part of the language.
"""

from __future__ import annotations

import ast
import math
import operator

from n2s_judge.evidence import check
from n2s_rsi.rubric import _parse

ARITHMETIC = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Mod: operator.mod, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
}
COMPARISON = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Gt: operator.gt, ast.Lt: operator.lt,
    ast.GtE: operator.ge, ast.LtE: operator.le, ast.In: lambda x, y: x in y,
    ast.NotIn: lambda x, y: x not in y,
}
FUNCTIONS = {
    'abs': abs, 'round': round, 'max': max, 'min': min, 'sum': sum, 'len': len,
    'range': range, 'sqrt': math.sqrt, 'ceil': math.ceil, 'floor': math.floor,
    'sorted': sorted, 'any': any, 'all': all,
}
NODES = (ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Name, ast.Constant,
         ast.Load, ast.Store, ast.UnaryOp, ast.Not, ast.USub, ast.BinOp, ast.Compare, ast.BoolOp,
         ast.And, ast.Or, ast.IfExp, ast.Call, ast.Subscript, ast.List, ast.Tuple, ast.ListComp,
         ast.comprehension, ast.Assign, ast.If, ast.For, *ARITHMETIC, *COMPARISON)
LIMIT = 4096


def number(value):
    check(type(value) in (int, float) and -1e10 <= value <= 1e10, 'invalid or unbounded number')
    return value


def parse(source, role):
    arg = {'place': 'parts', 'cost': 'drawing'}[role]
    tree = _parse(source)
    check(len(tree.body) == 1 and type(tree.body[0]) is ast.FunctionDef, 'one function required')
    fn = tree.body[0]
    a = fn.args
    check(fn.name == role and not fn.decorator_list and not fn.returns and not a.vararg
          and not a.kwarg and not a.kwonlyargs and not a.posonlyargs and not a.defaults
          and len(a.args) == 1 and a.args[0].arg == arg and not a.args[0].annotation
          and not getattr(fn, 'type_params', ()) and type(fn.body[-1]) is ast.Return,
          'expected ' + role + '(' + arg + ') with one final return')
    for node in ast.walk(fn):
        check(type(node) in NODES, 'unsupported syntax: ' + type(node).__name__)
        if isinstance(node, ast.FunctionDef):
            check(node is fn, 'no nested definitions')
        if isinstance(node, ast.Return):
            check(node is fn.body[-1] and node.value is not None, 'only the last statement can return')
        if isinstance(node, ast.Call):
            check(isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS and not node.keywords,
                  'unavailable function')
        if isinstance(node, ast.Assign):
            check(len(node.targets) == 1 and type(node.targets[0]) is ast.Name, 'assign one local')
        if isinstance(node, (ast.For, ast.comprehension)):
            check(type(node.target) is ast.Name and not getattr(node, 'is_async', 0)
                  and not getattr(node, 'orelse', ()), 'invalid iteration')
        if isinstance(node, ast.ListComp):
            check(len(node.generators) == 1, 'one iterator per comprehension')
        if isinstance(node, ast.Constant):
            if type(node.value) is str:
                check(0 < len(node.value) <= 40, 'use short field names')
            elif type(node.value) is not bool:
                number(node.value)
    return fn


class Machine:
    """Limit loop iterations, materialized values and operations in either role."""

    def __init__(self):
        self.left = 250_000
        self.items = 50_000

    def tick(self, n=1):
        self.left -= n
        check(self.left >= 0, 'proposal instruction budget exhausted')

    def sized(self, values):
        check(type(values) in (dict, list, tuple, range, str) and len(values) <= LIMIT,
              'invalid sequence')
        return values

    def created(self, value):
        if type(value) is bool:
            return value
        if type(value) in (list, tuple, range):
            self.items -= len(value)
            check(self.items >= 0, 'proposal sequence budget exhausted')
            return self.sized(value)
        return number(value)

    def seq(self, expr, env):
        return self.sized(self.value(expr, env))

    def value(self, node, env):
        self.tick()
        read = lambda n: self.value(n, env)
        if isinstance(node, ast.Name):
            check(node.id in env, 'unknown local: ' + node.id)
            return env[node.id]
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Subscript):
            return self.seq(node.value, env)[read(node.slice)]
        if isinstance(node, ast.BinOp):
            a, b = read(node.left), read(node.right)
            if type(node.op) is ast.Add and type(a) is list and type(b) is list:
                return self.created(a + b)
            return self.created(ARITHMETIC[type(node.op)](number(a), number(b)))
        if isinstance(node, ast.UnaryOp):
            return -number(read(node.operand)) if isinstance(node.op, ast.USub) else not read(node.operand)
        if isinstance(node, ast.BoolOp):
            test = all if isinstance(node.op, ast.And) else any
            return test(read(t) for t in node.values)
        if isinstance(node, ast.Compare):
            left = read(node.left)
            for op, cmp in zip(node.ops, node.comparators, strict=True):
                right = read(cmp)
                if type(op) in (ast.In, ast.NotIn):
                    self.tick(len(self.sized(right)))
                    check(type(left) in (str, int, float), 'simple membership only')
                else:
                    check(type(left) in (str, int, float, bool) and type(right) in (str, int, float, bool),
                          'simple comparison only')
                if not COMPARISON[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            return read(node.body if read(node.test) else node.orelse)
        if isinstance(node, (ast.List, ast.Tuple)):
            return self.created([read(v) for v in node.elts])
        if isinstance(node, ast.ListComp):
            it, = node.generators
            scope = env.copy()
            results = []
            for item in self.seq(it.iter, env):
                self.tick()
                scope[it.target.id] = item
                if all(self.value(x, scope) for x in it.ifs):
                    results.append(self.value(node.elt, scope))
            return self.created(results)
        if isinstance(node, ast.Call):
            name = node.func.id
            args = [read(v) for v in node.args]
            if name in ('min', 'max', 'sum', 'sorted'):
                values = self.sized(args[0]) if len(args) == 1 else args
                self.tick(len(values))
                check(all(type(x) in (int, float, bool) for x in values), 'scalar reductions only')
                if name in ('sum', 'sorted'):
                    check(len(args) == 1, 'apply to one sequence')
            if name == 'round':
                check(len(args) == 1 or (len(args) == 2 and abs(number(args[1])) <= 10), 'invalid round')
            if name in ('any', 'all'):
                self.tick(len(self.sized(args[0])))
            return self.created(FUNCTIONS[name](*args))
        raise ValueError('unsupported expression')

    def statements(self, body, env):
        for node in body:
            self.tick()
            if isinstance(node, ast.Assign):
                env[node.targets[0].id] = self.value(node.value, env)
            elif isinstance(node, ast.If):
                self.statements(node.body if self.value(node.test, env) else node.orelse, env)
            elif isinstance(node, ast.For):
                for item in self.seq(node.iter, env):
                    self.tick()
                    env[node.target.id] = item
                    self.statements(node.body, env)
            else:
                raise ValueError('invalid statement')


def evaluate(source, role, data):
    fn = parse(source, role)
    env = {fn.args.args[0].arg: data}
    vm = Machine()
    try:
        vm.statements(fn.body[:-1], env)
        out = vm.value(fn.body[-1].value, env)
        return number(out) if role == 'cost' else out
    except (ArithmeticError, KeyError, TypeError, IndexError) as exc:
        raise ValueError('invalid ' + role + ' proposal: ' + str(exc)[:120]) from exc
