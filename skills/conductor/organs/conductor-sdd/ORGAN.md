---
name: conductor-sdd
description: conductor 的 SDD（规范驱动开发）主干器官。项目存在 .specify/（或用户点名 SDD/spec-kit）时，功能级开发改走 specify→clarify→plan→tasks→analyze→implement 五阶段，产物落 specs/NNN-feature/，以追溯链 FR-N↔T-###↔FP-N↔test 取代接线机器件。
---
> **内部器官文档**：本文件不是独立安装的 skill，而是 `conductor` 的内部能力。由 `conductor/SKILL.md` 或 `references/organs/INDEX.md` 按名字读取执行；门禁与放行仍归 conductor。

# conductor-sdd · SDD 规范驱动开发器官

> **器官类型**：开发主干（骨骼） —— 在 SDD 信号命中的项目中，替换 conductor 默认 S0–S5 产物流，成为功能级开发的主干路线。
> 源头：ironforge `docs/规范/SDD工作流规范.md`（GitHub Spec Kit 本地化）。处置原则：**方法并入产物，机器不进开发主干**。

## 触发判据（conductor L2 判定后调用本器官）

命中任一即进 SDD 模式：
1. 项目根存在 `.specify/` 目录（spec-kit 已初始化）；
2. 用户点名 SDD / spec-kit / speckit / 规范驱动；
3. 项目存在 `specs/` 目录且用户要求延续其流程。

都不命中 → 不加载本器官，conductor 走默认 S0–S5，零影响。

## 五阶段与产物

```
S1 specify → S1.5 clarify(可选) → S2 plan → S2.5 tasks → S2.7 analyze(可选) → S3–S5 implement/收尾
```

| 阶段 | 产物 | 器官协作 | 强制要求 |
|---|---|---|---|
| specify | `specs/NNN-feature/spec.md` | 澄清法归 `conductor-brainstorm`（frontier 一次问完、假设明示、大需求覆盖矩阵红队），产物改为 spec.md | FR 用可验证句式（FR-N: 系统 MUST [行为] [可观测结果]）；不明处标 NEEDS CLARIFICATION；填追溯表；标里程碑归属 |
| clarify | spec 补充 | 同上 | spec 含未澄清项时升级为强制，澄清完才准进 plan |
| plan | `specs/.../plan.md` | `conductor-plan` 双模式（SDD 默认：写 plan.md；执行图/plan_run.py 退役为 generic 备选） | Constitution Check（有 constitution.md 时）逐条过；违反简单优先须写 Complexity Tracking |
| tasks | `specs/.../tasks.md` | `conductor-plan` | 测试任务强制（先写先失败）；每任务必须挂 FR 编号，无 FR 任务 = 违规 |
| analyze | 一致性报告 | `conductor-review`（只读） | 跨 spec/plan/tasks/constitution 找矛盾；建议项，spec 未澄清项未清时不得跳过 clarify |
| implement | 代码 + 测试 | `conductor-tdd` + `conductor-subagent`（standard/full 派发） | 按 tasks 顺序；收工走汇报三节 + 项目门禁（make gate / make smoke / 项目等效命令） |

## 追溯链（不可协商，替代 wiring_gate）

```
FR-N（spec.md）↔ T-###（tasks.md）↔ FP-N（冒烟脚本/功能点）↔ test_*.py::test_*
```

- specify：每条 FR 必须预判归属 FP-N 与测试文件（预判可改，不能空着）
- tasks：每任务挂 FR；implement 收工：Traceability 表逐行核对，四环齐备才允许汇报完成
- **SDD 模式下 `wiring_gate.py` / `contract_check.py` / `coverage_check.py` 退役为备选**（仅在无 `.specify/` 的 generic 流程使用）；追溯表承担接线矩阵与覆盖矩阵职责

## 产物纪律

- 权威产物在 `specs/`；`.conductor/` 只留 overview/台账等运行痕迹，**禁止把 change-contract 与 spec.md 双轨并存**（单一事实来源）
- 项目有 `.specify/templates/` 用项目模板；没有则用本器官 `references/sdd-workflow.md` 内嵌的最小骨架
- spec 与项目设计文档冲突：改 spec 并检查设计文档是否需更新；spec 不进文档注册表
- 小改动（改一行文案/修显性 bug）可不开 spec，判据归 conductor 档级（L0/L1 直通）

## 输入 → 输出

输入：用户功能描述 + 项目 constitution/templates（如有）+ 既有 specs 编号。
输出：`specs/NNN-feature/{spec,plan,tasks}.md` + 追溯表核对结论 + 各阶段证据（命令+退出码/行号）。

## 降级

- `.specify/` 缺失但用户点名 SDD → 只建 `specs/` 目录 + 内嵌模板，声明降级
- 项目无冒烟脚本（无 FP-N 落点）→ FP-N 环降级为"验收场景编号"写进 spec 追溯表，声明降级
- 模板被 Spec Kit 升级覆盖丢失定制条款（追溯表/测试强制）→ 按本器官文档回补

## 方法源

`references/sdd-workflow.md`（五阶段执行法 + spec/plan/tasks 最小骨架 + 追溯表格式）；
真实环境冒烟验收（FP-N 清单法）见 `../../references/02-engineering/smoke-testing.md`；
文档/文件管理方案见 `../../references/02-engineering/docs-management.md`（四类型/注册表/元信息/反重复/篇幅/生命周期），机器检查 `scripts/doc_gate.py`（有 docs/ 注册表的项目收尾前必跑，退出 0 才放行）。

## 本器官自带（可独立工作）

- `ORGAN.md`：触发判据、五阶段、追溯链、降级
- `references/`：sdd-workflow.md（五阶段方法源）
- `scripts/`：doc_gate.py（文档门禁：注册表双向一致/元信息/重复标题/链接/篇幅/顶层目录申报）
