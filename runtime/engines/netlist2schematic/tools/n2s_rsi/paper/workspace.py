"""One-way exports for a fresh investigator. Keep the owner gallery out of the workspace."""
from __future__ import annotations

from n2s_judge.evidence import check, packed
from n2s_rsi import readers, solver, storage
from . import engine, panel

GUIDE = """# 电路图研究 · 参与者工作区

目标是让电路工程师更容易读懂生成图，并研究怎样比较同一网表的两种画法。请自己观察探索样本，写下假设、能推翻它的反例及预期结果。每次只改一种程序。不要读取工作区以外的研究者资料，也不要把某张图的名字、答案或坐标写进程序。

## 材料

- explore 中每个编号有参考图 PNG、原网表和按网表顺序导出的 parts。参考图可以提供启发，不保证完美。
- generator.py 包含当前的 place(parts)。返回每个器件的 [x, y, q]。x 向右，y 向下，坐标为偶整数。q 是 variants 的下标。各变体含真实引脚名、网络整数、供电标记、相对坐标和出线方向。各器件的输出顺序固定。
- judge.py 包含当前的 cost(drawing)。每次只读一张匿名成品，返回一个有限数，越低越好。比较对象始终是同一网表的两张图。
- drawing 含 length、crossings、bends、connections、parts、wires。parts 内有 kind、x、y、orientation、pins。每个 pin 含 pin、net、supply、x、y、direction。每条 wire 含 net、x1、y1、x2、y2。非供电网的连接数按端子数减一求和。

## 程序语言

每份提案仅含一个上述签名的函数。支持常量、局部变量、下标、算术、比较、布尔运算、条件表达式、if、for、列表、元组和单层列表推导，函数末尾写唯一一条 return。布尔表达式返回真假。用 a = a + [v] 生成新列表，不修改输入。支持 abs、round、max、min、sum、len、range、sqrt、ceil、floor、sorted、any、all。只对标量序列排序，不能引入模块、调用其他方法或访问文件。每图至多 250000 个解释步骤，单个序列不超过 4096 项。

只将变更的函数交给实验控制端。盲评者与提案者必须各自开新上下文。接收结果后记录失败、不明确之处和可能的混杂因素。
"""


def export(state, path):
    check(not path.exists(), "export only to a new directory")
    path.mkdir(parents=True)
    storage.atomic(path / "README.md", GUIDE)
    for axis, name in (("algorithm", "generator.py"), ("judge", "judge.py")):
        storage.atomic(path / name, state.current[axis]["code"])
    dest = path / "explore"
    dest.mkdir()
    tasks = []
    with engine.foundation():
        for k in sorted(state.reference_ids):
            circuit = dest / (k + ".cir")
            storage.atomic(circuit, panel.get(state.study, state.table, k))
            _, _, _, parts = engine.circuit(circuit, state.table[k]["cell"])
            storage.atomic(dest / (k + ".json"), packed(parts))
            raw = panel.get(state.study, state.table, k, image=True)
            tasks.append(readers.plate(dest / (k + ".png"), [[(k, raw)]], width=1120, height=810))
    readers.render(tasks)
    for k in state.reference_ids:
        check((dest / (k + ".png")).read_bytes().startswith(b"\x89PNG\r\n\x1a\n"),
              "missing exploratory image")
    return dict(folder=str(path), references=len(tasks))


def cases(db, state, keys, dest, trial_id=None):
    """Expose development outcomes only. Neither old GT nor confirmation drawings enter."""
    check(not dest.exists() and 1 <= len(keys) <= 40 and len(set(keys)) == len(keys),
          "use a new location and distinct study keys")
    t = state.runs[trial_id] if trial_id else None
    check(t is None or (t["axis"] == "algorithm" and t["phase"] == "closed"),
          "only closed algorithm trials are available")
    tasks = []
    records = {}
    for k in keys:
        check(k in state.table, "no confirmation or test cases may be exported")
        if t is None:
            check(k.startswith("R"), "baseline inspection is for regression outcomes")
            job = db.read("G0/" + k)
            image = solver.decoded(job["proof"]["image"])
            records[k] = job["proof"]["observation"]
            views = [("G0", image)]
        else:
            check(k in t["done"], "case was not run")
            job = db.read(t["id"] + "/cases/" + k)
            if job["row"]["status"] != "paired":
                records[k] = {"status": job["row"]["status"]}
                continue
            views = [("A", solver.decoded(job["left"])), ("B", solver.decoded(job["native"][1]))]
            records[k] = {"observations": [q["drawing"] for q in job["inputs"]],
                          "comparison": job["row"]["comparison"]}
            if "votes" in t:
                result = next((v for v in db.read(t["id"] + "/labels") if v["id"] == k), None)
                if result:
                    records[k]["majority"] = result["target"]
        tasks.append(readers.plate(dest / (k + ".png"), [views], width=960, height=720))
    if tasks:
        readers.render(tasks)
    storage.atomic(dest / "drawings.json", packed(records))
    return dict(folder=str(dest), images=len(tasks))
