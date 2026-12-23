# SDD 五阶段执行法（conductor-sdd 方法源）

> 来源：ironforge SDD 工作流规范（GitHub Spec Kit 本地化，2026-12-01 落地）+ conductor 三铁律融合。
> 分工边界：里程碑级范围/进度归项目既有计划文档；功能级走本文件五阶段；结构性与验收强制归**项目门禁**（make gate / make smoke / 等效命令），SDD 不替代。

## 1. specify

产物 `specs/NNN-feature/spec.md`，NNN 顺序编号（读既有 specs 目录续号）。

- 澄清用 frontier 法一次问完（`../conductor-brainstorm/references/spec-method.md`）；假设显式列出
- 大需求（FR≥8/多模块/多场景/公共契约变更）跑覆盖矩阵红队，红队结论记入 spec；**SDD 模式下不产独立覆盖矩阵文件，红队结果并入 spec.md**
- FR 句式：`FR-N: 系统 MUST [行为] [可观测结果]`；需求不明处标 `NEEDS CLARIFICATION` 并停下澄清，禁止带着未澄清项进 plan
- 每条 FR 填追溯表（见 §5）；标里程碑归属；超范围的功能点不写

## 2. clarify（条件强制）

spec 含任何 NEEDS CLARIFICATION → 必跑；澄清结果直接回写 spec 并去掉标记。

## 3. plan

产物 `specs/.../plan.md`。

- 技术栈沿用项目已定项，禁止借 plan 换栈
- 项目有 `.specify/memory/constitution.md`（或 AGENTS.md 派生）→ Constitution Check 逐条过并留结论
- 违反"简单优先"的设计必须在 plan.md 的 Complexity Tracking 节写明理由与被否决的更简方案
- `conductor-plan` 的执行图/plan_run.py 在 SDD 模式下退役；确需 loop/branch 复杂编排的非开发类子任务才回退 generic 模式

## 4. tasks

产物 `specs/.../tasks.md`。

- 每任务 `T-###` 必挂 FR 编号；无 FR 任务 = 违规，禁止勾选完成
- 测试任务强制且先写先失败（RED 前置）；标 `[P]` 的任务可并行派发（`conductor-subagent`）
- 任务顺序即实现顺序；implement 按 tasks 推进，不做 tasks 之外的改动（发现遗漏 → 回写 tasks 并声明）

## 5. 追溯表（核心，四环缺一即违规）

spec.md 内嵌：

```markdown
## Traceability
| FR | 任务 | 冒烟/功能点 | 自动化测试 | 状态 |
|---|---|---|---|---|
| FR-1 | T-001 | FP-N | tests/test_x.py::test_y | ☐ |
```

- specify 阶段：FR 的后两环**预判填入**（可改，不能空）；FP-N 即真实环境冒烟清单条目，追溯表就是冒烟文档——FP-N 含前置/入口命令/可判定断言（方法源 `../../references/02-engineering/smoke-testing.md`）
- implement 收工：逐行核对四环齐备 + **冒烟清单在真实环境逐条跑过并留证据**（命令→退出码→关键输出），全部 ☑ 才允许汇报完成；BLOCKED 的 FP 追溯链不闭合，对应 FR 不许标完成
- 该表在 SDD 模式下同时承担 wiring_gate（接线矩阵）与 coverage_check（覆盖矩阵）职责；机器件退役，如需机器复核可后补进项目 gate（先改项目 SDD 规范再动 tools）

## 6. analyze（可选但推荐）

`conductor-review` 只读跨查 spec/plan/tasks/constitution 一致性，输出矛盾清单逐条勾销（台账法，`conductor-ledger`）。

## 7. implement 与收尾

- 按 tasks 顺序执行；standard/full 派发子代理，主会话只收证据
- 每任务收口：`命令 → 退出码` 或 `文件:行号`；裸"完成"不算（铁律 2）
- 规格未确认（含未清 NEEDS CLARIFICATION）不进 implement（铁律 1）
- 真实环境验收以项目门禁为准：`make smoke` / `make gate` / 项目等效命令；mock 只用于开发迭代（铁律 3）
- 收尾汇报三节照常（hard-gates 第 12 条）：验收指标逐条结果 / 遗留清单 / 被否决方案

## 8. spec 最小骨架（项目无 .specify/templates/ 时用）

```markdown
# Feature Specification: <名称>
**Created**: <日期> | **Status**: Draft | **里程碑归属**: M-N
## User Scenarios & Testing
### User Story N - <标题> (Priority: P1)
**Independent Test**: <可独立验证方式>
**Acceptance Scenarios**: Given/When/Then
## Edge Cases
## Requirements
### FR-N: 系统 MUST ...
## Traceability
（§5 表）
## Success Criteria
```

## 9. 演进纪律

- 改 SDD 流程本身 → 先改本文件再动器官/模板，同一提交
- Spec Kit 升级覆盖项目模板时，核对定制条款（追溯表/测试强制/里程碑归属）是否保留，丢失按本文件回补
- 例外通道：小改动不开 spec，由 conductor 档级判定（L0/L1）
