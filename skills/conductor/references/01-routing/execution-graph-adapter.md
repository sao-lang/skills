# conductor 适配模板（mode=conductor）

> 被 conductor 调用时加载：把 15 场景、S0–S5 阶段、器官/脚本/门禁映射为**可执行的**编排图。
> 核心引擎保持通用；本文件是“场景适配层”——把 conductor 的规定流程翻译成图。
> **v1.1**：skill 节点带 `route_ref` 指向 `../../organs/conductor-plan/references/atomic-actions.md` 模板；
> 出图后必须 `plan_run.py expand` 展开为原子动作、`paths` 枚举全路线、`plan_validate.py` PASS，
> 才准进入执行。执行期间 AI **只按 `plan_run.py next` 返回的节点走**，禁止自由发挥。

## 〇、编排器执行协议（硬约束，所有场景通用）

**精简协议（默认路径）**：线性流程**禁止手写图**——模型只写极简大纲（每步一行：`{"label":"..","skill":"模板ref"}` 指向 atomic-actions 模板，或 `{"label":"..","cmd":"要做什么","check":"tests|file|user|gate|command"}`），一条命令完成建图 + skill 展开 + 路线枚举 + 校验 + 状态 init：

```bash
python "$P" scaffold --inline '{"goal":"..","steps":[...]}' --plan .conductor/plan.json --init
```

退出 0 → 直接进下方执行循环；退出 1 → 按 `validate` 输出修大纲重跑。**只有 scaffold 校验失败或需要 loop/branch/parallel 复杂控制流时**，才读本文件后续章节与 schema/atomic-actions 手工出图。

出图与执行的完整闭环（手工出图 fallback 路径）——一步都不能省：

```bash
P="../../organs/conductor-plan/scripts/plan_run.py"; T="../../organs/conductor-plan/references/atomic-actions.md"
python "$P" paths --plan <图> --inject                          # ① 枚举所有路线并写回图
python "$P" expand --plan <图> --templates "$T" --inject        # ② skill 粗节点展开为原子动作
python ../../organs/conductor-plan/scripts/plan_validate.py --plan <图>      # ③ 校验：原子性 + 路径覆盖
python "$P" init --plan <图> --state .conductor/execution-state.json --path P1   # ④ 选路线，初始化状态
```

执行循环（每个节点；scaffold 出图后同样适用）：

```bash
python "$P" next --state .conductor/execution-state.json        # ⑤ 拿当前节点（只读游标，不跳步）
# 按返回的 command/action_text/exit_check 执行，拿到证据
# ★ next 附 action_card：{brief, read:[{file, lines, why, exists}]}
#   —— 只读 read 里的 file:lines 行号切片，不读整份 ORGAN.md/方法文档（省 token）
python "$P" done <节点> --evidence "<命令:退出码/文件内容/用户确认>" --state ...  # ⑥ 带证据收口
# 仅条件模板节点（带 when）才需要：python "$P" start <节点> --condition-no --state ...  显式跳过
# 失败：python "$P" fail <节点> --reason "<原因>" --state ...   # 按 on_fail 路由，超预算 stall
```

**动作卡**：`action_card.read` 的 file 相对 `conductor/organs/`，lines 是闭区间行号（如 `14-41`）。卡片缺失或 `exists=false` 时按节点的 `route_ref` 读对应器官 `ORGAN.md` 全文兜底。改了方法文档后跑 `python "$P" verify-cards` 校验行号未越界。

**四铁律**：① 只走 `next` 返回的节点，跳步 FAIL；② `done` 无证据 FAIL；③ 超 `budget.max_rounds` 自动 stall；④ 图被改（plan_hash 不匹配）状态作废重 init。
**路线切换**：`init --path P2` 换路线；执行中不能换（要换先 `--end` 或重 init 并声明原因写进 overview）。

## 一、场景 → 节点骨架映射（v1.1：skill 节点带 route_ref）

| 场景 | 路径 | 节点骨架（kind:ref → route_ref） |
|---|---|---|
| 1 初始化 | 改码 | research(查目录) → skill:brainstorm → tool:tdd.verify → skill:review → gate(收尾) |
| 2 架构设计 | 文档 | research(现状) → skill:brainstorm → ask(确认) → action(写设计文档) |
| 3 补充设计 | 文档 | research(读已有设计) → skill:brainstorm → ask(确认) → action(文档增量) |
| 4 新功能 | 改码 | skill:brainstorm → [subagent 条件] → loop(tdd: RED→GREEN) → git(commit 条件) → skill:review → gate |
| 5 迭代 | 改码 | 同 4，前置 research(现状) |
| 6 设计驱动重构 | 改码 | research(读设计) → skill:brainstorm → skill:impact → [subagent] → loop(tdd) → review → gate |
| 7 项目重构/迁移 | 改码 | tool:migration_ledger(建台账) → skill:impact → loop(tdd) → tool:commitment_ledger.check → review → gate |
| 8 解 bug | 改码 | skill:debug → skill:brainstorm(轻量契约) → research(最小复现) → loop(tdd) → review → gate |
| 9 拷问设计 | 只读 | research(读设计) → skill:brainstorm(拷问) → think(问题清单) → action(写 overview) → END |
| 10 理解代码 | 只读 | research(读代码) → skill:impact → think(代码地图) → action(写 overview) → END |
| 11 文档同步 | 文档 | research(扫签名) → action(改文档) → tool:verify(核签名) → gate |
| 12 门禁验收 | 验证 | tool:verify → tool:scan_gaps → tool:review_gate → gate(全绿?) |
| 13 测试补课 | 验证 | skill:tdd → loop(RED→GREEN) → skill:review → gate |
| 14 文档清理 | 清理 | gate(确认无消费者) → action(删除/归档) → action(写 overview) → END |
| 15 代码考古/审计 | 只读 | research(读代码/git) → skill:review(audit-archaeology 三节) → action(写结论清单) → END |

