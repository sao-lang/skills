# 执行图 DSL · 节点 / 边 / 控制流 / 动作类型

> 执行图是 conductor-plan 的唯一输出契约：机器可校验（JSON）、人可读（mermaid）、可执行（节点带动作类型与退出判据）。
> 设计目标：把任意任务（开发/生活/业务/决策/排查）解析成一张**明确每一步做什么、什么时候停、出错怎么办**的图。

## 一、顶层结构（JSON）

```json
{
  "version": "1.1",
  "goal": "<一句话目标>",
  "source": "user_request | context | habit",
  "mode": "standalone | conductor",
  "template": "generic.<type> | conductor.<scenario>",
  "confidence": 0.0,
  "assumptions": ["..."],
  "clarifications": ["..."],
  "tasks": [ { "id": "T1", "goal": "<原子任务目标>" } ],
  "nodes": [ <Node> ],
  "edges": [ <Edge> ],
  "paths": [ <Path> ],
  "budget": { "max_steps": 30, "max_retries": 3, "noop_limit": 2 },
  "meta": { "created": "...", "context_refs": [...], "habit_refs": [...] }
}
```

`paths[]`（v1.1 新增）是**路线枚举清单**：把从入口到终点的所有完整路径逐条列出，AI 每次只走其中一条，但所有路线在出图时已全部可见。详见第八节。

## 二、节点（Node）

```json
{
  "id": "n1",
  "kind": "action | tool | skill | research | think | ask | gate | branch | loop | retry | parallel | subplan",
  "label": "<人可读的一句话>",
  "action": "<命令式动作：调哪个工具+参数/读哪个文件/写什么内容/做哪个判断>",
  "atomic": true,
  "command": "<tool/action 必填：可直接执行的命令或写入内容；禁止'处理一下'>",
  "command_type": "command | file_read | file_write | judgment | question | gate_check",
  "inputs": ["<前置节点产出的契约>"],
  "outputs": ["<本节点产出的契约>"],
  "serves_task": "<仅 research/think 节点必填：本调研/分析服务于哪个原子任务；禁止跨任务借用>",
  "exit_criteria": "<怎么知道这步完成了——必须可判定>",
  "exit_check": { "kind": "exit_code | file_content | user_confirm | judgment", "expect": "<期望值>", "evidence": "<要留的证据>" },
  "next": "<默认后继节点 id；人类读者单看节点就知道下一步，与 edges 一致>",
  "on_fail": "ask | retry | abort | skip",
  "on_fail_next": "<失败时跳转的节点 id（on_fail=retry/skip 时必填）>",
  "budget": { "max_rounds": 3 },
  "ref": "<conductor 模式：场景号/器官名/脚本名>",
  "route_ref": "<conductor 模式：atomic-actions.md 的模板 id，如 brainstorm/S2-clarify；skill 节点必填>"
}
```

**v1.1 字段纪律**（治"图很粗、AI 自由发挥"）：
- `atomic=true` 的叶子节点：`command` + `command_type` + `exit_check` **必填**；`action` 必须是命令式（校验器查模糊词黑名单）。
- `skill` 节点（未展开前）：`route_ref` 必填，指向 `atomic-actions.md` 的模板；`plan_run.py expand` 用它把粗节点展开成原子动作子节点。
- 每个叶子节点尽量填 `next`——人读 JSON 时不必在 edges 里找后继；校验器检查 `next` 与 edges 一致（不一致 FAIL）。
- `on_fail=retry|skip` 必填 `on_fail_next`，失败路线不许隐式消失。

### 动作类型（kind）——固化的关键

