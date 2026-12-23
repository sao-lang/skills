# 硬门禁（收尾前逐条过；改码/交付类任务适用）

> 本文件从 SKILL.md 迁出并融合 ironforge 门禁规范，**L2 任务开工前读"过程纪律"、收尾前逐条过门禁**，降低触发期 token 消耗。三条顶层铁律（规格未确认不动手 / 无证据不标完成 / 真实环境优先）常驻 SKILL.md。只读类任务（拷问/理解/考古/单点问答）免门禁。

## 逐条门禁

1. **编排纪律**：已出执行图的任务，`plan_run.py next` 是唯一的下一步来源——禁止跳过游标、禁止凭记忆执行、禁止改图后沿用旧状态（plan_hash 不匹配会阻断）；**`done` 的 evidence 必须可核对**（`pytest -q → exit 0` / `file.py:123` / `user-confirmed: ...` / `N passed`），裸 `done`/`完成` 文本一律拒绝（2026-11-24 收紧）；确需降级用 `--evidence-unsafe --unsafe-reason "<≥8字>"` 并写入执行状态留痕；条件模板不满足用 `start --condition-no` 显式跳过并写省掉声明。
2. **大需求覆盖门禁**：命中 FR≥8 / 多模块 / 多场景 / 公共契约变更 / "完整系统"时，S2 必建需求覆盖矩阵（需求原话→决策→FR→验收 四列），并跑 `coverage_check.py` 退出 0 + 一次模式切换红队复审（假设规格有漏，逐维找洞）；**未全勾销不进 S3**。治的是"生成模式前沿算不全、二次拷问才暴露漏洞"。
3. **overview 纪律**：路径只认 `overview_path.py` 返回值，禁止手拼；一个 sid 一个主文件，附属内容只用注册后缀（`.details/.review/.questions/...`）或内嵌章节；`--audit` 有违规先收敛再继续。conductor 产物全部落 `.conductor/` 分类子目录，禁止散落项目根或子目录。
4. **测试证据只认 `scripts/verify.py`**（2026-11-24 重构：真实解析覆盖率数值并强制阈值，命令含 `--cov` 字样不再算达标；`--dry-run` 返回 2 不作为证据）。写码后必跑 `organs/conductor-review/scripts/source_purity.py check`（fake 实现/动态类型/无注释占位，重构用 baseline + `--scope`；**默认严格**，绕过通道须 `--reason`，豁免理由 ≥8 字）。**分层测试矩阵（2026-12-23 新增，判据见 `organs/conductor-tdd/references/test-strategy.md` §6）**：单测+覆盖率（任何源码变更）；跨模块 diff（≥2 模块/目录）必加**集成测试**；env_probe `needs_real_env=true` 必加**真实环境测试**；公共契约/关键链路变更必加 **E2E**——跳过须声明省掉并留痕，review_gate 反向验证核对（跨模块 diff 无集成证据 = FAIL）。**注释完整性门禁（2026-12-23 新增）**：收尾前必跑 `organs/conductor-review/scripts/comment_gate.py --git`（或 `--files` 传变更清单）——变更源码文件的公开函数/类/导出符号缺 docstring/注释即退出 1 禁止收尾（测试文件跳过）；声明"补注释"而未跑本门禁 = 假完成。注释风格两禁区（未定义黑话/教学腔啰嗦）见 `coding-rules-common.md` §3.x，语义层由 S5 独立 review 核对。
5. **行为接线门禁（反假绿核心，2026-11-24 新增）**：改码交付前必过 `organs/conductor-review/scripts/wiring_gate.py check --matrix <接线验收矩阵> --path src --tests tests --cwd <项目根> --evidence-out <证据.json>`。**只认真实执行的 exit 0 与接线扫描，不接受任何文本形式的"已通过"**。`review_gate` 的措辞、`coverage_check` 的表格、`verify` 的字符串、`plan_run done` 的空字符串都不足以证明功能生效——历史教训：门禁全绿（12/12 + 独立 review Clean）却系统性假接（6 种死法 + 测试反向固化）。矩阵格式见 review 器官 `ORGAN.md`；退出 1 = 功能没真接上，禁止收尾。无矩阵的改码场景须在 overview 显式写"本变更无外部可观测行为（理由）"并降级留痕，否则按未验收处理。**SDD 模式例外**：命中 `conductor-sdd` 器官（`.specify/`/specs/ 用户点名 SDD）时，接线矩阵职责由 spec.md 追溯表（FR-N↔T-###↔FP-N↔test 四环逐行核对）承担，`wiring_gate.py`/`contract_check.py`/`coverage_check.py` 退役为 generic 备选；四环缺一即门禁失败。
6. **独立 review 门禁**：改码交付前必过 `scripts/review_gate.py`：standard/full 走独立子代理，lite 走 `--lite` 轻量复核；Blocker 未清零禁止收尾。`--waived` 已不再一键放行，须 ≥15 字具体理由并把豁免（理由/影响/复核人）写进 overview，否则 FAIL。
7. **台账门禁**：有隐含清单必建台账，`commitment_ledger.py check --strict` 退出 0 才准收尾；禁止刷状态、禁止静默跳过。
8. **真实环境优先 + 冒烟清单门禁（2026-12-23 强化）**：无环境不砍功能、不写 fake 冒充 adapter、不留无注释跨模块占位；环境缺失登记「环境阻断」，禁改断言造假绿。**S2 必须预写 FP-N 冒烟清单**（真实环境功能点+前置+入口命令+可判定断言，落 spec.md 追溯表或设计文档「验收方式」节；无清单不进 S3，防"写完再想怎么验"）。**收尾必跑 `scripts/env_probe.py` 探测真实环境与入口，冒烟清单逐条在真实环境执行**（真实 key/进程/DB/用户路径；mock/FakeLLM 只用于开发迭代不得替代），每条留证据三件套：`命令 → 退出码 → 关键输出片段`，逐条回写清单/overview 收尾三节——禁止只写汇总"冒烟通过"。清单未全 ☑（或 BLOCKED 已登记并经用户确认）禁止收尾。方法源：`../02-engineering/smoke-testing.md`。
9. **最小完整变更**：最小的是变更面不是 diff 行数；改契约同次删旧路径，禁新旧双轨；兼容层仅用户显式要求才建且必须带退出条件（登记进 change-contract Open 段，`source_purity.py` 双轨规则命中即卡）。
10. **该删没删 = 改动未完成**：有废弃语义（契约 Delta 含删除/替换动词）时 S2 过删除推导、待删项带符号名登记，S5 用 `removal_check.py` 核对残留；纯新增无废弃项只写一行"无遗留"留痕。触发判据见 `../01-routing/cost-tiers.md` 第三节——机器可判优先，跳过必须声明。
11. **文档与代码同等交付**：改公共契约/接口/架构决策 → 设计文档按 change-contract Affected 清单同步（或显式声明无影响）；未同步未声明 = Blocker，阻断收尾。**单一事实来源**：一个概念只允许一份权威文档；项目可建文档注册表（如 `docs/README.md`），未登记的新文档 = 门禁失败；文档描述了未实现的行为必须在文档头部标 `状态: 规划中`。**有 `docs/README.md` 注册表的项目，收尾前必跑 `organs/conductor-sdd/scripts/doc_gate.py`（注册表双向一致/头部元信息/重复标题/链接/篇幅/顶层目录申报）退出 0**；文档四类型/反重复/篇幅/生命周期纪律见 `../02-engineering/docs-management.md`。

