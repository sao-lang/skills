#!/usr/bin/env python3
"""overview 路径定位：用「会话指针文件」锁定唯一 overview，解决同一会话多轮对话写到同一文件。

设计原则：**零外部依赖、所有 agent 通用**。不读任何环境变量（各家不统一），
只读写项目里的一个指针文件 `.conductor-session.json`——任何 agent 都能读写文件。

机制（最小状态）：
  - 所有 conductor 产物收进项目根的 `.conductor/` 目录，内部分类：
      `.conductor/session.json`   会话指针（gitignore）
      `.conductor/overviews/`     会话记录（入版本库）
      `.conductor/contracts/`     变更契约（入版本库）
      `.conductor/ledgers/`       承诺/迁移台账（gitignore）
      `.conductor/baselines/`     纯净基线（gitignore）
    首次使用自动生成 `.conductor/README.md` 布局说明。
  - 指针文件只存 `{"sid":"8位短hash"}`——不写 topic/created/status，减少噪声与敏感信息。
  - 兼容旧 `session_id` 字段与旧根目录散落文件（`.conductor-session.json`、`overviews/`）：读取时向后兼容，写入一律落新布局。
  - S0 默认读取指针 → 用 sid 定位 overview → append；换任务带 --new-session → 新 sid。
  - 首次生成状态时自动把本地状态文件追加进项目 `.gitignore`。

用法：
  python scripts/overview_path.py --project-root . --topic "M04审查落地"
      → JSON: {session_id, shorthash, path, action: create|append, existed, pointer}

  python scripts/overview_path.py --project-root . --topic "xxx" --new-session
      → 强制开新会话（用户明确换任务时）

  python scripts/overview_path.py --project-root . --topic "xxx" --end-session
      → 结束当前会话（删除指针），下次自动开新的

  python scripts/overview_path.py --project-root . --detect-only
      → 只看当前指针状态，不改文件

文件命名：.conductor/overviews/YYYY-MM-DD/<shorthash>-<slug>.md
  shorthash = session_id 前 8 位 → 同会话文件名前缀相同，天然归组。
  查找按 shorthash 在整棵 overviews 树递归（同一会话可跨天），找到即 append。

退出码：恒 0（定位脚本不判失败）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

POINTER_NAME = ".conductor/session.json"
LEGACY_POINTER = ".conductor-session.json"
OVERVIEWS_DIR = ".conductor/overviews"
LEGACY_OVERVIEWS_DIR = "overviews"
README_NAME = ".conductor/README.md"
README_BODY = """# .conductor/ · conductor 产物目录（分类固定，禁止在其他位置落文件）

| 子目录/文件 | 内容 | 版本库 |
|---|---|---|
| `session.json` | 会话指针 `{"sid":"8位短hash"}` | 忽略 |
| `overviews/YYYY-MM-DD/<hash>-<slug>.md` | 会话主文件（**一个 sid 只允许一个主文件**） | 跟踪 |
| `overviews/.../<任意>.<后缀>.md` | 附属文件，后缀只限：`.details/.review/.review2/.review3/.reviewN/.questions/.debts/.changes` | 跟踪 |
| `contracts/YYYY-MM-DD/<hash>-<slug>.contract.md` | 六段变更契约（同会话 merge 同一文件） | 跟踪 |
| `ledgers/commitment-ledger.json` | 承诺台账（防漏引擎） | 忽略 |
| `ledgers/migration-ledger.json` | 迁移台账（场景 7） | 忽略 |
| `baselines/purity-baseline*.json` | 源码纯净存量基线 | 忽略 |
| `execution-state.json` | 执行图编排游标与证据（plan_run.py 维护） | 忽略 |
| `archive/` | 历史归档（旧 `.overview-archive/` 迁入） | 忽略 |

