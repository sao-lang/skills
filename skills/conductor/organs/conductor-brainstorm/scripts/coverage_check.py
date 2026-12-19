#!/usr/bin/env python3
"""需求覆盖矩阵检查：大需求 S2→S3 门禁，防"设计没拷问干净、二次拷问才暴露漏洞"。

背景：AI 在"生成模式"写规格时前沿算不全；用户二次拷问切到"找洞模式"才暴露。
本脚本把"测得全不全"从主观判断变成机器可判的覆盖勾销：每个需求必须走完
  需求原话 → 设计决策（含被否决/进 Open） → FR 编号 → 验收项
四列，任何一格空 = Blocker，禁止进 S3。

用法：
    python coverage_check.py --spec <design-spec.md> [--matrix <coverage-matrix.md>]
    python coverage_check.py --matrix <coverage-matrix.md>   # 只查独立矩阵文件

矩阵格式（md 表格，表头必须含这四列名，顺序不限；列名支持别名）：
    | 需求 | 决策 | FR | 验收 |
    |---|---|---|---|
    | R1 用户原话/摘要 | 采用方案A / 否决(理由) / 进Open(U-1) | FR-2 | §12/AC-1 测试名 |
    | R2 ... | 待定 → Open | — | — |    ← 决策为 Open 时 FR/验收可留空，但必须显式写 Open

判定：
  - 无矩阵 / 缺列 → FAIL（大需求没有覆盖矩阵 = 不可判 = 不放行）
  - 行数 < 需求数（--spec 提供时按 §5 FR + §2 目标反推）→ FAIL
  - 任一数据行"决策"列空 → FAIL（需求未被处理）
  - 决策列既非"采用/否决/Open/范围外"之一又非空 → WARN 不计 FAIL（自由文本，AI 判断）
  - 决策=采用 但 FR 或验收空 → FAIL（决策落地无追溯）
  - FR 出现重复（同一 FR 挂两个需求且决策都采用）→ WARN
退出码：0 = 覆盖齐全；1 = 有 Blocker。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

COLUMNS = {
    "需求": ("需求", "requirement", "req", "输入", "来源"),
    "决策": ("决策", "decision", "设计决策", "处理", "结论"),
    "FR": ("fr", "fr编号", "fr-id", "fr id", "规格", "要求"),
    "验收": ("验收", "acceptance", "ac", "验证", "验收项"),
}
DECIDED = {"采用", "采纳", "adopt", "yes", "是"}
OPEN_MARK = ("open", "待定", "未决", "u-", "进open", "进 open")
SKIP_MARK = ("否决", "拒绝", "reject", "范围外", "out", "不", "否")
PLACEHOLDERS = {"", "—", "-", "-", "n/a", "na", "无", "/", "tbd", "?"}


def parse_table(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """从 md 文件里找第一张含覆盖四列的表格，返回 (表头, 数据行字典列表)。"""
    lines = path.read_text(encoding="utf-8").splitlines()
    header: list[str] | None = None
    col_index: dict[str, int] = {}
    rows: list[dict[str, str]] = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if header is None:
            normalized = [c.lower().replace("**", "").strip() for c in cells]
            idx: dict[str, int] = {}
            for key, aliases in COLUMNS.items():
                for a in aliases:
                    if a in normalized:
                        idx[key] = normalized.index(a)
                        break
            if len(idx) == 4:
                header = cells
                col_index = idx
            continue
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
            continue  # 分隔行
        if len(cells) != len(header):
            continue
        rows.append({k: cells[i].strip() for k, i in col_index.items()})
    return header or [], rows


def blank(v: str) -> bool:
    return v.strip().lower() in PLACEHOLDERS


def classify(decision: str) -> str:
    d = decision.lower()
    if any(m in d for m in OPEN_MARK):
        return "open"
    if any(m in d for m in SKIP_MARK):
        return "skip"
    if any(m in d for m in DECIDED):
        return "adopt"
    return "free"


def count_spec_needs(spec: Path) -> int:
    """粗估需求数：§5 FR/NFR 条数 + §2 成功标准，作为矩阵最小行数参考。"""
    if not spec.is_file():
        return 0
    text = spec.read_text(encoding="utf-8")
    fr = len(re.findall(r"^\s*[-*+]\s*(?:FR|NFR)-\d+", text, re.M))
    goals = len(re.findall(r"^\s*[-*+]\s+", text.split("## §2")[-1].split("## §3")[0], re.M)) if "## §2" in text else 0
    return max(fr, goals)


def main() -> int:
    ap = argparse.ArgumentParser(description="需求覆盖矩阵检查（大需求 S2 门禁）")
    ap.add_argument("--matrix", required=True, help="覆盖矩阵 md 路径")
    ap.add_argument("--spec", default="", help="设计规格 md（用于反推最小需求数）")
    args = ap.parse_args()

    mpath = Path(args.matrix)
    if not mpath.is_file():
        print(f"[coverage] FAIL 覆盖矩阵不存在：{mpath}（大需求必须有覆盖矩阵才准进 S3）")
        return 1

    header, rows = parse_table(mpath)
    problems: list[str] = []
    warns: list[str] = []
    if not header:
        problems.append("未找到含 [需求/决策/FR/验收] 四列的表格")
    if not rows:
        problems.append("矩阵无数据行")

    for i, row in enumerate(rows, 1):
        req, dec, fr, ac = row.get("需求", ""), row.get("决策", ""), row.get("FR", ""), row.get("验收", "")
        if blank(req):
            problems.append(f"行{i} 需求列空")
        if blank(dec):
            problems.append(f"行{i} 需求[{req[:20]}] 决策列空 —— 未被处理")
            continue
        kind = classify(dec)
        if kind == "adopt" and (blank(fr) or blank(ac)):
            missing = []
            if blank(fr):
                missing.append("FR")
            if blank(ac):
                missing.append("验收")
            problems.append(f"行{i} 需求[{req[:20]}] 决策=采用 但缺 {missing}")
        if kind == "free":
            warns.append(f"行{i} 决策值[{dec[:20]}]非标准分类(采用/否决/Open/范围外)，需人工确认")

    if args.spec:
        need = count_spec_needs(Path(args.spec))
        if need and len(rows) < need:
            problems.append(f"矩阵行数 {len(rows)} < 规格需求数 {need} —— 有需求未进矩阵")

    seen_fr: dict[str, int] = {}
    for row in rows:
        fr = row.get("FR", "").strip()
        if fr and not blank(fr) and classify(row.get("决策", "")) == "adopt":
            seen_fr[fr] = seen_fr.get(fr, 0) + 1
    for fr, n in seen_fr.items():
        if n > 1:
            warns.append(f"FR[{fr}] 被 {n} 条采用需求引用，核对是否重复归因")

    if problems:
        print(f"[coverage] FAIL Blocker={len(problems)}: " + "; ".join(problems))
        for w in warns:
            print(f"  WARN {w}")
        return 1

    print(f"[coverage] PASS 覆盖矩阵 {len(rows)} 行，需求→决策→FR→验收 全勾销"
          + (f"；WARN={len(warns)}" if warns else ""))
    for w in warns:
        print(f"  WARN {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