| kind | 含义 | 谁执行 | 示例 |
|---|---|---|---|
| `tool` | 跑确定性工具/命令/script | 执行方（conductor 或 agent） | `python verify.py --lang python` |
| `skill` | 加载器官/专家能力 | 执行方 | `conductor-review` 独立评审 |
| `research` | AI 调研/读文件/查资料 | AI | 读 M6 文档、查 API 文档 |
| `think` | AI 分析/决策/权衡 | AI | 比对两个方案、判根因 |
| `ask` | 问用户，等待输入 | 用户 | “M5 是设计文档还是代码？” |
| `gate` | 门禁校验，不通过不能推进 | 执行方 | review_gate 退出码 0 |
| `action` | 通用动作（生活/业务等非开发） | 执行方/AI | 订机票、发邮件、采购 |
| `branch` | 条件分支（按判定表达式选路） | 执行方 | 测试通过? → 实现 : 修测试 |
| `loop` | 循环（带条件 + 最大轮次） | 执行方 | RED-GREEN 直到全绿 |
| `retry` | 重试（带触发条件 + 上限） | 执行方 | 失败重试 3 次再告警 |
| `parallel` | 并行（子节点无依赖） | 执行方 | 同时调研 A 和 B |
| `subplan` | 子图（嵌套执行图，复杂节点展开） | 执行方 | 子任务 = 另一张图 |

**纪律**：叶子节点（真正干活的）只能是 `tool / skill / research / think / ask / gate / action`；
`branch / loop / retry / parallel / subplan` 是控制节点，必须有子节点或指向边，不允许空转。

## 三、边（Edge）

```json
{ "from": "n1", "to": "n2", "type": "seq | cond | loop_back | retry | parallel", "label": "<条件/说明>", "guard": "<闸门：满足才走这条边>" }
```

- `seq`：顺序；`cond`：条件分支（label 写条件表达式，guard 写闸门）
- `loop_back`：循环回边（必须指向 loop 节点，且带 `budget.max_rounds`）
- `retry`：重试回边（指向 retry 节点，带上限，超限转 `on_fail`）
- `parallel`：并行分叉/汇合（配合 parallel 节点）。**独立任务允许只分叉不汇合**——若两条分支是完全独立的交付（如"落方案文档"与"改代码"各自收尾），不必强行汇合到同一节点；各分支有自己的终点即可。

## 四、控制流的表达范式

**循环**（TDD 的 RED-GREEN）：
```
n_loop(loop, max_rounds=5) → n_red(tool: 跑测试) → n_green(tool: 实现)
    → n_gate(gate: 全绿?) --否--> n_loop (loop_back)
                            --是--> n_next
```

**分支**（需求澄清分流）：
```
n_check(think: 产出物是代码?) → branch
    --是--> n_code(skill: 改码链)
    --否--> n_read(skill: 只读分析链)
```

**重试**（运维告警）：
```
n_backup(tool: 备份) → n_gate(gate: 成功?)
    --否--> n_retry(retry, max=3) --loop_back--> n_backup
    超限 → n_alert(tool: 告警) → abort
```

**空转防护**：每个循环/重试节点必须有 `exit_criteria` 和 `budget.max_rounds`；
执行方检测“连续 N 步 outputs 无变化 / gate 连续失败 / 节点被反复进入超过上限”→ 停下报 `stalled`，转 `ask` 用户。
图里必须显式标 `budget.noop_limit`（默认 2），否则校验器 FAIL。

## 五、状态（执行中，由 `plan_run.py` 维护）

节点状态：`pending | running | done | failed | skipped | blocked`。
执行图是静态蓝图；状态在 `.conductor/execution-state.json`（由 `plan_run.py` 写）跟踪，不污染图结构。

**执行状态文件结构**：

```json
{
  "plan": "conductor/场景4.json",
  "plan_hash": "<图的 sha256 前 8 位，防图改了状态没重置>",
  "active_path": "P1",
  "cursor": "n3",
  "node_states": { "n1": "done", "n2": "done", "n3": "running" },
  "evidence": { "n2": "verify.py rc=0" },
  "rounds": { "n_loop": 2 },
  "history": [ { "step": "n1", "action": "done", "at": "...", "evidence": "..." } ],
  "stalled": false
}
```

**推进铁律**（`plan_run.py` 强制）：
1. 只能 `next` 游标指向的节点；跳步执行 → FAIL（报 expected vs actual）。
2. 标 `done` 必须带 `evidence`（命令退出码/文件内容/用户确认），无证据 → FAIL。
3. 每个控制节点的进入轮次记入 `rounds`，超过 `budget.max_rounds` → `stalled=true` 并停。
4. 图被改过（`plan_hash` 不匹配）→ 状态作废，要求重新 `init`。
5. 结束条件：游标走到 active_path 的终点且所有节点非 `pending/running`。