**纪律**：① 同一 sid 只允许一个主文件，新主题追加为新章节，要分开就 `--new-session`；
② 附属内容（详情/独立 review/问题清单）一律用上表注册后缀命名，或内嵌进主文件章节，禁止再造无后缀新文件；
③ 子代理产出回写主 overview（独立 review 报告内嵌），不单独落盘；
④ 所有路径以 `overview_path.py` 返回值为准，禁止手拼。`--audit` 可随时自查违规。"""
STATE_IGNORES = (
    ".conductor/session.json",
    ".conductor/ledgers/",
    ".conductor/baselines/",
    ".conductor/archive/",
    ".conductor/execution-state.json",
)
DETAIL_SUFFIX = (".review.md", ".review2.md", ".review3.md",
                 ".questions.md", ".debts.md", ".changes.md", ".details.md")
# 附属文件注册后缀（可扩展）：主文件 = <sid>-<slug>.md；附属 = <任意>.<注册后缀>.md
SUFFIX_RE = re.compile(r"\.(review\d*|details|questions|debts|changes)\.md$")


def is_side_doc(name: str) -> bool:
    """是否为注册后缀的附属文件（非主文件）。"""
    return bool(SUFFIX_RE.search(name))


def ensure_ignore(root: Path) -> bool:
    """把 conductor 本地状态文件加入项目 .gitignore，并清掉旧布局的 ignore 行；返回是否发生修改。"""
    gi = root / ".gitignore"
    existing = []
    if gi.is_file():
        try:
            existing = gi.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            existing = []
    legacy = (".conductor-session.json", ".commitment-ledger.json",
              ".migration-ledger.json", ".purity-baseline.json",
              ".purity-baseline*.json")
    kept = [ln for ln in existing if ln.strip() not in legacy]
    known = {ln.strip() for ln in kept}
    missing = [name for name in STATE_IGNORES if name not in known]
    if not missing and kept == existing:
        return False
    lines = kept
    if missing:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("# conductor 本地状态（运行痕迹，不进版本库）")
        lines.extend(missing)
    gi.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def ensure_layout(root: Path) -> None:
    """确保 .conductor/ 存在且带布局说明 README（迁移/半初始化目录也补齐）。"""
    d = root / ".conductor"
    if not d.is_dir():
        d.mkdir(parents=True, exist_ok=True)
    readme = root / README_NAME
    if not readme.is_file():
        readme.write_text(README_BODY, encoding="utf-8")


def slugify(topic: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "-", topic.strip())
    s = re.sub(r"\s+", "-", s)
    return s[:40] or "session"


def load_pointer(root: Path) -> dict | None:
    for name in (POINTER_NAME, LEGACY_POINTER):  # 新布局优先，兼容旧根目录指针
        p = root / name
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        sid = data.get("sid") or data.get("session_id")
        return {"sid": str(sid)[:8]} if sid else None
    return None


def save_pointer(root: Path, sid: str) -> None:
    ensure_layout(root)
    p = root / POINTER_NAME
    payload = {"sid": sid[:8]}
    p.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
                 encoding="utf-8")
    legacy = root / LEGACY_POINTER
    if legacy.is_file():
        legacy.unlink()  # 旧指针迁移：写入新布局后清掉根目录残留
    ensure_ignore(root)


def find_existing(root: Path, shorthash: str) -> Path | None:
    best: Path | None = None
    for base in (OVERVIEWS_DIR, LEGACY_OVERVIEWS_DIR):  # 新布局优先，兼容未迁移的旧目录
        ov = root / base
        if not ov.is_dir():
            continue
        candidates = [
            p for p in ov.rglob(f"{shorthash}-*.md")
            if not is_side_doc(p.name)
        ]
        if candidates:
            m = max(candidates, key=lambda p: p.stat().st_mtime)
            if best is None or m.stat().st_mtime > best.stat().st_mtime:
                best = m
    return best


def audit_overviews(root: Path) -> dict:
    """自查 overviews 树：按 sid 统计主文件，同 sid 多主文件即为违规（附属文件必须用注册后缀）。"""
    mains: dict[str, list[str]] = {}
    sides = 0
    for base in (OVERVIEWS_DIR, LEGACY_OVERVIEWS_DIR):
        ov = root / base
        if not ov.is_dir():
            continue
        for p in ov.rglob("*.md"):
            if is_side_doc(p.name):
                sides += 1
                continue
            sid = p.name[:8]
            # sid = uuid 前 8 位 hex，几乎必含 a-f 字母；纯数字 8 位是旧格式日期前缀（YYYYMMDD），不算
            if re.fullmatch(r"[0-9a-f]{8}", sid) and not re.fullmatch(r"\d{8}", sid):
                mains.setdefault(sid, []).append(str(p.relative_to(root)).replace("\\", "/"))
    violations = {sid: ps for sid, ps in mains.items() if len(ps) > 1}
    return {"main_files": sum(len(ps) for ps in mains.values()),
            "side_files": sides,
            "sessions": len(mains),
            "violations": violations or None}


def main() -> int:
    ap = argparse.ArgumentParser(description="conductor overview 路径定位（会话指针，跨 agent 通用）")
    ap.add_argument("--project-root", default=".", help="项目根路径")
    ap.add_argument("--topic", default="session", help="会话主题（文件名可读部分）")
    ap.add_argument("--new-session", action="store_true", help="强制开新会话（换任务时）")
    ap.add_argument("--end-session", action="store_true", help="结束当前会话（删指针，下次自动开新）")
    ap.add_argument("--detect-only", action="store_true", help="只看指针状态，不改文件")
    ap.add_argument("--audit", action="store_true", help="自查 overviews 树：同 sid 多主文件即违规")
    args = ap.parse_args()

    root = Path(args.project_root).resolve()
    slug = slugify(args.topic)
    ptr = load_pointer(root)

    compact = dict(ensure_ascii=False, separators=(",", ":"))

    if args.detect_only:
        print(json.dumps({"sid": ptr["sid"] if ptr else None}, **compact))
        return 0

    if args.audit:
        print(json.dumps(audit_overviews(root), **compact))
        return 0

    # 结束会话：直接删指针，不写 status 字段
    if args.end_session:
        for name in (POINTER_NAME, LEGACY_POINTER):
            p = root / name
            if p.is_file():
                p.unlink()
        print(json.dumps({"action": "ended", "sid": ptr["sid"] if ptr else None}, **compact))
        return 0

    # 决定会话短 ID
    need_new = args.new_session or ptr is None
    if need_new:
        sid = str(uuid.uuid4())[:8]
        save_pointer(root, sid)
        src = "new-session" if args.new_session else "first-use"
    else:
        sid = ptr["sid"]
        src = "pointer"

    existing = find_existing(root, sid)
    if existing:
        result = {
            "sid": sid, "source": src,
            "path": str(existing.relative_to(root)).replace("\\", "/"),
            "action": "append",
        }
    else:
        date = datetime.now().strftime("%Y-%m-%d")
        result = {
            "sid": sid, "source": src,
            "path": f".conductor/overviews/{date}/{sid}-{slug}.md",
            "action": "create",
        }
    print(json.dumps(result, **compact))
    return 0


if __name__ == "__main__":
    sys.exit(main())
