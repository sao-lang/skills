#!/usr/bin/env python3
"""执行图编排器：把静态执行图变成受控执行的路线。

子命令：
  init    --plan <json> [--state <json>]      初始化执行状态（图 hash 绑定）
  next    [--state] [--plan]                  返回当前该走哪个节点（只沿 active_path）
  start   <node> [--state] [--evidence]        标记节点 running（校验 cursor）
  done    <node> --evidence <文本> [--state]   标记节点 done（无证据拒绝）
  fail    <node> --reason <文本> [--state]     按 on_fail 路由失败
  status  [--state]                           查看状态概览
  paths   --plan <json> [--inject]            遍历图生成全路径枚举（可写回图）
  expand  --plan <json> --templates <md> [--inject] [--all]
                                              按 atomic-actions.md 模板展开 skill 节点
  scaffold --outline <json>|--inline <json> --plan <json> [--init]
                                              从极简大纲生成合法执行图（自动展开 skill 节点、
                                              枚举路线、plan_validate 校验、可选 init 状态）
  verify-cards [--cards <json>]               校验 action-cards.json 的文档切片行号有效

next 输出 action_card（当前节点要读的文档切片 file:lines），AI 只读切片不读整份器官文档。
状态默认落 .conductor/execution-state.json（本地状态，gitignore 由 overview_path 管理）。
退出码：0=成功；1=违规/阻断（如跳步、无证据、超预算、图被改）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_STATE = ".conductor/execution-state.json"
FORWARD_EDGES = {"seq", "cond", "parallel"}
# 动作卡映射：相对本脚本 → organs/conductor-plan/references/action-cards.json
CARDS_PATH = Path(__file__).resolve().parents[1] / "references" / "action-cards.json"
# action-cards.json 的 base 是 organs/；本脚本位于 organs/conductor-plan/scripts/
ORGS_ROOT = Path(__file__).resolve().parents[2]
# scaffold 用：原子动作模板库与校验器（与 references/action-cards.json 同目录约定）
TEMPLATES_PATH = Path(__file__).resolve().parents[1] / "references" / "atomic-actions.md"
VALIDATE_SCRIPT = Path(__file__).resolve().parent / "plan_validate.py"


def load_cards(path: Path = CARDS_PATH) -> dict:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("cards", {})
    except (json.JSONDecodeError, OSError):
        return {}


def action_card_for(node: dict, cards: dict) -> dict | None:
    """按 route_ref 查动作卡；查不到返回 None（next 仍输出节点基本信息）。"""
    ref = node.get("route_ref", "")
    if not ref or ref not in cards:
        return None
    entry = cards[ref]
    slices = []
    for s in entry.get("read", []):
        resolved = ORGS_ROOT / s["file"]
        slices.append({"file": s["file"], "lines": s["lines"],
                       "why": s.get("why", ""), "exists": resolved.is_file()})
    return {"ref": ref, "brief": entry.get("brief", ""), "read": slices}


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def fail(msg: str) -> int:
    print(f"[plan_run] FAIL {msg}", file=sys.stderr)
    return 1


def load_json(path: str | Path) -> dict:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(str(p))
    return json.loads(p.read_text(encoding="utf-8"))


def dump_json(path: str | Path, data: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def plan_hash(plan_path: str | Path) -> str:
    raw = Path(plan_path).read_bytes()
    try:
        data = json.loads(raw)
        raw = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    except json.JSONDecodeError:
        pass
    return hashlib.sha256(raw).hexdigest()[:8]


# ---------- paths：遍历图枚举全部路线 ----------

def _edges_by(plan: dict) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    out: dict[str, list[dict]] = {}
    inc: dict[str, list[dict]] = {}
    for e in plan.get("edges", []):
        out.setdefault(e.get("from", ""), []).append(e)
        inc.setdefault(e.get("to", ""), []).append(e)
    return out, inc


def enumerate_paths(plan: dict) -> list[dict]:
    """从入口 DFS 到终点，忽略回边（loop_back/retry 不构成新路线）。

    每个 branch 的多条 cond 出边产生多条 path；loop/retry 在同一条 path 里
    只出现一次（执行轮次由 plan_run 的 rounds 计数）。
    """
    nodes = {n.get("id"): n for n in plan.get("nodes", []) if isinstance(n, dict)}
    out, inc = _edges_by(plan)
    entries = [nid for nid in nodes if not inc.get(nid)]
    if not entries and nodes:
        entries = [next(iter(nodes))]
    paths: list[dict] = []

    def walk(cur: str, steps: list[str], seen: set[str], conds: list[str]) -> None:
        if cur in seen:  # 防御：正向边意外成环
            return
        steps = steps + [cur]
        seen = seen | {cur}
        node = nodes.get(cur, {})
        nxt = [e for e in out.get(cur, []) if e.get("type") in FORWARD_EDGES]
        if not nxt:
            paths.append({
                "id": f"P{len(paths) + 1}",
                "label": " / ".join(str(nodes.get(s, {}).get("label", s))[:24] for s in steps[:4]),
                "guard": " 且 ".join(conds) if conds else "默认路线（无分支条件）",
                "steps": steps,
                "terminal": cur,
                "is_happy": not any(nodes.get(s, {}).get("kind") == "branch" for s in steps),
            })
            return
        for e in nxt:
            cond = str(e.get("label") or e.get("guard") or "").strip()
            next_conds = conds + [f"{nodes.get(cur, {}).get('label', cur)}: {cond}"] if cond else conds
            walk(e.get("to", ""), steps, seen, next_conds)

    for entry in entries:
        walk(entry, [], set(), [])
    return paths


# ---------- expand：按模板展开 skill 节点 ----------

def parse_templates(md_path: str | Path) -> dict[str, dict]:
    """解析 atomic-actions.md：### <id> 后紧跟的 JSON 块即模板。"""
    text = Path(md_path).read_text(encoding="utf-8")
    pattern = re.compile(r"^###\s+([\w\-/]+)\s*\n\s*```json\s*\n(.*?)\n\s*```", re.M | re.S)
    templates: dict[str, dict] = {}
    for m in pattern.finditer(text):
        try:
            templates[m.group(1)] = json.loads(m.group(2))
        except json.JSONDecodeError as e:
            print(f"[plan_run] WARN 模板 {m.group(1)} JSON 解析失败：{e}", file=sys.stderr)
    return templates


