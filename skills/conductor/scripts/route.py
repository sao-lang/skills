#!/usr/bin/env python3
"""路由卡编译器：把 S1 的场景/路径/档位判定与裁剪规则编码成脚本，
AI 只需喂结构化信号，拿回一张 <1.5k 字符的路由卡，不必再读 47.5k 的
planning-core + cost-tiers + organ-registry + scenarios 契约表。

两种模式：
  判定模式（默认）：喂语义三问答案 + 客观信号 → 脚本查表判场景/路径/档位 + 裁剪
  覆盖模式 --scene N：用户点名场景（最高优先）→ 只做路径/档位 + 裁剪

规则来源（脚本是这些表的机器化副本，改规则要同步改脚本 + 源文档）：
  organs/conductor-plan/references/router/planning-core.md  §2.1/§2.2/§2.3
  references/01-routing/cost-tiers.md                       §一/§二/§三
  references/01-routing/organ-registry.md                   器官链
  references/01-routing/scenarios.md                        I/O 契约表

SDD 例外：本表只服务默认（generic）流程。命中 SDD 信号（项目有 .specify/ 或
用户点名 SDD/spec-kit）时，L2 第 0 步改走 organs/conductor-sdd/ORGAN.md 五阶段，
不跑本脚本出 generic 路由卡。

退出码：0=出卡成功；2=需澄清（低置信，降级只读，不硬跑改码）；1=参数错误。
"""
from __future__ import annotations

import argparse
import json
import sys

# ---------------------------------------------------------------- 规则表

# scene -> (名称, 路径, 基础器官链)
# 来源：planning-core §2.2 路径表 + conductor/SKILL.md 十五场景表
SCENES: dict[int, tuple[str, str, list[str]]] = {
    1:  ("项目初始化", "code",     ["plan", "brainstorm", "impact", "subagent", "ledger", "tdd", "git", "review", "memory"]),
    2:  ("架构设计",   "doc",      ["plan", "brainstorm"]),
    3:  ("补充设计",   "doc",      ["plan", "brainstorm"]),
    4:  ("项目开发",   "code",     ["plan", "brainstorm", "impact", "subagent", "tdd", "git", "ledger", "review", "memory"]),
    5:  ("项目迭代",   "code",     ["plan", "brainstorm", "impact", "subagent", "tdd", "git", "ledger", "review", "memory"]),
    6:  ("设计驱动重构", "code",    ["plan", "brainstorm", "impact", "subagent", "tdd", "git", "ledger", "review", "memory"]),
    7:  ("项目重构",   "code",     ["plan", "ledger", "brainstorm", "impact", "tdd", "git", "review", "memory"]),
    8:  ("解 bug",     "code",     ["plan", "debug", "brainstorm", "tdd", "git", "review", "memory"]),
    9:  ("拷问设计",   "readonly", ["plan", "brainstorm", "memory"]),
    10: ("代码库理解", "readonly", ["plan", "impact", "memory"]),
    11: ("文档同步",   "doc",      ["plan", "brainstorm", "memory"]),
    12: ("门禁验收",   "verify",   ["plan", "review", "ledger"]),
    13: ("测试补课",   "verify",   ["plan", "tdd", "review", "memory"]),
    14: ("文档清理",   "cleanup",  ["plan", "memory"]),
    15: ("代码考古/审计", "readonly", ["plan", "review", "memory"]),
}

# 语义三问 → 场景（planning-core §2.1 意图锚点表 + §2 三问）
# (outcome, object) -> scene；object 缺省时用 outcome 的兜底场景
OUTCOME_OBJECT: dict[tuple[str, str], int] = {
    ("readonly", "design"): 9,
    ("readonly", "code-structure"): 10,
    ("readonly", "fault"): 8,
    ("readonly", "delivery"): 12,
    ("readonly", "test"): 13,
    ("readonly", "resource"): 14,
    ("code", "feature"): 4,
    ("code", "fault"): 8,
    ("code", "design"): 6,
    ("code", "code-structure"): 7,
    ("code", "doc"): 11,
    ("code", "test"): 13,
    ("doc", "design"): 2,
    ("doc", "doc"): 3,
    ("verify", "delivery"): 12,
    ("verify", "test"): 13,
    ("cleanup", "resource"): 14,
    ("cleanup", "doc"): 14,
}
OUTCOME_DEFAULT = {
    "readonly": 9, "code": 4, "doc": 3, "verify": 12, "cleanup": 14,
}

# 档位禁用 lite 的场景（cost-tiers §一）
NO_LITE_SCENES = {1, 2, 6, 7, 12}