**skill 节点的 route_ref 绑定表**（出图时必须写入节点）：

| 场景链中的 skill | route_ref（展开模板） | 条件 |
|---|---|---|
| `skill:brainstorm`（澄清） | `brainstorm/S2-investigate` → `brainstorm/S2-clarify` | 所有 design/改码场景 |
| `skill:brainstorm`（大需求门禁） | `brainstorm/S2-coverage` | FR≥8/多模块/多场景/公共契约/"完整系统" |
| `skill:brainstorm`（规格固化） | `brainstorm/S2-contract` → `brainstorm/S2-contract-gate` | standard/full |
| `skill:tdd` | `tdd/RED` → `tdd/GREEN` → `tdd/REFACTOR` → `tdd/EVIDENCE` | 所有改码场景 |
| `skill:impact` | `impact/SCAN` → `impact/CHAIN` → `impact/LEDGER` | 跨模块/full/公共契约变更 |
| `skill:debug` | `debug/LOCATE` → `debug/ROOTCAUSE` | 场景 8 |
| `skill:review` | `review/DISPATCH` → `review/GATE` | standard/full；lite 用 gate --lite |
| `skill:git(commit)` | `git/STAGE` → `git/COMMIT` | 用户未说"先不提交" |
| `skill:ledger` | `ledger/INIT` → `ledger/CHECK` | 有隐含清单 |
| `skill:memory` | `memory/LOCATE` → `memory/RECORD` → `memory/DISTILL` | 全程；DISTILL 仅 standard/full |
| `skill:subagent` | `subagent/DISPATCH` | ≥2 独立任务 |
| `skill:sync` | `sync/VERIFY` | 改了 conductor 家族 skill 文件 |

> 一个 `skill:brainstorm` 节点可绑定**多个模板 id**（展开时按顺序生成子节点）；
> 条件不满足的模板靠 `when` 字段由 `plan_run.py start --condition-no` 显式跳过，不删除节点。

## 二、conductor 模式的节点 ref 对照表

| kind | ref 取值 | 说明 |
|---|---|---|
| `tool` | `verify.py` / `preflight.py` / `scan_gaps.py` / `source_purity.py` / `review_gate.py` / `commitment_ledger.py` / `migration_ledger.py` / `impact_analysis.py` / `removal_check.py` / `plan_run.py` | 脚本名，参数写进 command |
| `skill` | 11 器官名 | 器官名；**必须配 route_ref** |
| `gate` | `规格确认` / `失败测试先行` / `verify 退出 0` / `source_purity --strict` / `review_gate 退出 0` / `台账零未勾销` / `文档同步核对` / `removal_check 零残留` | conductor 硬门禁 |
| `ask` | `置信度<0.5` / `契约不符` / `设计问题未解决` | 停下问用户的点 |

## 三、conductor 特有的控制流（展开后形态）

**TDD 循环**（场景 4/5/6/7/8/13）：

```
loop(max_rounds=8, on_fail=ask)
  n_red(tool: tdd/RED) → n_gate1(gate: 失败原因=缺行为?)
  → n_green(tool: tdd/GREEN) → n_gate2(gate: verify 全绿?)
  → 未全绿 loop_back；全绿 → 下一节点
```

**review 返修循环**（所有改码场景 S5）：

```
skill:review(route_ref=review/DISPATCH → review/GATE)
  --Blocker>0--> think(转 finding 给执行者) → loop_back 到 tdd（最多 2 轮，连续 2 轮停下问用户）
  --Blocker=0--> skill:memory(沉淀) → END
```

**git 条件节点**：每任务 GREEN 后插 `skill:git(commit)`；用户说"先不提交"→ `start --condition-no` 跳过并写省掉声明。

**多场景链**：按 planning-method 第 3 步依赖排序，每段展开为 subplan，用 gate 衔接；销毁动作（场景14）排最后。

## 四、conductor 模式的门禁继承

1. **硬门禁不可裁剪**：规格确认、失败测试先行、verify 证据、source_purity --strict、review 门禁、overview L0——必须出成 gate 节点，且 `exit_check` 不可弱化。
2. **条件加载**：按 cost-tiers 第三节判——跳过项写成 `when` 条件模板经 `start --condition-no` 显式跳过（保留节点 + 省掉声明），不删除节点。
3. **档位映射**：lite/standard/full 影响节点的 `budget` 与 gate 深度，写进图的 `meta`。
4. **ref 校验**：ref 必须是第二节表里存在的脚本/器官/门禁名；`route_ref` 必须是 atomic-actions.md 里存在的模板 id；`plan_validate.py` 两项都查。

## 五、执行图与 S1 声明 / 状态文件的关系

- S1 声明 = 图的摘要（场景/路径/档位/省掉/active_path）
- 执行图 = 每步动作的完整蓝图（唯一真相源）
- `.conductor/execution-state.json` = 执行游标与证据（由 `plan_run.py` 维护，图不改）
- 图固化进 `.conductor/overviews/` 执行图节；状态文件按 `.conductor/README.md` 自动 gitignore
- 执行中 AI **只读 `plan_run.py next` 的返回**，不自行解释图；这正是“严格按路线执行”的机制保证