def _lookup(templates: dict[str, dict], route_ref: str) -> dict | None:
    if not route_ref:
        return None
    if route_ref in templates:
        return templates[route_ref]
    short = route_ref.split("/")[-1]
    for key, val in templates.items():
        if key.split("/")[-1] == short:
            return val
    return None


def _slug(route_ref: str) -> str:
    return re.sub(r"[^0-9A-Za-z_-]", "-", route_ref.split("/")[-1])


def expand_plan(plan: dict, templates: dict[str, dict], only: str | None = None) -> dict:
    """把 skill 粗节点替换成模板的原子动作子节点；幂等。"""
    nodes = plan.get("nodes", [])
    edges = plan.get("edges", [])
    targets = [n for n in nodes
               if isinstance(n, dict) and n.get("kind") == "skill"
               and not n.get("expanded") and (only is None or n.get("id") == only)]
    if not targets:
        return plan

    new_nodes: list[dict] = []
    new_edges: list[dict] = []
    replacements: dict[str, list[str]] = {}
    node_by_id = {n.get("id"): n for n in nodes if isinstance(n, dict)}

    for skill in targets:
        sid = skill.get("id", "")
        tpl = _lookup(templates, skill.get("route_ref", ""))
        if tpl is None:
            print(f"[plan_run] WARN {sid} 的 route_ref={skill.get('route_ref')} 无模板，保持原样", file=sys.stderr)
            new_nodes.append(skill)
            continue
        children: list[dict] = []
        child_ids: list[str] = []
        for tpl_id in ([skill["route_ref"]] if skill["route_ref"] in templates
                       else [k for k in templates if k.split("/")[-1] == skill["route_ref"].split("/")[-1]]):
            t = templates[tpl_id]
            cid = f"{sid}-{_slug(tpl_id)}"
            child = dict(t)
            child.update({
                "id": cid,
                "label": f"{skill.get('label', sid)} · {tpl_id.split('/')[-1]}",
                "serves_task": child.get("serves_task") or skill.get("serves_task") or sid,
                "ref": skill.get("ref", ""),
                "route_ref": tpl_id,
                "expanded_from": sid,
            })
            children.append(child)
            child_ids.append(cid)
        if not child_ids:
            new_nodes.append(skill)
            continue

        replacements[sid] = child_ids
        new_nodes.extend(children)
        for a, b in zip(child_ids, child_ids[1:]):
            new_edges.append({"from": a, "to": b, "type": "seq", "label": "模板内顺序"})
        skill["expanded"] = True
        skill["kind"] = "subplan"

    for n in nodes:
        if n.get("id") not in replacements:
            new_nodes.append(n)

    for e in edges:
        src, dst = e.get("from"), e.get("to")
        new_e = dict(e)
        if src in replacements:
            new_e["from"] = replacements[src][-1]
        if dst in replacements:
            new_e["to"] = replacements[dst][0]
        new_edges.append(new_e)

    plan = dict(plan)
    plan["nodes"] = new_nodes
    plan["edges"] = new_edges
    if plan.get("paths"):
        for p in plan["paths"]:
            steps: list[str] = []
            for s in p.get("steps", []):
                steps.extend(replacements.get(s, [s]))
            p["steps"] = steps
            if p.get("terminal") in replacements:
                p["terminal"] = replacements[p["terminal"]][-1]
    plan.setdefault("meta", {})["expanded"] = True
    return plan


