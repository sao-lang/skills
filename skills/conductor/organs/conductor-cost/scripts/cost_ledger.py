#!/usr/bin/env python3
"""成本台账：记录一次 conductor 任务的资源消耗，收尾结算并与档位预算对比。

定位：conductor 的成本大头在"读的文档体积 + 子代理派发 + 工具调用次数"。
AI 执行中每次"读文档/写产物/派子代理"顺手 log 一条；收尾 report 出账单。
token 为估算值（混合文本近似 chars/3，中文偏高、代码偏低），只用于相对比较与预算判断。

用法：
  python cost_ledger.py init  --sid <8位短hash> --tier lite|standard|full [--budget <tokens>]
  python cost_ledger.py log   --sid <sid> [--stage S3] [--doc <path>] [--chars <N>] [--tool <名>] [--subagents <N>] [--note <一句话>]
  python cost_ledger.py report --sid <sid>            # 出账单 + 预算对比；超预算退出 1
  python cost_ledger.py close --sid <sid>             # 结算：账单摘要行（贴 overview 收尾）

存储：.conductor/costs/<sid>.json（追加式）。
退出码：0=正常；1=超预算；2=无台账/参数错。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_BUDGETS = {"lite": 15000, "standard": 60000, "full": 150000}
CHARS_PER_TOKEN = 3  # 混合中英文本粗估


def costs_dir(root: Path) -> Path:
    d = root / ".conductor" / "costs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ledger_path(root: Path, sid: str) -> Path:
    return costs_dir(root) / f"{sid}.json"


def load(root: Path, sid: str) -> dict:
    p = ledger_path(root, sid)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    print(f"[cost_ledger] 无台账: {p}（先 init）")
    sys.exit(2)


def save(root: Path, sid: str, data: dict) -> None:
    ledger_path(root, sid).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def est_tokens_entry(e: dict) -> int:
    chars = e.get("chars", 0)
    if e.get("doc") and not chars:
        p = Path(e["doc"])
        if p.exists():
            try:
                chars = len(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                chars = 0
    return (chars + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN + e.get("subagents", 0) * 3000


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--sid", required=True)
    p_init.add_argument("--tier", default="standard", choices=["lite", "standard", "full"])
    p_init.add_argument("--budget", type=int, default=0, help="覆盖默认预算（token 估算值）")

    p_log = sub.add_parser("log")
    p_log.add_argument("--sid", required=True)
    p_log.add_argument("--stage", default="", help="阶段标记：S0..S5 / subagent")
    p_log.add_argument("--doc", default="", help="本次读的文档/文件（按字符数估 token）")
    p_log.add_argument("--chars", type=int, default=0, help="或直接给字符数（含产出）")
    p_log.add_argument("--tool", default="", help="执行的脚本/命令名（只计数）")
    p_log.add_argument("--subagents", type=int, default=0, help="本次派发的子代理数（每个按 3k token 粗估）")
    p_log.add_argument("--note", default="")

    p_rep = sub.add_parser("report")
    p_rep.add_argument("--sid", required=True)

    p_close = sub.add_parser("close")
    p_close.add_argument("--sid", required=True)

    args = ap.parse_args()
    root = Path(".").resolve()

    if args.cmd == "init":
        budget = args.budget or DEFAULT_BUDGETS[args.tier]
        data = {"sid": args.sid, "tier": args.tier, "budget": budget,
                "started": datetime.now(timezone.utc).isoformat(timespec="seconds"), "events": []}
        save(root, args.sid, data)
        print(f"[cost_ledger] init tier={args.tier} budget≈{budget} tokens → {ledger_path(root, args.sid).name}")
        return 0

    data = load(root, args.sid)

    if args.cmd == "log":
        e = {"stage": args.stage, "doc": args.doc, "chars": args.chars,
             "tool": args.tool, "subagents": args.subagents, "note": args.note,
             "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        e["est_tokens"] = est_tokens_entry(e)
        data["events"].append(e)
        save(root, args.sid, data)
        print(f"[cost_ledger] +{e['est_tokens']}≈tokens 累计 {sum(x['est_tokens'] for x in data['events'])}/{data['budget']}")
        return 0

    # report / close：结算
    events = data["events"]
    stages: dict[str, dict] = {}
    for e in events:
        s = stages.setdefault(e["stage"] or "unknown", {"tokens": 0, "tools": 0, "subagents": 0, "docs": 0})
        s["tokens"] += e["est_tokens"]
        s["tools"] += 1 if e["tool"] else 0
        s["subagents"] += e["subagents"]
        s["docs"] += 1 if e["doc"] else 0
    total = sum(s["tokens"] for s in stages.values())
    over = total > data["budget"]
    lines = [f"[cost_ledger] sid={data['sid']} tier={data['tier']} 预算≈{data['budget']} tokens"]
    for s in sorted(stages):
        d = stages[s]
        lines.append(f"  {s}: ≈{d['tokens']} tokens（读{d['docs']}份/工具{d['tools']}次/子代理{d['subagents']}）")
    lines.append(f"  合计 ≈{total} tokens  {'⚠️ 超预算 ' + str(total - data['budget']) if over else '预算内 ✅'}")
    lines.append(f"  大头提示：{max(stages.items(), key=lambda kv: kv[1]['tokens'])[0] if stages else '-'} 占比最高，收尾前可省的项见 cost-tiers.md 裁剪表")
    print("\n".join(lines))
    if args.cmd == "close":
        data["closed"] = True
        data["total_est_tokens"] = total
        data["over_budget"] = over
        save(root, args.sid, data)
        print(f"[cost_ledger] overview 收尾行：成本 ≈{total}/{data['budget']} tokens（{data['tier']} 档{'，超预算' if over else ''}）")
    return 1 if (over and args.cmd == "report") else 0


if __name__ == "__main__":
    sys.exit(main())