## 六、conductor 模式 vs standalone 模式

| 维度 | standalone | conductor |
|---|---|---|
| 模板 | generic.*（生活/学习/业务/决策/排查…） | conductor.<场景号>（15 场景） |
| 动作类型 | 全类型（action 为主） | tool/skill/gate 为主，ref 指向器官/脚本 |
| 门禁 | 用户自定义 exit_criteria | 复用 conductor 硬门禁（规格确认/verify/review_gate） |
| 执行方 | agent 或用户自己 | conductor 状态机 |
| 输出去向 | overview 旁 / 用户指定 | overview 的执行图节，S1 声明引用 |

## 七、校验规则（plan_validate.py 实现）

1. 顶层必填：version/goal/mode/nodes/edges/budget
2. 每个节点必填：id/kind/label/action/exit_criteria；叶子节点 kind 合法
3. 边的 from/to 必须指向存在的节点；loop_back/retry 必须指向对应控制节点且有 budget
4. 每个 loop/retry 必须有 max_rounds 和 on_fail；branch 必须有 ≥2 条出边
5. 每个节点有 exit_criteria；budget.noop_limit 存在
6. 无孤儿节点（除入口外，每个节点有入边；除终点外，有出边）
7. mermaid 可生成（节点 label 转义、边 label 合法）
8. research/think 节点必须有 `serves_task`（调研归属，防跨任务借用）
9. 顶层含 `tasks[]` 时（多原子任务），每个 research/think 的 serves_task 必须指向存在的任务 id
10. **原子性**（v1.1）：`atomic=true` 的叶子必须有 command/command_type/exit_check；`action` 命中模糊词黑名单（处理一下/优化一下/看看/酌情/适当/等等）→ FAIL
11. **路径覆盖**（v1.1）：含 `branch` 的图必须有 `paths[]`；每条 branch 的每条出边必须被至少一条 path 的 steps 覆盖；每个叶子节点至少出现在一条 path 中；path 的 steps 相邻两节点必须有对应的边
12. **ref 绑定**（v1.1，conductor 模式）：未展开的 `skill` 节点必须有 `route_ref` 且指向 atomic-actions.md 中存在的模板 id
13. **next 一致性**（v1.1）：填了 `next` 的节点，该后继必须在 edges 中有对应 seq/cond 边；`on_fail=retry|skip` 必须有 `on_fail_next`

## 八、路径枚举（Path）

`paths[]` 是 AI 执行时的**路线清单**——出图时把所有可能走的完整路线列全，执行中 `plan_run.py next` 只允许沿 active_path 推进。

```json
{
  "id": "P1",
  "label": "主路径：规格确认 → TDD 全绿 → review 放行",
  "guard": "<走这条路的全局条件，如 full 档且首次开发>",
  "steps": ["n1", "n2", "n_br1", "n3", "..."],
  "terminal": "n_end",
  "is_happy": true
}
```

**枚举纪律**：
- 每个 `branch` 节点的每条出边（cond）对应至少一条 path；同一分支下的后续差异继续分叉成不同 path。
- 循环/重试在同一条 path 里用 `loop` 节点表示（不展开成无限多路径），`plan_run.py` 按 rounds 计数。
- 每条 path 必须给出 `guard`（什么条件走这条路）与 `terminal`（终点节点 id）。
- **完整性检查**：`plan_validate.py` 验证「所有叶子可达 ∪ 所有 branch 出边覆盖」；缺任何一条 → FAIL。这就是"所有路线都能列出来"的机器保证。

## 九、原子动作模板绑定（conductor 模式）

粗节点（skill 类）在图里只是**占位**；`plan_run.py expand --plan <图> --templates <atomic-actions.md>` 按 `route_ref` 把每个 skill 节点替换成模板里的原子动作子节点（自动接好 edges 与 paths）。

- 模板 id 形如 `brainstorm/S2-clarify`，定义在 `conductor-plan/references/atomic-actions.md`。
- 展开是幂等的：已有 `atomic=true` 子节点的 skill 节点跳过。
- 展开后的图重新跑 `plan_validate.py`，必须 PASS 才准执行。