# ---------- 状态机 ----------

def _state_context(state_path: str, plan_path: str | None):
    st = load_json(state_path)
    pp = plan_path or st.get("plan")
    if not pp:
        raise ValueError("状态未记录 plan 路径，请传 --plan")
    ph = plan_hash(pp)
    if st.get("plan_hash") != ph:
        raise ValueError(f"图已改动（状态 {st.get('plan_hash')} vs 当前 {ph}），状态作废，请重新 init")
    plan = load_json(pp)
    return st, plan, pp


def cmd_init(args) -> int:
    ph = plan_hash(args.plan)
    plan = load_json(args.plan)
    paths = plan.get("paths") or enumerate_paths(plan)
    if not paths:
        return fail("图里没有可走的路径（paths 为空且无法遍历）")
    active = args.path or paths[0].get("id")
    if active not in {p.get("id") for p in paths}:
        return fail(f"path={active} 不存在于图中")
    state = {
        "plan": str(args.plan), "plan_hash": ph, "active_path": active,
        "cursor": paths[0]["steps"][0] if paths[0].get("steps") else None,
        "node_states": {}, "evidence": {}, "rounds": {}, "history": [],
        "stalled": False, "created": now(),
    }
    for p in paths:
        if p.get("id") == active:
            state["cursor"] = (p.get("steps") or [None])[0]
            break
    dump_json(args.state, state)
    print(json.dumps({"action": "init", "state": args.state, "path": active,
                      "cursor": state["cursor"], "plan_hash": ph}, ensure_ascii=False))
    return 0


def cmd_next(args) -> int:
    try:
        st, plan, _ = _state_context(args.state, args.plan)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as e:
        return fail(str(e))
    if st.get("stalled"):
        return fail("状态已 stalled（超预算或失败未路由），先处理再继续")
    active = next((p for p in (plan.get("paths") or enumerate_paths(plan))
                   if p.get("id") == st.get("active_path")), None)
    if not active:
        return fail(f"active_path={st.get('active_path')} 不在图中")
    steps = active.get("steps", [])
    cur = st.get("cursor")
    if cur is None:
        print(json.dumps({"action": "done", "message": "路线已走完"}, ensure_ascii=False))
        return 0
    if cur not in steps:
        return fail(f"cursor={cur} 不在 active_path 的 steps 中")
    # next 返回游标本身（该执行这步），不是它的后继——否则会跳步
    remaining = len(steps) - steps.index(cur)
    node = _find_node(plan, cur)
    card = action_card_for(node, load_cards())
    result = {"action": "next", "node": cur, "kind": node.get("kind"),
              "label": node.get("label"), "command": node.get("command"),
              "action_text": node.get("action"), "exit_check": node.get("exit_check"),
              "when": node.get("when"), "remaining": remaining}
    if card:
        result["action_card"] = card
    print(json.dumps(result, ensure_ascii=False))
    return 0


def _find_node(plan: dict, nid: str) -> dict:
    return next((n for n in plan.get("nodes", []) if n.get("id") == nid), {})