12. **收尾汇报纪律（防报喜不报忧）**：收工汇报必须包含三节——①验收指标逐条结果（含不达标项）②未完成/遗留清单 ③被否决的方案与原因。完成与否由设计文档预写的验收指标判定，不以"看起来能跑"判定。

## 过程纪律（L2 任务全程生效，进入执行前过一遍）

- **Context First**：动工前先查项目 `docs/` 是否已有相关设计与规范，没有才允许新建。
- **独立判断（防迎合）**：先给出自己的独立结论，再对照用户意见；冲突时必须指出冲突点和依据；用户坚持后按用户决定执行，但必须落 ADR/overview 记录分歧。**聊天里的结论不算结论**——决策只有落进文档/ADR 才生效。
- **小步提交**：一个提交只做一件事；单次改动超过 10 个文件或跨 2 个里程碑范围必须拆分。
- **简单优先（2026-12-23 升级，吸收 ironforge 宪法 VI）**：能用 20 行说清的不写 50 行；先写最直白实现跑通，再考虑抽象；发现第二个做同样事情的模块停下来合并；不为"以后可能"加接口/基类/配置（有 ≥2 真实实现才允许）；新增第三方依赖必须在 plan/spec 写出"现有工具为什么做不到"；**违反简单优先的设计必须在 plan/spec 的 Complexity Tracking 节写明理由与被否决的更简方案**——写不出理由 = 过度设计，S5 独立 review 按「简化优先必查」逐条核 Blocker。
- **测试有效性（假绿防线）**：每个 `test_` 函数必须有真实断言且断言**业务效果**（输出内容/调用计数/状态变化），禁止只断言"不抛异常"；mock 只准放在边界层（如 FakeLLM），禁止 mock 被测逻辑本身；禁止 `pytest.skip`/`xfail`；断言禁用 `assert True`/`except: pass` 类空转。

## 证据口径唯一真相源（2026-11-24）

`wiring_gate.py`（功能是否真接上）> `verify.py`（命令实跑+覆盖率数值）> `review_gate.py`（独立审查，措辞仅为辅证）> `commitment_ledger.py`/`plan_run.py`（证据须可核对）。**文本证据（措辞/表格填字/PASS 字样/裸 evidence）一律不是放行依据**。

## 降级纪律

外部 skill / 环境 / 器官缺失必须显式降级并在 overview 写「缺失 X / 影响 Y / 降级 Z」，禁止静默跳过。