# 条件器官：默认跑 / 跳过条件 / 必跑条件（cost-tiers §三 + SKILL 场景表）
CONDITIONAL = {
    "impact": {
        "skip": "单文件单符号、无跨模块引用信号",
        "must_flags": {"cross_module", "cross_contract", "public_interface", "migration", "full_tier"},
    },
    "subagent": {
        "skip": "未命中≥2独立任务信号（parallel_tasks/explicit_contract_handoff）",
        "must_flags": {"parallel_tasks", "explicit_contract_handoff"},
    },
    "git": {
        "skip": "用户明确先不提交",
        "must_flags": set(),  # 改码 GREEN 后默认跑，除非 no_commit
    },
    "ledger": {
        "skip": "规格里无多项承诺、无 finding、无模块清单",
        "must_flags": {"implicit_list", "multi_source_list", "migration"},
    },
}

# 门禁清单（SKILL.md 硬门禁，按路径/档位裁剪）
GATES_CODE = [
    "规格未确认不动手",
    "无失败测试不算实现",
    "verify.py 证据(命令+退出码)",
    "source_purity --strict rc=0",
    "review_gate Blocker=0",
]
GATES_READONLY = ["结论带证据(文件:行号)", "只读不改码", "写 overview 结论"]
GATES_DOC = ["签名核对无偏差", "文档同步或声明无影响", "写 overview 结论"]
GATES_VERIFY = ["verify.py 证据(命令+退出码)", "门禁报告无 Blocker"]
GATES_FULL = ["覆盖矩阵 coverage_check rc=0", "commitment_ledger check --strict rc=0"]

GATES_BY_PATH = {
    "code": GATES_CODE, "readonly": GATES_READONLY, "cleanup": GATES_READONLY,
    "doc": GATES_DOC, "verify": GATES_VERIFY,
}

# ---------------------------------------------------------------- 判定


def decide_scene(outcome: str, object_: str, explicit: int | None, confidence: float) -> tuple[int | None, str]:
    if explicit is not None:
        return explicit, "用户显式点名场景（最高优先）"
    if confidence < 0.5:
        return None, "置信度<0.5，按失败降级只读，禁止猜改码场景"
    scene = OUTCOME_OBJECT.get((outcome, object_)) or OUTCOME_DEFAULT.get(outcome)
    if scene is None:
        return None, f"产出物={outcome}/对象={object_} 无法映射，需澄清"
    reason = f"语义三问：产出物={outcome} → 路径={SCENES[scene][1]}；对象={object_} → 场景{scene}"
    return scene, reason


def decide_tier(scene: int, flags: set[str], scale: str, confidence: float, fr: int) -> tuple[str, str]:
    # full：任一 high 条件命中（从严）
    high_flags = {"cross_module", "cross_contract", "migration", "architecture",
                  "multi_source_list", "real_env_new", "design_decision",
                  "user_thorough", "public_interface"}
    hit = sorted(flags & high_flags)
    if hit or scale == "cross-module" or fr >= 8 or "multi_scene" in flags or confidence < 0.8:
        why = "命中 high: " + (",".join(hit) or f"scale={scale}") if (hit or scale == "cross-module") \
              else ("FR>=8/多场景" if (fr >= 8 or "multi_scene" in flags) else "置信度<0.8有假设")
        return "full", why
    # 禁止 lite
    if scene in NO_LITE_SCENES:
        return "standard", f"场景{scene}禁止 lite"
    # lite：全条件满足
    lite_ok = (scale == "single-small" and confidence >= 0.8
               and not (flags & {"implicit_list", "real_env_new", "design_decision",
                                 "cross_contract", "cross_module"}))
    if lite_ok:
        return "lite", "单文件≤30行/无跨模块契约/无隐含清单/本地可验证/置信≥0.8"
    return "standard", "默认档（未命中 full，不全满足 lite）"


def build_route(scene: int, tier: str, path: str, flags: set[str], scale: str,
                confidence: float, fr: int, no_commit: bool) -> dict:
    _, _, chain = SCENES[scene]
    organs = list(chain)
    skipped: list[dict] = []

    # 条件器官裁剪
    for organ, rule in CONDITIONAL.items():
        if organ not in organs:
            continue
        must = rule["must_flags"]
        # git：改码 GREEN 后默认跑（除非用户先不提交），其他条件器官需命中信号才保
        keep = True if organ == "git" else (bool(flags & must) or (tier == "full" and organ == "impact"))
        if organ == "git" and no_commit:
            keep = False
        if organ == "subagent" and "user_fast" in flags:
            keep = False
        if not keep:
            organs.remove(organ)
            why = rule["skip"]
            if organ == "git" and no_commit:
                why = "用户明确先不提交"
            skipped.append({"step": organ, "why": why})

    # 档位裁剪（cost-tiers §二）
    if tier == "lite":
        if "brainstorm" in organs:
            # lite 保留一句话规格，但砍规格固化（契约）
            pass
        if "memory" in organs:
            skipped.append({"step": "memory.learn", "why": "lite 跳沉淀回写"})
        if "ledger" in organs:
            organs.remove("ledger")
            skipped.append({"step": "ledger", "why": "lite 且无隐含清单"})
        if "review" in organs:
            skipped.append({"step": "review.subagent", "why": "lite 走 review_gate --lite 轻量复核"})
    # 大需求覆盖矩阵门禁
    coverage = fr >= 8 or "multi_module" in flags or "multi_scene" in flags \
        or "public_contract" in flags or "complete_system" in flags

    # 脚本清单（按路径决定，只读/清理不跑测试类脚本）
    scripts = ["overview_path"]
    if path == "code":
        scripts += ["verify", "source_purity",
                    "review_gate --lite" if tier == "lite" else "review_gate"]
        if "impact" in organs:
            scripts.insert(1, "impact_analysis")
        if "ledger" in organs:
            scripts.append("commitment_ledger")
        if tier in ("standard", "full"):
            scripts.append("contract_check")
    elif path == "verify":
        scripts += ["verify"]
        if "review" in organs:
            scripts.append("review_gate")
    if coverage:
        scripts.append("coverage_check")

    gates = list(GATES_BY_PATH.get(path, GATES_CODE))
    if tier == "full" or "ledger" in organs:
        gates += [g for g in GATES_FULL if g not in gates]
    if coverage:
        gates.append("覆盖矩阵全勾销才进 S3")

    return {
        "scene": scene, "scene_name": SCENES[scene][0], "path": path,
        "tier": tier, "confidence": confidence,
        "organs": organs, "skipped": skipped,
        "scripts": scripts, "gates": gates,
        "coverage_matrix": coverage,
        "next": "S0" if path in ("code", "doc", "verify") else "只读分析→写 overview→结束",
        "readonly": path in ("readonly", "cleanup"),
    }