def cmd_start(args) -> int:
    try:
        st, plan, _ = _state_context(args.state, args.plan)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as e:
        return fail(str(e))
    if st.get("cursor") != args.node:
        return fail(f"跳步：当前 cursor={st.get('cursor')}，却要 start {args.node}")
    node = _find_node(plan, args.node)
    if not node:
        return fail(f"节点 {args.node} 不在图中")
    if node.get("when") and not args.condition_met:
        # 条件模板不满足 → 显式 skip，前进游标（保留路线完整性，不删除节点）
        st.setdefault("node_states", {})[args.node] = "skipped"
        st.setdefault("evidence", {})[args.node] = f"条件不满足：{node['when']}"
        active = next((p for p in (plan.get("paths") or enumerate_paths(plan))
                       if p.get("id") == st.get("active_path")), {})
        steps = active.get("steps", [])
        nxt = None
        if args.node in steps:
            nxt = next((s for s in steps[steps.index(args.node) + 1:]
                        if st["node_states"].get(s) not in ("done", "skipped")), None)
        st["cursor"] = nxt
        st.setdefault("history", []).append(
            {"step": args.node, "action": "skip", "at": now(), "reason": node["when"]})
        dump_json(args.state, st)
        print(json.dumps({"action": "skip", "node": args.node, "reason": node["when"],
                          "next": nxt}, ensure_ascii=False))
        return 0
    st.setdefault("node_states", {})[args.node] = "running"
    st.setdefault("history", []).append({"step": args.node, "action": "start", "at": now()})
    dump_json(args.state, st)
    print(json.dumps({"action": "start", "node": args.node, "cursor": st["cursor"],
                      "hint": ("条件模板：" + node["when"]) if node.get("when") else None},
                     ensure_ascii=False))
    return 0


def cmd_done(args) -> int:
    try:
        st, plan, _ = _state_context(args.state, args.plan)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as e:
        return fail(str(e))
    if st.get("cursor") != args.node:
        return fail(f"跳步：当前 cursor={st.get('cursor')}，却要 done {args.node}")
    if not args.evidence or not args.evidence.strip():
        return fail("标 done 必须带 --evidence（命令退出码/文件内容/用户确认），无证据禁止完成")
    node = _find_node(plan, args.node)
    if node.get("kind") in ("loop", "retry"):
        rounds = st.setdefault("rounds", {})
        rounds[args.node] = rounds.get(args.node, 0) + 1
        cap = (node.get("budget") or {}).get("max_rounds", 0)
        if cap and rounds[args.node] > cap:
            st["stalled"] = True
            dump_json(args.state, st)
            return fail(f"节点 {args.node} 超预算：{rounds[args.node]}>{cap}，状态已 stalled")

    st.setdefault("node_states", {})[args.node] = "done"
    st.setdefault("evidence", {})[args.node] = args.evidence
    active = next((p for p in (plan.get("paths") or enumerate_paths(plan))
                   if p.get("id") == st.get("active_path")), {})
    steps = active.get("steps", [])
    nxt = None
    if args.node in steps:
        nxt = next((s for s in steps[steps.index(args.node) + 1:]
                    if st["node_states"].get(s) not in ("done", "skipped")), None)
    st["cursor"] = nxt
    st.setdefault("history", []).append(
        {"step": args.node, "action": "done", "at": now(), "evidence": args.evidence})
    dump_json(args.state, st)
    print(json.dumps({"action": "done", "node": args.node, "next": nxt,
                      "finished": nxt is None}, ensure_ascii=False))
    return 0


def cmd_fail(args) -> int:
    try:
        st, plan, _ = _state_context(args.state, args.plan)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as e:
        return fail(str(e))
    node = _find_node(plan, args.node)
    route = node.get("on_fail", "abort")
    st.setdefault("node_states", {})[args.node] = "failed"
    st.setdefault("history", []).append(
        {"step": args.node, "action": "fail", "at": now(), "reason": args.reason, "route": route})
    if route == "retry":
        target = node.get("on_fail_next") or args.node
        rounds = st.setdefault("rounds", {})
        rounds[target] = rounds.get(target, 0) + 1
        cap = (node.get("budget") or {}).get("max_rounds", 3)
        if rounds[target] > cap:
            st["stalled"] = True
            dump_json(args.state, st)
            return fail(f"重试 {target} 超上限 {cap}，状态已 stalled")
        st["cursor"] = target
    elif route == "skip":
        st["node_states"][args.node] = "skipped"
        active = next((p for p in (plan.get("paths") or enumerate_paths(plan))
                       if p.get("id") == st.get("active_path")), {})
        steps = active.get("steps", [])
        nxt = None
        if args.node in steps:
            nxt = next((s for s in steps[steps.index(args.node) + 1:]
                        if st["node_states"].get(s) not in ("done", "skipped")), None)
        st["cursor"] = nxt
    elif route == "ask":
        st["stalled"] = True
    else:  # abort
        st["stalled"] = True
    dump_json(args.state, st)
    print(json.dumps({"action": "fail", "node": args.node, "route": route,
                      "cursor": st.get("cursor"), "stalled": st["stalled"]}, ensure_ascii=False))
    return 0


