"""Initialise a copied P90 once, in this folder. No model, network, or original database."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
META = Path("config/new-copy.json")
MANIFEST = Path("config/manifest.json")
HOME = Path("experiment/study")
JOURNAL = HOME / "journal.sqlite3"
STAMP = Path("experiment/instance.json")
WS_FILES = (".gitignore", ".gitattributes", "P90.cmd", "version.cmd", "START.md", "AGENTS.md",
            "proposals/.gitkeep", "notes/README.md", "materials/README.md",
            "materials/generator.py", "materials/judge.py")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def clean_path(root, rel):
    p = root / rel
    require(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root) and
            p.resolve().relative_to(root).as_posix() == rel, f"invalid input file: {rel}")
    return p


def check_seed(root):
    seed = json.loads((root / META).read_bytes())
    manifest = (root / MANIFEST).read_bytes()
    require(sha256(manifest).hexdigest() == seed["manifest"], "incorrect seed manifest")
    files = json.loads(manifest)
    for rel, digest in files.items():
        p = clean_path(root, rel)
        require(sha256(p.read_bytes()).hexdigest() == digest, f"seed content changed: {rel}")
    return files


def duplicate(target, no_open):
    require((ROOT / META).is_file(), "请从 P90-Template 创建副本，禁止复制运行中的实验。")
    require(not target.exists() and not target.is_relative_to(ROOT), "目标必须为母板之外尚不存在的目录。")
    require(not any((p / "config/protocol.json").exists() and (p / "workspace").is_dir()
                    for p in target.parents), "请在现有实验目录之外创建副本，防止交叉读取。")
    files = check_seed(ROOT)
    target.mkdir(parents=True, exist_ok=False)
    for rel in [*files, META, MANIFEST]:
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, target / rel)
    # Re-enter with the *new* interpreter search path and ledger root.
    env = os.environ.copy()
    engine = target / "runtime/engines/netlist2schematic"
    env.update(P90_ROOT=str(target), P90_ENGINE=str(engine), P90_DATA=str(target / "experiment"),
               N2S_RSI_HOME=str(target / HOME), PYTHONPATH=os.pathsep.join([str(engine/"tools"), str(engine)]))
    call = [sys.executable, "-B", "-P", "-X", "utf8", str(target / "config/bootstrap.py")]
    subprocess.run(call + (["--no-open"] if no_open else []), cwd=target, env=env, check=True)


def git_zero():
    ws = ROOT / "workspace"
    def git(*args):
        subprocess.run([os.environ["P90_GIT"], "-C", str(ws), *args], check=True,
                       env={k:v for k,v in os.environ.items() if not k.startswith("GIT_")})
    git("init", "-q", "-b", "paper90-local")
    git("config", "--local", "user.name", "P90 Local Lab")
    git("config", "--local", "user.email", "p90@localhost")
    git("config", "--local", "commit.gpgSign", "false")
    git("add", "--", *WS_FILES)
    git("commit", "-q", "-m", "Start independent P90 v3 with frozen G0 and E0")
    git("tag", "p90-v3-zero")


def new_lab():
    from n2s_rsi import storage
    from n2s_rsi.paper import study
    data = ROOT / "experiment"
    require((ROOT / META).is_file(), "缺少原有账本。请恢复备份，不会重新初始化。")
    seed = json.loads((ROOT / META).read_bytes())
    require(ROOT != Path(seed["master"]).resolve(), "这是干净母板。请先复制整个文件夹，再双击副本中的 Start.cmd。")
    require(not (ROOT / STAMP).exists() and not (ROOT / HOME).exists() and
            not (ROOT / "workspace/.git").exists(), "这里已有实验痕迹，请保留原目录，使用干净副本。")
    print("正在校验冷启动文件和本机环境…", flush=True)
    files = check_seed(ROOT)
    for p in (ROOT / "workspace").rglob("*"):
        if p.is_file():
            require(p.relative_to(ROOT).as_posix() in files, "新实验工作区已有其他材料，请使用干净副本。")
    require(Path(os.environ["P90_GIT"]).is_file(), "缺少本地 Git，请检查 config/environment.cmd")
    require(Path(study.__file__).resolve().is_relative_to(ROOT / "runtime"), "控制器路径不属于新副本。")
    limits = study.policy()["limits"]
    available = storage.resources(ROOT, limits)
    require(not available["risks"], "资源保护已暂停初始化，未创建账本。请在可用内存至少 "
            f"{limits['free_ram_mib']} MiB、可用磁盘至少 {limits['free_disk_mib']} MiB 时重试。"
            f"当前状态 {available}")
    (ROOT / "workspace/outputs").mkdir(exist_ok=True)
    print("重放 G0 的 30 个回归样例，仅首次启动执行。不会调用模型。", flush=True)
    home = ROOT / HOME
    home.mkdir(exist_ok=False)
    with study.neutral(), storage.writer(home), storage.Ledger(home, new=True) as db:
        study.initialize(db, data / "panel/public", data / "baseline-v2")
        state = study.State(db)
        state.compatible()
        require(len(db.events) == 1 and not state.runs and state.completed == 0, "初始化结果不符合冷启动要求")
        start = db.audit()["tip"]
    git_zero()
    with (ROOT / STAMP).open("x", encoding="utf-8") as f:
        json.dump(dict(created=datetime.now(timezone.utc).isoformat(), root=str(ROOT), first=start,
                       seed=seed["manifest"]), f, ensure_ascii=False, indent=2)
    print("新账本和本地 Git 已就绪。", flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("target", type=Path, nargs="?")
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--ensure", action="store_true")
    args = p.parse_args()
    if args.target:
        return duplicate(args.target.resolve(), args.no_open)
    if not (ROOT / JOURNAL).is_file():
        new_lab()
    if (ROOT / META).is_file():
        require((ROOT / STAMP).is_file(), "副本初始化未完成，请勿覆盖，换干净目录重新复制。")
        stamp = json.loads((ROOT / STAMP).read_bytes())
        require(Path(stamp["root"]) == ROOT, "此账本属于另一目录，禁止用已启动的实验创建新实验。")
    if args.ensure:
        return
    subprocess.run([sys.executable, "-B", "-P", "-X", "utf8", str(ROOT / "config/verify.py")], check=True)
    print("研究工作区", ROOT / "workspace", flush=True)
    if not args.no_open:
        workspace = next(ROOT.glob("*.code-workspace"))
        try:
            os.startfile(workspace)
        except OSError:
            print("请在 VS Code 打开", workspace, flush=True)
            input("按回车键退出。")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"P90 · {exc}", file=sys.stderr)
        sys.exit(2)