def explain(card: dict, tier_why: str, scene_why: str, coverage: bool) -> str:
    lines = [
        f"场景 {card['scene']}：{card['scene_name']}｜路径 {card['path']}｜档位 {card['tier']}｜置信 {card['confidence']}",
        f"判据：{scene_why}；档位：{tier_why}",
        "器官链：" + " → ".join(card["organs"]),
        "省掉：" + ("；".join(f"{s['step']}({s['why']})" for s in card["skipped"]) or "无"),
        "脚本：" + "、".join(card["scripts"]),
        "门禁：" + "｜".join(card["gates"]),
        f"覆盖矩阵：{'必建（大需求门禁）' if coverage else '不需要'}",
        f"下一站：{card['next']}",
    ]
    if card.get("readonly"):
        lines.append("本轮禁止：任何改码（只读/清理路径）")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="S1 路由卡编译器（规则机器化，省 47.5k 文档读取）")
    ap.add_argument("--outcome", choices=["readonly", "code", "doc", "verify", "cleanup"],
                    default="readonly", help="语义三问①：要什么产出物")
    ap.add_argument("--object", dest="object_", default="",
                    choices=["", "design", "code-structure", "feature", "fault", "doc",
                             "test", "delivery", "resource"], help="语义三问②：作用在什么对象")
    ap.add_argument("--scene", type=int, help="覆盖模式：用户点名的场景号(1-15)")
    ap.add_argument("--confidence", type=float, default=0.9, help="置信度 0.0~1.0")
    ap.add_argument("--scale", choices=["single-small", "single-large", "multi-file", "cross-module"],
                    default="single-small", help="改动规模")
    ap.add_argument("--fr", type=int, default=0, help="功能需求条数（≥8 触发覆盖矩阵/full）")
    ap.add_argument("--flags", default="", help="逗号分隔信号：cross_module,cross_contract,public_interface,"
                    "migration,architecture,multi_source_list,real_env_new,design_decision,user_thorough,"
                    "user_fast,implicit_list,parallel_tasks,explicit_contract_handoff,multi_module,"
                    "multi_scene,complete_system")
    ap.add_argument("--no-commit", action="store_true", help="用户明确先不提交")
    ap.add_argument("--explain", action="store_true", help="输出人类可读路由卡（可直接贴进 S1 声明）")
    args = ap.parse_args()

    flags = {f.strip() for f in args.flags.split(",") if f.strip()}
    scene, scene_why = decide_scene(args.outcome, args.object_, args.scene, args.confidence)
    if scene is None:
        card = {"action": "clarify", "reason": scene_why,
                "fallback": "场景9/10 只读（危害最小），绝不猜改码场景硬跑",
                "hint": "补 --scene N 或提高 --confidence；置信<0.5 给 2-3 候选让用户选"}
        print(json.dumps(card, ensure_ascii=False, indent=2))
        return 2
    if scene not in SCENES:
        print(json.dumps({"error": f"场景号 {scene} 无效（1-15）"}, ensure_ascii=False), file=sys.stderr)
        return 1

    tier, tier_why = decide_tier(scene, flags, args.scale, args.confidence, args.fr)
    _, path, _ = SCENES[scene]
    card = build_route(scene, tier, path, flags, args.scale, args.confidence, args.fr, args.no_commit)
    card["_why"] = {"scene": scene_why, "tier": tier_why}

    if args.explain:
        print(explain(card, tier_why, scene_why, card["coverage_matrix"]))
    else:
        card["card_chars"] = len(json.dumps(card, ensure_ascii=False, separators=(",", ":")))
        print(json.dumps(card, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
