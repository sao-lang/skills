#!/usr/bin/env python3
"""把 conductor 单技能包统一安装/更新到 WorkBuddy 全局 skills 目录（conductor-sync 内部器官）。

背景：Windows 无符号链接权限，全局安装采用复制，两份独立。
项目 skills/ 是唯一真相源；改完跑本脚本同步到 ~/.workbuddy/skills/。

单技能布局：11 个器官已收进 conductor/organs/conductor-*/ORGAN.md，
全局只应出现 conductor/ 一个目录；旧的 conductor-* 平级目录需要清理。

用法：
    python scripts/sync-global.py                  # 只同步 conductor（默认）
    python scripts/sync-global.py --dry-run        # 只列差异，不复制
    python scripts/sync-global.py --prune-legacy   # 把旧平级 conductor-* 移到 ~/.workbuddy/ 备份
    python scripts/sync-global.py --all            # 同步仓库根下全部 skill 目录
"""
from __future__ import annotations

import argparse
import filecmp
import shutil
import sys
import time
from pathlib import Path

SKILLS_BASE = Path(__file__).resolve().parents[4]       # .../skills（脚本在 conductor/organs/conductor-sync/scripts）
GLOBAL_BASE = Path.home() / ".workbuddy" / "skills"
LEGACY_PREFIX = ("conductor-",)
LEGACY_BACKUP_ROOT = Path.home() / ".workbuddy"


def rel_files(root: Path) -> list[Path]:
    return sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file())


def sync_tree(src_root: Path, dst_root: Path, dry_run: bool) -> tuple[int, int]:
    """同步一棵 skill 树，返回 (同步文件数, 全局多余文件数)。"""
    to_copy: list[Path] = []
    for rel in rel_files(src_root):
        src, dst = src_root / rel, dst_root / rel
        if not dst.exists() or not filecmp.cmp(src, dst, shallow=False):
            to_copy.append(rel)

    stale: list[Path] = []
    if dst_root.is_dir():
        for rel in rel_files(dst_root):
            if not (src_root / rel).exists():
                stale.append(rel)

    print(f"[sync] {src_root.name} → {dst_root}")
    for rel in to_copy:
        print(f"  同步：{rel}")
    for rel in stale:
        print(f"  全局多余（源已删，需手动确认）：{rel}")

    if not dry_run:
        for rel in to_copy:
            src, dst = src_root / rel, dst_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    return len(to_copy), len(stale)


def legacy_dirs() -> list[Path]:
    if not GLOBAL_BASE.is_dir():
        return []
    return sorted(
        p for p in GLOBAL_BASE.iterdir()
        if p.is_dir() and p.name.startswith(LEGACY_PREFIX)
    )


def prune_legacy(dry_run: bool) -> int:
    old = legacy_dirs()
    if not old:
        print("[sync] 无旧平级 conductor-* 目录。")
        return 0
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = LEGACY_BACKUP_ROOT / f".conductor-legacy-skills-backup-{stamp}"
    print(f"[sync] 旧平级器官目录 → 备份 {backup}")
    for p in old:
        print(f"  移出：{p.name}")
        if not dry_run:
            backup.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(backup / p.name))
    return len(old)


def read_version(root: Path) -> str:
    v = root / "VERSION"
    return v.read_text(encoding="utf-8").strip() if v.exists() else "未知"


def main() -> int:
    ap = argparse.ArgumentParser(description="conductor 单技能包安装/更新到全局目录")
    ap.add_argument("--check", action="store_true",
                    help="只检测全局与源的项目版本漂移，不复制/不移动；有漂移退出 1")
    ap.add_argument("--dry-run", action="store_true", help="只列差异，不复制/不移动")
    ap.add_argument("--prune-legacy", action="store_true",
                    help="把旧的全局平级 conductor-* 目录移到 ~/.workbuddy/ 备份（仍可恢复）")
    ap.add_argument("--all", action="store_true",
                    help="同步仓库根下全部 skill 目录（默认只同步 conductor）")
    args = ap.parse_args()

    if not SKILLS_BASE.is_dir():
        print(f"[sync] 源目录不存在：{SKILLS_BASE}", file=sys.stderr)
        return 1

    if args.all:
        targets = [(p, GLOBAL_BASE / p.name) for p in sorted(SKILLS_BASE.iterdir())
                   if p.is_dir() and not p.name.startswith(".")]
    else:
        targets = [(SKILLS_BASE / "conductor", GLOBAL_BASE / "conductor")]

    total = stale_total = 0
    drifted = False
    for src, dst in targets:
        if args.check:
            diff = sum(1 for rel in rel_files(src)
                       if not (dst / rel).exists() or not filecmp.cmp(src / rel, dst / rel, shallow=False))
            stale_n = sum(1 for rel in rel_files(dst) if not (src / rel).exists())
            v_src, v_dst = read_version(src), read_version(dst)
            state = "最新" if diff == 0 and stale_n == 0 and v_src == v_dst else "有漂移"
            drifted = drifted or state != "最新"
            print(f"[check] {src.name}: 源 v{v_src} / 全局 v{v_dst} → {state}"
                  f"（待更新 {diff} 文件，全局多余 {stale_n}）")
            total += diff
            stale_total += stale_n
            continue
        copied, stale = sync_tree(src, dst, args.dry_run)
        total += copied
        stale_total += stale
        print(f"[sync] {src.name} 当前版本 v{read_version(src)}")

    if args.prune_legacy:
        n = prune_legacy(args.dry_run)
        print(f"[sync] 已处理 {n} 个旧平级器官目录（备份可恢复）。")
    else:
        old = legacy_dirs()
        if old:
            print(f"[sync] 注意：全局仍有 {len(old)} 个旧平级 conductor-* 目录，"
                  "WorkBuddy 会把它们注册为独立 skill；加 --prune-legacy 清理。")

    if args.check:
        print(f"[check] {'全局落后于源，建议升级（去掉 --check 重新运行即同步）' if drifted else '全局与源一致'}")
        return 1 if drifted else 0
    if args.dry_run:
        print(f"[sync] dry-run：将同步 {total} 个文件；未实际复制/移动。")
    else:
        print(f"[sync] 完成，同步 {total} 个文件。")
    if stale_total:
        print(f"[sync] 注意：全局有 {stale_total} 个源已删除的文件，需手动确认后删除。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