def cmd_status(args) -> int:
    try:
        st = load_json(args.state)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        return fail(str(e))
    states = st.get("node_states", {})
    print(json.dumps({"plan": st.get("plan"), "path": st.get("active_path"),
                      "cursor": st.get("cursor"), "stalled": st.get("stalled"),
                      "done": [k for k, v in states.items() if v == "done"],
                      "running": [k for k, v in states.items() if v == "running"],
                      "failed": [k for k, v in states.items() if v == "failed"],
                      "skipped": [k for k, v in states.items() if v == "skipped"],
                      "pending": sum(1 for v in states.values() if v in ("pending", "running"))},
                     ensure_ascii=False, indent=2))
    return 0


def cmd_paths(args) -> int:
    plan = load_json(args.plan)
    paths = enumerate_paths(plan)
    print(json.dumps({"action": "paths", "count": len(paths), "paths": paths},
                     ensure_ascii=False, indent=2))
    if args.inject:
        plan["paths"] = paths
        dump_json(args.plan, plan)
        print(f"[plan_run] paths 已写回 {args.plan}", file=sys.stderr)
    return 0


def cmd_expand(args) -> int:
    plan = load_json(args.plan)
    templates = parse_templates(args.templates)
    if not templates:
        return fail(f"未从 {args.templates} 解析到任何模板")
    expanded = expand_plan(plan, templates, only=args.node)
    print(json.dumps({"action": "expand", "templates": len(templates),
                      "nodes": len(expanded.get("nodes", [])),
                      "expanded": bool(expanded.get("meta", {}).get("expanded"))},
                     ensure_ascii=False))
    if args.inject:
        dump_json(args.plan, expanded)
        print(f"[plan_run] 展开结果已写回 {args.plan}", file=sys.stderr)
    else:
        print(json.dumps(expanded, ensure_ascii=False, indent=2))
    return 0


# ---------- scaffold：从极简大纲生成合法执行图 ----------

CHECK_PRESETS = {
    "tests": {"kind": "exit_code", "expect": "pytest 全绿（退出码 0）", "evidence": "pytest 输出末行 N passed"},
    "command": {"kind": "exit_code", "expect": "退出码 0", "evidence": "命令+退出码"},
    "file": {"kind": "file_content", "expect": "文件包含预期内容", "evidence": "文件路径:行号"},
    "user": {"kind": "user_confirm", "expect": "用户明确确认", "evidence": "user-confirmed: 对话原句"},
    "gate": {"kind": "exit_code", "expect": "门禁脚本退出码 0", "evidence": "门禁脚本输出"},
}
CHECK_CMD_TYPE = {"tests": "command", "command": "command", "file": "file_write",
                  "user": "question", "gate": "gate_check"}


def _resolve_route_ref(ref: str, templates: dict[str, dict]) -> str | None:
    """route_ref 匹配顺序：精确 → 短名（/ 后段）→ 器官前缀（brainstorm → brainstorm/S2-*首个）。"""
    if ref in templates:
        return ref
    if "/" in ref:
        short = ref.split("/")[-1]
        for key in templates:
            if key.split("/")[-1] == short:
                return key
        return None
    prefix = ref + "/"
    organ_keys = sorted(k for k in templates if k.startswith(prefix))
    return organ_keys[0] if organ_keys else None


