#!/usr/bin/env python3
"""文档门禁：注册表双向一致 / 头部元信息 / 重复标题 / 链接失效 / 篇幅 / 未申报顶层目录。

来源：ironforge tools/gate.py G-Docs 精简版（方法文档 references/02-engineering/docs-management.md）。

用法：
  python doc_gate.py --project-root <项目根>
退出码：0=通过；1=有 FAIL；2=缺 docs/README.md 注册表（无 docs/ 的项目请勿运行）。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

LIMITS = {"adr": 60, "规范": 200, "设计": 400}
DEFAULT_WARN_LIMIT = 400
META_RE = re.compile(r"^\s*>\s*类型:\s*(\S+)\s*\|\s*状态:\s*(\S+)\s*\|\s*负责人:\s*(\S+)\s*\|\s*更新:\s*(\S+)", re.M)
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")
TABLE_DOC_RE = re.compile(r"^\|\s*([^|]+?)\s*\|")


def fail(msg: str) -> str:
    return f"[FAIL] {msg}"


def warn(msg: str) -> str:
    return f"[WARN] {msg}"


def collect_registry(root: Path) -> tuple[set[str], set[str]]:
    """从 docs/README.md 提取登记的文档路径（仅「注册表」节表格首列）与白名单目录。"""
    registry: set[str] = set()
    registered_dirs: set[str] = set()
    section = ""
    for line in (root / "docs" / "README.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line
            continue
        if "白名单" in section:
            for token in re.findall(r"`([\w.\-]+)(?:/)?`", line):
                registered_dirs.add(token.rstrip("/"))
            continue
        if "注册表" not in section or not line.startswith("|"):
            continue
        cell = TABLE_DOC_RE.match(line)
        if not cell:
            continue
        name = cell.group(1).strip().strip("`")
        if not name or name in ("文档", "---", "说明", "README.md") or name.startswith(":"):
            continue
        registry.add(name if name.endswith("/") else name)
    return registry, registered_dirs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project-root", default=".")
    args = ap.parse_args()
    root = Path(args.project_root).resolve()
    docs = root / "docs"
    readme = docs / "README.md"
    problems: list[str] = []
    notes: list[str] = []

    if not readme.exists():
        print(fail("缺少 docs/README.md 注册表"))
        return 2

    registry, declared_dirs = collect_registry(root)

    # 1) 注册表 ↔ 磁盘 双向一致（带 / 结尾按目录核对；specs/ 等根级目录按项目根解析）
    reg_dirs = {r.rstrip("/") for r in registry if r.endswith("/")}
    reg_files = {r for r in registry if not r.endswith("/")}
    actual = {str(p.relative_to(docs)).replace("\\", "/")
              for p in docs.rglob("*.md") if p.name != "README.md"}
    all_dirs = {str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*") if p.is_dir()}
    all_files = {str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*.md")}

    def exists(rel: str, is_dir: bool) -> bool:
        return (rel in all_dirs if is_dir else rel in all_files or rel in actual)

    for missing in sorted(actual - reg_files - reg_dirs):
        problems.append(fail(f"文档未在注册表登记: docs/{missing}"))
    for missing in sorted(reg_files):
        if not exists(missing, is_dir=False):
            problems.append(fail(f"注册表指向不存在的文档: docs/{missing}"))
    for missing in sorted(reg_dirs):
        if not exists(missing, is_dir=True):
            problems.append(fail(f"注册表指向不存在的目录: docs/{missing}"))

    # 2) 头部元信息 + 重复标题 + 链接 + 篇幅
    titles: dict[str, str] = {}
    for rel in sorted(actual):
        text = (docs / rel).read_text(encoding="utf-8")
        meta = META_RE.search(text)
        if not meta:
            problems.append(fail(f"头部缺元信息(类型|状态|负责人|更新): docs/{rel}"))
        title_m = re.match(r"^#\s+(.+)", text)
        if title_m:
            t = title_m.group(1).strip()
            if t in titles:
                problems.append(fail(f"重复文档标题「{t}」: docs/{titles[t]} 与 docs/{rel}"))
            else:
                titles[t] = rel
        lines = text.splitlines()
        limit = LIMITS.get(meta.group(1) if meta else "", DEFAULT_WARN_LIMIT)
        if len(lines) > limit:
            notes.append(warn(f"篇幅超限({len(lines)}>{limit}): docs/{rel}"))
        for link in LINK_RE.findall(text):
            if link.startswith(("http://", "https://", "mailto:")):
                continue
            target = (docs / rel).parent / link
            if not target.exists():
                problems.append(fail(f"链接失效: docs/{rel} -> {link}"))

    # 3) 未申报顶层目录
    top_declared = set(declared_dirs)
    for child in root.iterdir():
        if child.is_dir() and not child.name.startswith(".") and child.name not in {"__pycache__", "node_modules", ".venv"} and child.name not in top_declared:
            known = {"docs", "src", "tests", "tools", "scripts", "specs", "frontend", "desktop"}
            if child.name not in known:
                notes.append(warn(f"未申报的顶层目录: {child.name}/（建议在注册表白名单登记）"))

    for line in problems + notes:
        print(line)
    print(f"[doc_gate] FAIL={len(problems)} WARN={len(notes)} docs={len(actual)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
