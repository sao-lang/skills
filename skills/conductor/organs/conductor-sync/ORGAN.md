---
name: conductor-sync
description: conductor 的统一安装与完整性内部器官。用户说"同步/安装/更新 conductor""装到智能体里"或改完 skill 需要落全局时读取：只把项目 conductor/ 单技能包复制到智能体全局目录，清理旧平级 conductor-* 目录，并跑契约/效果/单一真相源三测试验证接线完好。
---
> **内部器官文档**：本文件不是独立安装的 skill，而是 `conductor` 的内部能力。由 `conductor/SKILL.md` 或 `references/organs/INDEX.md` 按名字读取执行；门禁与放行仍归 conductor。


# conductor-sync · 统一安装与完整性器官

> **器官类型**：安装同步（装机与质检车间） —— 输入项目 skills/ → 输出同步清单 + 完整性三测试计数
> conductor 机体的"装机与质检车间"：项目 `skills/` 是唯一真相源，全局安装是复制副本；
> 本器官负责**统一安装/更新全家 skill** 并验证副本与接线没被改坏。

## 输入

- 项目 `skills/` 目录（唯一真相源，conductor + conductor-* 同级家族）
- 目标全局目录 `~/.workbuddy/skills/`

## 输出

- 同步清单：每个 skill 复制了哪些文件、全局有哪些"源已删"的多余文件（需人工确认后删除）
- 完整性证据：organ_contract / organ_effect / script_parity 三测试的通过计数（如 39/39、15/15、18/18）

## 执行

1. **同步**：`python ./scripts/sync-global.py`（默认只同步 `conductor/`；`--prune-legacy` 清理旧平级器官目录；`--all` 同步仓库根全部 skill；`--dry-run` 只列差异）。
2. **自升级检测**：`python ./scripts/sync-global.py --check`——只读对比源与全局的文件差异 + VERSION，有漂移退出 1 并输出两边版本与差异数；用户说升级/更新 conductor，或会话行为与文档疑似不符时先跑本检测。
3. **自升级流程**：漂移确认 → 三测试全绿 → `sync-global.py` 同步 → 汇报版本变化。**结构性改动（器官增删/门禁变更）须 bump 项目 `conductor/VERSION` + roadmap 记轮次**，禁止跳过测试直接同步、禁止静默自改。
4. **反思升级（skill 自我改进）**：复盘真实会话中 skill 的缺点并改正——采集证据池 → 四层指标分类（trigger/trajectory/outcome/economics）→ 最小改动 → 三关测试（含**旧版 vs 候选版对照重放**）→ **分级审批合并**（补漏/笔误自动合并；改判据用户确认；放宽门禁/删机器件/改铁律/品味类必须用户逐条拍板）。五步闭环、候选池与效果跟踪见 `./references/reflect-method.md`；触发：用户点名反思/复盘，或单会话同类摩擦 ≥2 次收尾自动提议。一次 ≤5 条改动，无实例的条目进 `./references/reflect-backlog.md` 候选池。
2. **验证**：依次跑三测试，全绿才算"已同步且健康"——
   - `python ./scripts/organ_contract_test.py`（接线/契约/自包含）
   - `python ./scripts/organ_effect_test.py`（真实输入→输出冒烟）
   - `python ./scripts/script_parity_test.py`（shim 不漂移）
3. **清理 stale**：同步输出里的"全局多余"文件，逐个确认后删除，禁止盲删。

## 方法源

- `references/install-verify.md`（复制原则、stale 处理、三测试说明）

## 降级

- 全局目录不可写 → 列出差异清单交用户手动复制，禁止声称"已同步"。
- 任一测试失败 → 如实报告失败项与原因，禁止只同步不验证、禁止带病声明"更新完成"。

## 本器官自带（可独立工作）

- `ORGAN.md`：安装/验证流程与降级
- `references/install-verify.md`：安装与验证方法
- `scripts/`：`sync-global.py`（统一安装/更新）+ `organ_contract_test.py` / `organ_effect_test.py` / `script_parity_test.py`（完整性测试）+ `collaboration_skill_audit.py`（协作 skill 筛选审计）
