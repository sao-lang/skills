---
name: conductor
description: 通用 AI 开发工作流主控 skill：开发/重构/迁移/修bug/项目初始化/架构设计/拷问代码或设计/代码库理解/代码考古·审计/文档同步/门禁验收/测试补课/文档清理等工作流。入口只做分级路由与门禁索引，方法论细节按需懒加载。
---

# conductor · 开发工作流机体

一个入口，11 个内部器官（`organs/conductor-*/ORGAN.md`），共享参考在 `references/`。铁律：**器官给结论和证据，conductor 才放行**；本文件只管分级路由与门禁索引，细节按需懒加载。

## 触发后第一件事：判定档级（默认就低，防 token 浪费）

| 档 | 判据 | 动作 |
|---|---|---|
| **L0 直通** | 单点问答/解释/看一眼代码/≤3 文件的小修 | 直接做。不跑脚本、不出图、不建 overview、不路由；只守三条铁律 |
| **L1 器官直读** | 用户点名单点能力 | 只读对应 `ORGAN.md` 执行，不走完整流程、不先读索引 |
| **L2 完整流程** | 多模块开发/重构/迁移/初始化等真工程任务 | 才走下方"编排"，跑 overview 与 route 脚本 |

执行中变复杂可随时升级 L2（补一条声明即可）。**禁止对小任务跑 route.py / overview_path.py / 出执行图**。用户只想要方案讨论时，停在澄清与设计，不自动进改码。

**L1 映射**：拷问/规格→brainstorm · 规划→plan · 报错→debug · 影响面→impact · 台账/技术债→ledger · overview/沉淀→memory · 测试→tdd · 评审/审计→review · 派发→subagent · 提交/发版→git · 安装同步→sync。映射歧义才查 `references/organs/INDEX.md`。

## L2 编排（仅真工程任务）

1. `scripts/overview_path.py --project-root . --topic "<主题>"` 定位 overview；主文件 ≤8 行，默认不读详情。
2. `python scripts/route.py ... --explain` 出路由卡贴进 S1 声明（参数跑 `-h`；退出码 2=置信不足，问用户）。器官链/门禁/省掉依据都在卡里，**不预读** organ-registry/scenarios/cost-tiers。
3. **出图用 scaffold，禁止手写图**：写极简大纲（每步一行 `{"label":"..","skill":"模板ref"}` 或 `{"label":"..","cmd":"..","check":"tests|file|user|gate"}`）→ `plan_run.py scaffold --inline '<大纲JSON>' --plan .conductor/plan.json --init`（一条命令：建图+skill 展开+路线枚举+校验+init）。**执行循环**：`next` → 执行 → `done --evidence`；`next` 附 action_card 切片，只读切片不读整份器官文档；仅条件节点才 `start --condition-no`。scaffold 校验失败或需 loop/branch 复杂控制流，才读 execution-graph-adapter.md 与 schema 手工出图。
4. **standard/full 的实现步骤默认派发独立子代理**（自包含 brief：目标+相关切片内容+证据要求），主会话只收 done 证据——防止主上下文随代码量线性膨胀；强交互步骤或单文件小改可直做并声明"省掉派发"。

成本档位 lite/standard/full 由 plan 判定（route 卡已给档位与省掉依据）；每个跳过写"省掉"+依据，禁止静默跳过。

## 三条铁律（始终生效）

1. **规格未确认不动手**。
2. **无可核对证据（命令+退出码/行号）不标完成**；裸"done/完成"不算。
3. **真实环境优先**：不写 fake 冒充 adapter；环境缺失登记「环境阻断」，禁改断言造假绿。

## 收尾门禁

L2 改码/交付类任务**读 `references/03-gates/hard-gates.md`**：过程纪律进入执行前过一遍；收尾门禁收尾前逐条过（接线 wiring_gate、verify 覆盖率、review_gate、source_purity、台账 strict、删除核对、文档同步、最小完整变更、收尾汇报三节）。证据口径唯一真相源：wiring_gate > verify > review_gate（措辞仅为辅证），文本证据一律不放行。只读类任务免门禁，结论沉淀进 overview 即可。

## 参考

- 脚本入口总表（preflight/env_probe/verify/review_gate/impact_analysis/commitment_ledger/migration_ledger + 器官分流清单）见 `references/01-routing/skill-matrix.md`；参考文档索引见 `references/05-meta/README.md`。
- 外部 skill/环境缺失必须显式降级并写「缺失 X / 影响 Y / 降级 Z」，禁止静默跳过。
- 安装/更新与完整性测试归 sync 器官：`organs/conductor-sync/scripts/sync-global.py` + 三测试。
