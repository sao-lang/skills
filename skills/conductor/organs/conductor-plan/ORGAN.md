---
name: conductor-plan
description: 通用的路径规划与编排器官（流程图引擎 + 执行状态机），已吸收原 conductor-router 的场景判定与头脑风暴的 plan 步骤展开能力。收到任务需要解析成清晰执行路径时加载——开发/生活/业务/决策/学习/排查等场景通用；分析意图与上下文，不清楚就澄清等待输入，输出带循环/分支/重试/空转防护、原子动作级指令、全路线枚举的 JSON 执行图 + mermaid，并用 plan_run.py 状态机按路线逐步受控推进（跳步/无证据/超预算机器阻断）。被 conductor 调用时用其 01-routing/execution-graph-adapter.md 接入 15 场景，单独使用时按通用模板规划。
---
> **内部器官文档**：本文件不是独立安装的 skill，而是 `conductor` 的内部能力。由 `conductor/SKILL.md` 或 `references/organs/INDEX.md` 按名字读取执行；门禁与放行仍归 conductor。


# conductor-plan · 路径规划器官

> **器官类型**：规划 + 编排（蓝图设计 + 受控执行） —— 输入用户原句 + 上下文 → 输出完整执行图（JSON + mermaid + 路径枚举）→ `plan_run.py` 按路线逐步推进。
> 通用流程图 + 编排引擎：把任意任务解析成“每步做什么、谁做、怎么算完成、下一步是什么、出错走哪条路”的图，并强制 AI 只按 `plan_run.py next` 返回的节点执行。
> 单独用 = 通用规划/编排器；被 conductor 调用 = 接入 15 场景模板的开发编排器。

## 输入
- 用户原句（可能夹杂闲聊/杂务/回指）
- 上下文：对话历史、overview、指定文件、目录事实、历史执行图
- 模式：`standalone`（默认，通用）或 `conductor`（被 conductor 调用）

## 输出（严格结构）
- **execution-plan.json**：完整执行图（schema 见 `references/execution-graph-schema.md`）——叶子必须是原子动作（command + exit_check），`paths[]` 枚举全部路线
- **mermaid 图**：给用户看的可视化（`plan_validate.py --mermaid`）
- **声明**：目标 / 模式 / 节点数 / 路线数 / 关键分支 / 置信度 / 假设 / 省掉 / “错了请说”
- **execution-state.json**：编排状态（`.conductor/execution-state.json`，由 `plan_run.py` 维护，落本地 gitignore）

## 执行（六步管线）
1. **事务分类**：分清任务相关 / 环境杂务 / 闲聊 / 外部操作 / 历史回指，只把任务画进图。
2. **意图分析**：四问（产出物 / 对象 / 约束与习惯 / 信息够不够）→ 匹配模板。
2.5 **扫反例库**：规划前扫 `references/cases.md`（真实失败案例），避免重犯同类错误。
3. **澄清循环**：信息不足 → 一次问清 frontier（≤5 项，给候选）→ **等待用户输入**；<0.5 置信度禁止出图。
4. **拓扑推导**：按依赖排序（生产者先、销毁后、闸门内联、失败路径显式、改码必带验证）。
5. **步骤展开**：始终完整展开到**原子动作级**——叶子节点必带 `atomic=true` + `command`（命令/文件/判断）+ `command_type` + `exit_check`（判据+证据）+ `next`（下一步）；skill 粗节点填 `route_ref` 指向 `atomic-actions.md` 模板，由 `plan_run.py expand` 自动展开。
6. **出图固化**：**线性图默认走 `plan_run.py scaffold`**——模型只写极简大纲（每步 label + skill/cmd+check），一条命令完成建图+展开+路线+校验+init，不读 schema/atomic-actions；**scaffold 校验失败或需要 loop/branch/parallel 复杂控制流时**才手工走本步管线：生成 JSON → `paths --inject` 枚举全路线 → `expand --inject` 展开原子动作 → `plan_validate.py` 校验（不过则修图重出）。
7. **编排执行**：`plan_run.py init --path <路线>` 选路线（scaffold --init 已含）→ 每步只读 `next` 返回 → 执行后 `done --evidence` 收口（**仅条件模板节点才需要 `start`**）→ 失败 `fail` 按 on_fail 路由；跳步/无证据/超预算机器阻断。`next` 附 `action_card`（brief + `read:[{file,lines,why}]` 文档切片）——执行该步只读切片行号，不读整份器官文档；改方法文档后跑 `plan_run.py verify-cards` 校行号。