def cmd_scaffold(args) -> int:
    """模型只写极简大纲（每步 label + skill/cmd），脚本完成建图/展开/路线/校验/init。"""
    try:
        outline = json.loads(args.inline) if getattr(args, "inline", None) else load_json(args.outline)
    except (FileNotFoundError, json.JSONDecodeError, TypeError) as e:
        return fail(f"outline 读取/解析失败：{e}")
    steps = outline.get("steps") if isinstance(outline, dict) else None
    if not isinstance(steps, list) or not steps:
        return fail('outline.steps 为空（格式：{"goal":"一句话","steps":[{"label":"..","skill":"brainstorm/S2-clarify"} 或 {"label":"..","cmd":"..","check":"tests"}]}}）')
    templates = parse_templates(TEMPLATES_PATH)
    if not templates:
        return fail(f"模板库解析失败：{TEMPLATES_PATH}")

    nodes: list[dict] = []
    ids: list[str] = []
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict):
            return fail(f"steps[{i - 1}] 不是对象")
        nid = f"n{i}"
        label = str(s.get("label") or "").strip()
        if s.get("skill"):
            ref = _resolve_route_ref(str(s["skill"]), templates)
            if not ref:
                return fail(f"steps[{i - 1}] skill={s['skill']} 无模板；可用 route_ref：{', '.join(sorted(templates))}")
            node = {"id": nid, "kind": "skill", "label": label or ref.split("/")[-1],
                    "action": label or f"执行 {ref}", "exit_criteria": "按模板原子动作完成",
                    "route_ref": ref, "on_fail": str(s.get("on_fail") or "ask")}
        else:
            cmd = str(s.get("cmd") or "").strip()
            if not cmd:
                return fail(f"steps[{i - 1}] 缺 cmd（或改用 skill 指向模板）")
            check = str(s.get("check") or "command")
            preset = CHECK_PRESETS.get(check)
            if preset is None:
                return fail(f"steps[{i - 1}] check={check} 非法；可选：{'/'.join(CHECK_PRESETS)}")
            ec = dict(preset)
            if s.get("expect"):
                ec["expect"] = str(s["expect"])
            node = {"id": nid, "kind": "action", "atomic": True,
                    "label": label or cmd[:30],
                    "action": str(s.get("action") or cmd),
                    "command": cmd,
                    "command_type": str(s.get("type") or CHECK_CMD_TYPE[check]),
                    "exit_criteria": str(s.get("expect") or preset["expect"]),
                    "exit_check": ec, "on_fail": str(s.get("on_fail") or "ask")}
            if s.get("when"):
                node["when"] = str(s["when"])
        nodes.append(node)
        ids.append(nid)

    edges = [{"from": a, "to": b, "type": "seq"} for a, b in zip(ids, ids[1:])]
    goal = str(outline.get("goal") or steps[0].get("label") or "未命名目标")
    tasks = outline.get("tasks") or [goal]
    plan = {"version": "1.1", "goal": goal, "source": "user_request", "mode": "conductor",
            "template": "conductor.scaffold", "confidence": float(outline.get("confidence", 0.9)),
            "tasks": [{"id": f"T{i + 1}", "goal": str(g)} for i, g in enumerate(tasks)],
            "nodes": nodes, "edges": edges, "paths": [],
            "budget": outline.get("budget") or {"max_steps": 30, "max_retries": 3, "noop_limit": 2},
            "meta": {"created": now(), "scaffold": True}}

    plan = expand_plan(plan, templates)  # skill 节点自动展开为原子动作
    task_ids = {t["id"] for t in plan.get("tasks", [])}
    default_task = plan["tasks"][0]["id"] if plan.get("tasks") else None
    for n in plan["nodes"]:  # 模板继承的 serves_task 指向节点 id，统一归位到首个任务
        if n.get("serves_task") and n["serves_task"] not in task_ids and default_task:
            n["serves_task"] = default_task
    out_map: dict[str, str] = {}
    for e in plan.get("edges", []):
        if e.get("type") in FORWARD_EDGES and e.get("from") not in out_map:
            out_map[e["from"]] = e["to"]
    for n in plan["nodes"]:  # 重算 next，保证与最终 edges 一致
        if n.get("id") in out_map:
            n["next"] = out_map[n["id"]]
    plan["paths"] = enumerate_paths(plan)
    dump_json(args.plan, plan)

    import subprocess
    r = subprocess.run([sys.executable, str(VALIDATE_SCRIPT), "--plan", str(args.plan)],
                       capture_output=True, text=True)
    valid = r.returncode == 0
    result = {"action": "scaffold", "plan": str(args.plan), "nodes": len(plan["nodes"]),
              "paths": [p["id"] for p in plan["paths"]], "valid": valid}
    if not valid:
        result["validate"] = (r.stdout + r.stderr).strip()[-3000:]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return fail("scaffold 图校验未过（按 validate 输出修 outline 重跑）")
    if args.init:
        rc = cmd_init(argparse.Namespace(plan=args.plan, state=args.state, path=args.path))
        if rc != 0:
            return rc
        result["state"] = str(args.state)
        result["hint"] = "直接跑 next 拿当前节点（附 action_card 文档切片）；每步 next→执行→done --evidence，条件节点才 start"
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_verify_cards(args) -> int:
    cards_path = Path(args.cards) if args.cards else CARDS_PATH
    cards = load_cards(cards_path)
    if not cards:
        return fail(f"未从 {cards_path} 加载到动作卡")
    errors: list[str] = []
    checked = 0
    for ref, entry in cards.items():
        for s in entry.get("read", []):
            p = ORGS_ROOT / s["file"]
            checked += 1
            if not p.is_file():
                errors.append(f"{ref}: 文件不存在 {s['file']}")
                continue
            total = len(p.read_text(encoding="utf-8").splitlines())
            m = re.fullmatch(r"(\d+)-(\d+)", s.get("lines", ""))
            if not m:
                errors.append(f"{ref}: lines 格式非法 {s.get('lines')}")
                continue
            lo, hi = int(m.group(1)), int(m.group(2))
            if lo < 1 or hi > total or lo > hi:
                errors.append(f"{ref}: 行号越界 {s['lines']}（文件 {total} 行）")
    print(json.dumps({"action": "verify-cards", "refs": len(cards), "slices": checked,
                      "errors": errors, "ok": not errors}, ensure_ascii=False))
    return 1 if errors else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="执行图编排器（按路线逐步推进）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="初始化执行状态")
    p.add_argument("--plan", required=True); p.add_argument("--state", default=DEFAULT_STATE)
    p.add_argument("--path", help="指定 active_path id（默认第一条）")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("next", help="返回下一步该执行的节点")
    p.add_argument("--state", default=DEFAULT_STATE); p.add_argument("--plan")
    p.set_defaults(fn=cmd_next)

    p = sub.add_parser("start", help="标记节点开始（条件模板用 --condition-no 跳过）")
    p.add_argument("node"); p.add_argument("--state", default=DEFAULT_STATE); p.add_argument("--plan")
    p.add_argument("--condition-no", dest="condition_met", action="store_false", default=True,
                   help="条件模板的条件不满足，显式跳过该节点")
    p.set_defaults(fn=cmd_start)

    p = sub.add_parser("done", help="标记节点完成（必须带证据）")
    p.add_argument("node"); p.add_argument("--evidence", required=True)
    p.add_argument("--state", default=DEFAULT_STATE); p.add_argument("--plan")
    p.set_defaults(fn=cmd_done)

    p = sub.add_parser("fail", help="标记节点失败并按 on_fail 路由")
    p.add_argument("node"); p.add_argument("--reason", required=True)
    p.add_argument("--state", default=DEFAULT_STATE); p.add_argument("--plan")
    p.set_defaults(fn=cmd_fail)

    p = sub.add_parser("status", help="查看执行状态")
    p.add_argument("--state", default=DEFAULT_STATE)
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("paths", help="遍历图枚举全部路线")
    p.add_argument("--plan", required=True); p.add_argument("--inject", action="store_true")
    p.set_defaults(fn=cmd_paths)

    p = sub.add_parser("expand", help="按模板展开 skill 节点为原子动作")
    p.add_argument("--plan", required=True); p.add_argument("--templates", required=True)
    p.add_argument("--inject", action="store_true"); p.add_argument("--node", help="只展开指定节点")
    p.set_defaults(fn=cmd_expand)

    p = sub.add_parser("scaffold", help="从极简大纲生成合法执行图并校验（规划 ceremony 机器代劳）")
    p.add_argument("--outline", help="大纲 JSON 文件路径")
    p.add_argument("--inline", help="大纲 JSON 字符串（与 --outline 二选一）")
    p.add_argument("--plan", required=True)
    p.add_argument("--init", action="store_true", help="校验通过后直接初始化执行状态")
    p.add_argument("--state", default=DEFAULT_STATE)
    p.add_argument("--path", help="指定路线（默认第一条）")
    p.set_defaults(fn=cmd_scaffold)

    p = sub.add_parser("verify-cards", help="校验动作卡的文档切片行号有效")
    p.add_argument("--cards", help="action-cards.json 路径（默认随脚本）")
    p.set_defaults(fn=cmd_verify_cards)

    args = ap.parse_args()
    try:
        return args.fn(args)
    except (FileNotFoundError, json.JSONDecodeError, ValueError) as e:
        return fail(str(e))


if __name__ == "__main__":
    raise SystemExit(main())
