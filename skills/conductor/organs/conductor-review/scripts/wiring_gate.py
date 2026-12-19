#!/usr/bin/env python3
"""行为接线门禁：把"功能是否真的生效"从文本声明升级为机器可验证的事实。

背景（为什么要这个门禁）
------------------------
conductor 原有门禁（review_gate / coverage_check / verify / source_purity）判定的是
"文本、符号、存在性"：overview 写了"Blocker=0"、矩阵填了字、命令里有 --cov、
源码里有这个 def——于是出现"门禁全绿但功能是假接"的系统性假绿：
  ① 存字段不读（注入的能力赋值后从不被消费）
  ② 默认新建替换（用户注入的对象被 `x or Default()` 换掉）
  ③ 硬编码旁路（真实路径绕过注入点）
  ④ 只取 prompt 不调方法（策略对象只被读字段，方法从不被调用）
  ⑤ 登记名字冒充能力（列表里出现名字就算实现）
  ⑥ 测试反向固化（把缺陷值 None/0/空 写成断言期望）

本门禁用两层证据取代文本证据：
  A. 行为证据（verify）：从"接线验收矩阵"读出每条验收的真实执行命令，
     **实际 subprocess 执行**，只认真实退出码；证据带 UTC 时间戳 + 命令 + 退出码
     + 输出摘要 + 内容 hash 落盘，杜绝复制粘贴的文本假证据。
  B. 静态反假绿（scan）：扫死注入 / 定义即终点 / 反向固化测试三类信号。

子命令
------
  verify --matrix <wiring-matrix.md> [--cwd ROOT] [--evidence-out PATH] [--timeout N]
      执行矩阵里每条"验证命令"，生成防伪造证据；任一期望退出码不符 → 退出 1。
  scan --path SRC --tests TESTS [--format text|json] [--strict]
      静态反假绿扫描；默认 strict（有未登记命中即退出 1）。
  check --matrix M --path SRC --tests TESTS [--cwd ROOT] ...
      verify + scan 组合，S5 交付前总门禁（默认全严格）。

接线验收矩阵格式（md 表格，表头必须含这五列，顺序不限；列名支持别名）
----------------------------------------------------------------------
  | 能力 | 用户写法 | 可观测结果 | 验证命令 | spy断言 |
  |---|---|---|---|---|
  | ModelCapability | Agent(system='x').use(ModelCapability).say('hi') | response 非空且 usage>0 | pytest tests/r4/test_real_llm.py -q | usage_spy.called |

  - 能力：被声明实现的能力/需求名（对应契约 FR 或 Acceptance 条目）
  - 用户写法：用户真实调用路径（禁止写内部函数名，必须是从公开入口出发的写法）
  - 可观测结果：外部可观察的产出（不是"函数被调用"，是"返回值/副作用/事件"）
  - 验证命令：**可执行的**命令，脚本会真实运行它（cwd 由 --cwd 指定）
  - spy断言：可选；声明哪个探针必须被命中（供 scan 交叉核对测试是否含 called 断言）

判定规则
--------
  verify:
    - 无矩阵 / 缺列 / 无数据行 → FAIL（声明了功能却给不出可执行验收 = 不放行）
    - "用户写法"列是内部函数直调（无公开入口特征）→ FAIL（测的是内部不是接线）
    - 验证命令执行失败（退出码≠期望）→ FAIL
    - 命令不存在 / 超时 → FAIL
    - 全部通过 → 落盘证据文件并退出 0
  scan:
    - 反向固化测试：断言 defect 值（None/0/空/False）且上下文含"当前行为/known/
      defect/占位/预期如此"等 → FAIL（把 bug 写成期望）
    - 死注入：`self.x = <参数>` 赋值后，生产代码里 self.x 再无读取 → FAIL
    - 定义即终点：Capability/Attempt 等类定义后生产代码零消费者 → WARN（公共 API 可能合理，
      需 --expect-consumer 显式列出才升级为 FAIL）
  check = verify && scan，任一 FAIL 退出 1。

退出码：0 = 门禁通过；1 = 有 Blocker；2 = 调用参数/文件错误。

设计铁律：本脚本**不接受任何文本形式的"已通过"声明**作为证据。
要放行，必须让 execute 命令真实跑出退出码 0。--waived / --trust-text 之类
的后门一律不提供——绕过只能靠"不调用本脚本"，那会在 SKILL.md 硬门禁里被记录。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------- 常量 / 模式

COLUMNS = {
    "能力": ("能力", "capability", "需求", "requirement", "功能", "feature"),
    "用户写法": ("用户写法", "调用路径", "用户调用", "user path", "usage", "入口写法"),
    "可观测结果": ("可观测结果", "期望结果", "可观测", "observable", "期望产出", "验收结果"),
    "验证命令": ("验证命令", "执行命令", "命令", "command", "cmd", "verify cmd"),
    "spy断言": ("spy断言", "spy", "探针", "spy assertion", "调用断言"),
}

# 公开入口特征：用户写法必须像从公开 API 出发的调用
PUBLIC_ENTRY_SIGNALS = (
    re.compile(r"\bAgent\s*\(", re.I),
    re.compile(r"\bapp\.\w+\s*\(", re.I),
    re.compile(r"\bclient\.\w+\s*\(", re.I),
    re.compile(r"\brunner\.\w+\s*\(", re.I),
    re.compile(r"\bharness\.\w+\s*\(", re.I),
    re.compile(r"\bsay\s*\(", re.I),
    re.compile(r"\brun\s*\(", re.I),
    re.compile(r"\bchat\s*\(", re.I),
    re.compile(r"\bstream\s*\(", re.I),
    re.compile(r"\.use\s*\(", re.I),
    re.compile(r"\.build\s*\(", re.I),
    re.compile(r"\.ask\s*\(", re.I),
    re.compile(r"\bhttp|/api/|curl ", re.I),
    re.compile(r"\bCLI\b|\bcli\b", re.I),
)
# 内部函数直调特征：这些出现在写法里且无公开入口信号 → 判为"测内部不测接线"
INTERNAL_ONLY_SIGNALS = (
    re.compile(r"^\s*_\w+\s*\("),
    re.compile(r"\bimport\s+_"),
)

# 反向固化：断言缺陷值
DEFECT_VALUE = re.compile(
    r"assert[^\n]{0,120}?(?:is\s+None|==\s*None|==\s*0(?:\.0)?(?![\w.])|"
    r"==\s*['\"]{2}|==\s*\[\]|==\s*\{\}|==\s*False|==\s*True|"
    r"==\s*0\s*#|\bnot\s+\w+)",
    re.I,
)
# 反向固化：上下文承认这是缺陷/占位/当前行为
DEFECT_RATIONALE = re.compile(
    r"当前行为|目前如此|预期如此|已知(?:缺陷|问题)|known\s*(?:issue|defect|bug)|"
    r"defect|占位|placeholder|反向固化|暂(?:时|且)|TODO.*(?:改|修)|先这样|"
    r"with\s+current|by\s+design\s+for\s+now|workaround",
    re.I,
)
# 测试函数边界
TEST_FUNC = re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)\s*\(", re.M)

# 死注入：self.x = 参数 / self.x = x or Default()
DEAD_STORE = re.compile(
    r"self\.(\w+)\s*=\s*([a-zA-Z_]\w*)\b([^\n]{0,60})", re.M
)
SELF_READ = re.compile(r"self\.(\w+)\b")

SKIP_DIRS = {".git", ".venv", "__pycache__", "node_modules", "tests", "tmp",
             ".conductor", ".mypy_cache", ".pytest_cache", "build", "dist"}

DEFAULT_TIMEOUT = 600


# ---------------------------------------------------------------- 数据结构

@dataclass(frozen=True)
class VerifyRow:
    capability: str
    user_path: str
    observable: str
    command: str
    spy: str


@dataclass(frozen=True)
class ExecResult:
    capability: str
    command: str
    expect_code: int
    actual_code: int
    ok: bool
    stdout_tail: str
    duration_ms: int
    ts_utc: str
    cmd_sha256: str


@dataclass(frozen=True)
class ScanHit:
    rule: str
    severity: str          # FAIL | WARN
    file: str
    line: int
    text: str
    rationale: str = ""


# ---------------------------------------------------------------- 矩阵解析

def parse_matrix(path: Path) -> tuple[list[str], list[VerifyRow]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    header: list[str] | None = None
    idx: dict[str, int] = {}
    rows: list[VerifyRow] = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if header is None:
            norm = [c.lower().replace("**", "").strip() for c in cells]
            found: dict[str, int] = {}
            for key, aliases in COLUMNS.items():
                for a in aliases:
                    if a in norm:
                        found[key] = norm.index(a)
                        break
            # spy 断言列可选
            if all(k in found for k in ("能力", "用户写法", "可观测结果", "验证命令")):
                header = cells
                idx = found
            continue
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
            continue
        if len(cells) != len(header):
            continue
        rows.append(VerifyRow(
            capability=cells[idx["能力"]].strip(),
            user_path=cells[idx["用户写法"]].strip(),
            observable=cells[idx["可观测结果"]].strip(),
            command=cells[idx["验证命令"]].strip(),
            spy=(cells[idx["spy断言"]].strip() if "spy断言" in idx else ""),
        ))
    return header or [], rows


def looks_public_entry(user_path: str) -> bool:
    return any(sig.search(user_path) for sig in PUBLIC_ENTRY_SIGNALS)


def is_internal_only(user_path: str) -> bool:
    return (not looks_public_entry(user_path)
            and any(sig.search(user_path) for sig in INTERNAL_ONLY_SIGNALS))


# 真实验证工具特征：验证命令必须命中这些之一，否则是"永远绿"的假命令
REAL_VERIFY_TOOLS = re.compile(
    r"\b(?:pytest|py\.test|mypy|ruff|unittest|python\s+-m|python3\s+-m|"
    r"python\s+[\w/.\-]+\.py|python3\s+[\w/.\-]+\.py|"
    r"npm\s+(?:test|run)|pnpm\s+(?:test|run)|yarn\s+test|npx\s+vitest|vitest|jest|"
    r"go\s+test|cargo\s+test|mvn\s+test|gradle\s+(?:test|check)|tsc|"
    r"curl|wget|httpie|playwright|verify|gate_check|check_|test_)\b",
    re.I,
)
FAKE_VERIFY_TOOLS = re.compile(r"^\s*(?:echo|printf|true|false|:\s*|cat\s|type\s)\b", re.I)


def is_fake_verify_command(command: str) -> bool:
    """拦截 echo/true 等'永远绿'假命令；真实验证工具须出现在命令中。"""
    if FAKE_VERIFY_TOOLS.match(command):
        return True
    return not bool(REAL_VERIFY_TOOLS.search(command))


# ---------------------------------------------------------------- A. 行为验证

def run_command(command: str, cwd: Path, timeout: int) -> tuple[int, str, int]:
    first = shlex.split(command)[0] if command else ""
    if not first:
        return -3, "空命令", 0
    if not shutil.which(first):
        return -1, f"命令不存在：{first}", 0
    started = datetime.now(timezone.utc)
    try:
        proc = subprocess.run(
            command, shell=True, cwd=str(cwd),
            capture_output=True, text=True, timeout=timeout,
        )
        ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
        tail = (proc.stdout or proc.stderr or "").strip().splitlines()
        return proc.returncode, " | ".join(tail[-3:])[:300], ms
    except subprocess.TimeoutExpired:
        ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
        return -2, f"超时（>{timeout}s）", ms


def verify_matrix(matrix: Path, cwd: Path, timeout: int,
                  evidence_out: Path | None) -> tuple[bool, list[str], list[ExecResult]]:
    notes: list[str] = []
    results: list[ExecResult] = []
    if not matrix.is_file():
        return False, [f"FAIL — 接线验收矩阵不存在：{matrix}（声明了功能却给不出验收 = 不放行）"], results

    header, rows = parse_matrix(matrix)
    if not header:
        return False, ["FAIL — 矩阵缺表头（须含：能力/用户写法/可观测结果/验证命令 四列）"], results
    if not rows:
        return False, ["FAIL — 矩阵无数据行（无可执行验收 = 不放行）"], results
    notes.append(f"PASS — 矩阵解析：{len(rows)} 条能力验收，表头 {len(header)} 列")

    ok = True
    for i, row in enumerate(rows, 1):
        # 空列检查
        missing = []
        for name, val in (("能力", row.capability), ("用户写法", row.user_path),
                          ("可观测结果", row.observable), ("验证命令", row.command)):
            if val.strip() in ("", "—", "-", "n/a", "TBD", "tbd"):
                missing.append(name)
        if missing:
            ok = False
            notes.append(f"FAIL — 行{i}[{row.capability[:16]}] 缺列：{missing}")
            continue
        # 用户写法必须是公开入口，不接受内部函数直调
        if is_internal_only(row.user_path):
            ok = False
            notes.append(
                f"FAIL — 行{i}[{row.capability[:16]}] 用户写法是内部函数直调"
                f"（{row.user_path[:50]}）；必须写从公开入口出发的真实用法"
            )
            continue
        # 可观测结果不能是"调用了/实现了"这类内部描述
        if re.search(r"^已(?:实现|调用|接入)$|函数被调用|符号存在", row.observable):
            ok = False
            notes.append(f"FAIL — 行{i}[{row.capability[:16]}] 可观测结果写的是实现动作而非外部产出")
            continue
        # 验证命令必须是真实验证工具，不接受 echo/true/printf 等"永远绿"的假命令
        if is_fake_verify_command(row.command):
            ok = False
            notes.append(
                f"FAIL — 行{i}[{row.capability[:16]}] 验证命令是假验证"
                f"（{row.command[:60]}）：必须用 pytest/mypy/python -m/测试脚本等真实工具"
            )
            continue

        code, tail, ms = run_command(row.command, cwd, timeout)
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        digest = hashlib.sha256(f"{row.command}|{code}|{ts}".encode("utf-8")).hexdigest()[:16]
        res = ExecResult(row.capability, row.command, 0, code, code == 0,
                         tail, ms, ts, digest)
        results.append(res)
        if code != 0:
            ok = False
            notes.append(f"FAIL — 行{i}[{row.capability[:16]}] 验证命令 exit={code}：{row.command} — {tail}")
        else:
            notes.append(f"PASS — 行{i}[{row.capability[:16]}] exit=0 真实执行 {ms}ms [{digest}]：{row.command}")

    # 落盘防伪造证据
    if evidence_out:
        evidence_out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "matrix": str(matrix.resolve()),
            "cwd": str(cwd.resolve()),
            "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "results": [asdict(r) for r in results],
            "all_pass": ok,
        }
        evidence_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        notes.append(f"PASS — 机器证据已落盘：{evidence_out}（含时间戳/退出码/命令hash，不可手写伪造）")

    return ok, notes, results


# ---------------------------------------------------------------- B. 静态反假绿扫描

def iter_source(root: Path, allow_tests: bool = False) -> list[Path]:
    """遍历 .py 文件。allow_tests=True 时不跳过 tests/（扫描测试代码时必须）。

    2026-11-24 修复：SKIP_DIRS 含 "tests"，若扫描测试目录仍用它会导致
    scan_reverse_fixation 永远扫不到测试文件——反向固化检测形同虚设。
    """
    out: list[Path] = []
    skip = SKIP_DIRS - {"tests"} if allow_tests else SKIP_DIRS
    for p in root.rglob("*"):
        if not p.is_file() or p.suffix != ".py":
            continue
        # 只判断 root 以下的相对路径部分，避免 root 自身名字（如 tests/）被跳过
        rel_parts = p.relative_to(root).parts
        if any(part in skip or part.startswith(".") for part in rel_parts):
            continue
        out.append(p)
    return out


def scan_reverse_fixation(tests: Path) -> list[ScanHit]:
    """检测测试把缺陷值写成期望（反向固化）——假绿最隐蔽的一种。"""
    hits: list[ScanHit] = []
    if not tests.is_dir():
        return hits
    for f in iter_source(tests, allow_tests=True):
        text = f.read_text(encoding="utf-8", errors="ignore")
        lines = text.splitlines()
        # 找每个 test 函数体范围
        starts = [(m.start(), m.group(1)) for m in TEST_FUNC.finditer(text)]
        line_of = lambda pos: text.count("\n", 0, pos) + 1
        for k, (start, fname) in enumerate(starts):
            end = starts[k + 1][0] if k + 1 < len(starts) else len(text)
            body = text[start:end]
            for m in DEFECT_VALUE.finditer(body):
                ctx = body[max(0, m.start() - 400):m.end() + 200]
                if DEFECT_RATIONALE.search(ctx):
                    hits.append(ScanHit(
                        rule="reverse-fixation", severity="FAIL",
                        file=str(f), line=line_of(start + m.start()),
                        text=f"{fname}: {lines[line_of(start+m.start())-1].strip()[:100]}",
                        rationale="断言缺陷值且上下文承认是'当前行为/占位/known issue'——把 bug 写成期望",
                    ))
    return hits


def scan_dead_store(src: Path) -> list[ScanHit]:
    """检测死注入：self.x = 参数 后，生产代码再无 self.x 读取。"""
    hits: list[ScanHit] = []
    if not src.is_dir():
        return hits
    files = iter_source(src)
    for f in files:
        text = f.read_text(encoding="utf-8", errors="ignore")
        for m in DEAD_STORE.finditer(text):
            attr, assigned = m.group(1), m.group(2)
            if attr.startswith("_") and not attr.startswith("__"):
                continue  # 私有中间变量不算注入字段
            # 同名读取（排除本次赋值）在全仓生产代码中出现次数
            reads = 0
            for other in files:
                ot = other.read_text(encoding="utf-8", errors="ignore")
                for rm in SELF_READ.finditer(ot):
                    if rm.group(1) != attr:
                        continue
                    # 排除赋值位置（self.x = ...）
                    tail = ot[rm.end():rm.end() + 12]
                    if re.match(r"\s*=", tail):
                        continue
                    reads += 1
            if reads == 0:
                line = text.count("\n", 0, m.start()) + 1
                hits.append(ScanHit(
                    rule="dead-store", severity="FAIL", file=str(f), line=line,
                    text=f"self.{attr} = {assigned}（注入后全仓无读取）",
                    rationale="存字段不读 = 死注入；用户传进来的对象从未被消费",
                ))
    return hits


def scan_unconsumed_capabilities(src: Path, expect_consumer: list[str]) -> list[ScanHit]:
    """检测定义即终点：显式声明"应有消费者"的能力类，在生产代码零引用。"""
    hits: list[ScanHit] = []
    if not expect_consumer or not src.is_dir():
        return hits
    all_text = "\n".join(f.read_text(encoding="utf-8", errors="ignore") for f in iter_source(src))
    for name in expect_consumer:
        # 定义处
        defs = re.findall(rf"class\s+{re.escape(name)}\b", all_text)
        # 引用处（定义本身算 1 次）
        refs = len(re.findall(rf"\b{re.escape(name)}\b", all_text))
        if defs and refs <= len(defs):
            hits.append(ScanHit(
                rule="unconsumed-capability", severity="FAIL", file="<src>", line=0,
                text=f"{name} 定义了但无消费者（引用数 {refs} == 定义数 {len(defs)}）",
                rationale="登记名字冒充能力：声明了能力却无人调用",
            ))
    return hits


def scan_spy_assertions(tests: Path, matrix: Path) -> list[ScanHit]:
    """交叉核对：矩阵声明了 spy 断言，但对应测试里找不到 called/assert_called。"""
    hits: list[ScanHit] = []
    if not matrix.is_file() or not tests.is_dir():
        return hits
    _, rows = parse_matrix(matrix)
    test_text = "\n".join(f.read_text(encoding="utf-8", errors="ignore")
                          for f in iter_source(tests, allow_tests=True))
    for row in rows:
        if not row.spy:
            continue
        spy = row.spy.strip().strip("`")
        base = re.sub(r"\.(called|call_count|assert_called.*)$", "", spy)
        if not re.search(rf"{re.escape(base)}.*(?:called|assert_called|call_count)", test_text, re.S):
            hits.append(ScanHit(
                rule="spy-missing", severity="FAIL", file="<tests>", line=0,
                text=f"[{row.capability}] 矩阵声明 spy={spy}，但测试代码中无对应 called 断言",
                rationale="声称注入生效却无探针证据——接线可能只是存字段",
            ))
    return hits


def scan_all(src: Path, tests: Path, matrix: Path,
             expect_consumer: list[str]) -> tuple[bool, list[ScanHit]]:
    hits: list[ScanHit] = []
    hits += scan_reverse_fixation(tests)
    hits += scan_dead_store(src)
    hits += scan_unconsumed_capabilities(src, expect_consumer)
    hits += scan_spy_assertions(tests, matrix)
    ok = not any(h.severity == "FAIL" for h in hits)
    return ok, hits


# ---------------------------------------------------------------- 输出

def print_report(ok: bool, notes: list[str], hits: list[ScanHit]) -> None:
    print("# 行为接线门禁（wiring_gate）\n")
    for n in notes:
        print(f"- {n}")
    fails = [h for h in hits if h.severity == "FAIL"]
    warns = [h for h in hits if h.severity == "WARN"]
    if hits:
        print(f"\n## 反假绿扫描：FAIL {len(fails)} / WARN {len(warns)}\n")
        for h in hits:
            mark = "FAIL" if h.severity == "FAIL" else "WARN"
            loc = f"{h.file}:{h.line}" if h.line else h.file
            print(f"- [{mark}/{h.rule}] `{loc}` — {h.text}")
            if h.rationale:
                print(f"    → {h.rationale}")
    print()
    print(f"> 判定：{'PASS' if ok else 'FAIL'}。退出码 0=通过，1=有 Blocker。")
    print("> 铁律：只认真实执行的退出码与接线扫描，不接受任何文本形式的'已通过'声明。")


# ---------------------------------------------------------------- CLI

def main() -> int:
    ap = argparse.ArgumentParser(description="conductor 行为接线门禁（反假绿）")
    sub = ap.add_subparsers(dest="cmd")

    def add_verify_args(p):
        p.add_argument("--matrix", required=True, help="接线验收矩阵 md 路径")
        p.add_argument("--cwd", default=".", help="验证命令执行目录（项目根）")
        p.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="单命令超时秒数")
        p.add_argument("--evidence-out", default="", help="机器证据落盘路径（json）")

    pv = sub.add_parser("verify", help="执行矩阵中的验证命令，只认真实退出码")
    add_verify_args(pv)

    ps = sub.add_parser("scan", help="静态反假绿扫描（默认严格）")
    ps.add_argument("--path", default="src", help="生产源码根")
    ps.add_argument("--tests", default="tests", help="测试根")
    ps.add_argument("--matrix", default="", help="接线验收矩阵（用于 spy 交叉核对）")
    ps.add_argument("--expect-consumer", action="append", default=[],
                    help="显式声明应有消费者的能力类名（可重复）；定义即终点则 FAIL")
    ps.add_argument("--format", default="text", choices=("text", "json"))

    pc = sub.add_parser("check", help="S5 总门禁 = verify + scan（全严格）")
    add_verify_args(pc)
    pc.add_argument("--path", default="src")
    pc.add_argument("--tests", default="tests")
    pc.add_argument("--expect-consumer", action="append", default=[])

    if len(sys.argv) > 1 and sys.argv[1] not in ("verify", "scan", "check", "-h", "--help"):
        sys.argv.insert(1, "check")
    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return 2

    cwd = Path(getattr(args, "cwd", ".")).resolve()
    matrix = Path(getattr(args, "matrix", "")).resolve() if getattr(args, "matrix", "") else Path()

    notes: list[str] = []
    hits: list[ScanHit] = []
    ok = True

    if args.cmd in ("verify", "check"):
        evidence = Path(args.evidence_out).resolve() if getattr(args, "evidence_out", "") else None
        vok, vnotes, _ = verify_matrix(matrix, cwd, args.timeout, evidence)
        notes += vnotes
        ok = ok and vok

    if args.cmd in ("scan", "check"):
        src = Path(getattr(args, "path", "src")).resolve()
        tests = Path(getattr(args, "tests", "tests")).resolve()
        sok, hits = scan_all(src, tests, matrix, getattr(args, "expect_consumer", []))
        notes.append(f"{'PASS' if sok else 'FAIL'} — 静态反假绿扫描：{len(hits)} 条命中")
        ok = ok and sok

    if args.cmd == "scan" and args.format == "json":
        print(json.dumps({"ok": ok, "hits": [asdict(h) for h in hits]}, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    print_report(ok, notes, hits)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
