#!/usr/bin/env python3
"""注释完整性门禁：扫描本次变更文件中的公开符号是否缺 docstring/注释。

来源：coding-rules-common.md §3 注释完整性（此前只靠声明，无机器核对）。
用法：
  python comment_gate.py --git                 # 用 git diff（HEAD+暂存）找变更文件
  python comment_gate.py --files src/a.py,src/b.py
退出码：0=通过；1=有缺注释的公开符号；2=无变更文件（未跑或参数错）。
测试文件（tests/、test_*.py、*_test.*）跳过。
"""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from pathlib import Path

TEST_PAT = re.compile(r"(^|/)(tests?/|test_[^/]*$|[^/]*_test\.)")
LANG_MAP = {".py": "python", ".ts": "ts", ".tsx": "ts", ".js": "ts", ".jsx": "ts", ".go": "go", ".dart": "dart"}


def git_changed_files(root: Path) -> list[str]:
    out = subprocess.run(["git", "diff", "--name-only", "HEAD"], cwd=root,
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    files = set(out.stdout.split())
    untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
    files.update(untracked.stdout.split())
    return sorted(files)


def is_public(name: str) -> bool:
    return not name.startswith("_")


def check_python(path: Path) -> list[str]:
    problems = []
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if is_public(node.name) and node.name != "main" and not ast.get_docstring(node):
                problems.append(f"{path.as_posix()}:{node.lineno} 函数 `{node.name}` 缺 docstring")
        elif isinstance(node, ast.ClassDef):
            if is_public(node.name) and not ast.get_docstring(node):
                problems.append(f"{path.as_posix()}:{node.lineno} 类 `{node.name}` 缺 docstring")
    return problems


def check_ts(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    problems = []
    decl = re.compile(r"^\s*export\s+(?:async\s+)?(?:default\s+)?(function|class|const|interface)\s+([A-Za-z_$][\w$]*)")
    for i, line in enumerate(lines):
        m = decl.match(line)
        if not m:
            continue
        above = "\n".join(lines[max(0, i - 4):i])
        if not re.search(r"/\*\*|///|^\s*//", above):
            problems.append(f"{path.as_posix()}:{i + 1} {m.group(1)} `{m.group(2)}` 缺注释（/** */ 或 //）")
    return problems


def check_go(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    problems = []
    for i, line in enumerate(lines):
        m = re.match(r"^(func|type)\s+(\p{Lu}[\w]*)", line) or re.match(r"^func\s+\([^)]+\)\s+([A-Z][\w]*)", line)
        if not m:
            m = re.match(r"^func\s+\(([^)]+)\)\s+([A-Z][\w]*)", line)
            if not m:
                continue
        if i > 0 and lines[i - 1].strip().startswith("//"):
            continue
        name = m.group(m.lastindex)
        problems.append(f"{path.as_posix()}:{i + 1} 导出 {m.group(1)} `{name}` 缺 // 注释")
    return problems


def check_dart(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    problems = []
    decl = re.compile(r"^\s*(?:abstract\s+)?(class|enum|mixin|extension)\s+([A-Za-z_$][\w$]*)")
    for i, line in enumerate(lines):
        m = decl.match(line)
        if m and not re.search(r"/\*\*|///", "\n".join(lines[max(0, i - 3):i])):
            problems.append(f"{path.as_posix()}:{i + 1} {m.group(1)} `{m.group(2)}` 缺 /// 注释")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--git", action="store_true", help="用 git diff 确定变更文件")
    ap.add_argument("--files", default="", help="逗号分隔的变更文件清单")
    ap.add_argument("--root", default=".")
    args = ap.parse_args()
    root = Path(args.root).resolve()

    files = git_changed_files(root) if args.git else [f.strip() for f in args.files.split(",") if f.strip()]
    files = [f for f in files if Path(root / f).suffix in LANG_MAP and not TEST_PAT.search(f.replace("\\", "/"))]
    if not files:
        print("[comment_gate] 无待检查的变更源码文件（测试文件/非源码已跳过）")
        return 2

    problems: list[str] = []
    checkers = {"python": check_python, "ts": check_ts, "go": check_go, "dart": check_dart}
    for f in files:
        path = root / f
        if not path.exists():
            continue
        problems.extend(checkers[LANG_MAP[path.suffix]](path))

    for p in problems:
        print(f"[FAIL] {p}")
    print(f"[comment_gate] 缺注释公开符号={len(problems)} 检查文件={len(files)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