详见 `references/planning-method.md`；模板见 `references/templates/`（generic / conductor）；习惯适配见 `references/habits.md`。

## 机器校验与编排
```bash
P="scripts/plan_run.py"; T="references/atomic-actions.md"
python "$P" paths --plan execution-plan.json --inject                 # 枚举全路线
python "$P" expand --plan execution-plan.json --templates "$T" --inject  # 展开原子动作
python scripts/plan_validate.py --plan execution-plan.json --mermaid   # 结构+原子性+路径覆盖校验
python "$P" init --plan execution-plan.json --state .conductor/execution-state.json
python "$P" next --state .conductor/execution-state.json               # 每步只读这里拿当前节点 + action_card 文档切片
python "$P" verify-cards                                               # 改方法文档后校 action-cards 行号有效
```
校验退出码 0 = 可交付；执行中 AI 严格按 `next` 返回的节点走，`done` 必须带 evidence；`action_card.read` 给出该步要读的 `file:lines`，只读切片。动作卡映射见 `references/action-cards.json`。
详见 `references/execution-graph-schema.md` 第五/八/九节；被 conductor 调用时另加载机体侧的 `01-routing/execution-graph-adapter.md` 第〇节。**S1 路由卡**由机体侧 `scripts/route.py` 生成（机器化的场景/路径/档位/裁剪判定），本器官负责其后的执行图编排。

## 降级
- 信息不足且用户未回应 → 停在 `ask`，**不出图**，禁止猜着画。
- 模板匹配不上 → generic 从零推导；图 >30 节点 → 拆 subplan 分层。
- 校验器不可用 → 人工按 schema 第七节核对，声明“未机器校验”。
- 模板库不可读 → 手填原子动作（command + exit_check + next），并在 overview 写「缺 atomic-actions 模板 / 影响=展开靠人工 / 降级=手写原子节点」。

## 与 conductor 的关系
- 被 conductor 调用时：加载 conductor 机体的 `references/01-routing/execution-graph-adapter.md`（场景适配层归 conductor 持有），ref 指向器官/脚本/门禁；图固化进 overview 执行图节，S1 声明引用。
- 单独使用时：加载 `templates/generic.md`，全动作类型可用，图存 overview 旁或用户指定。
- **规划 + 受控执行**：循环/重试/空转字段写进图；执行由 `plan_run.py` 状态机受控推进（本器官自带）。conductor 调用时与其 S0–S5 对齐——AI 每步只认 `next` 返回值，不自行解释图。

## 本器官自带（可独立工作）
- `ORGAN.md`：角色、I/O、六步管线、降级
- `references/execution-graph-schema.md`：图 DSL 契约（节点/边/控制流/校验规则 + 原子动作 + 路径枚举 + 执行状态）
- `references/atomic-actions.md`：11 器官原子动作模板库（`plan_run.py expand` 用）
- `references/planning-method.md`：通用规划方法
- `references/cases.md`：规划反例库（规划前必扫）
- `references/test-plan.md`：端到端效果测试方案 + 测试结果（黑盒子代理验证规划质量；改规划方法后应重跑）
- `references/templates/generic.md`：通用模板库（conductor 场景适配层在 conductor 机体的 01-routing/execution-graph-adapter.md）
- `references/habits.md`：用户习惯适配
- `scripts/plan_run.py`：编排状态机（paths 枚举 / expand 展开 / init-next-start-done-fail-status）
- `scripts/plan_validate.py`：结构 + 原子性 + 路径覆盖校验 + mermaid 生成
