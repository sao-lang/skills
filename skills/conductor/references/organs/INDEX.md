# 内部器官索引（单技能打包）

> WorkBuddy 只安装 `conductor` 一个 skill。下表 14 个器官是**内部能力**，文档位于 `organs/conductor-*/ORGAN.md`，不单独注册为 skill。
> 用户只提出某个单点能力时，直接读对应 `ORGAN.md` 执行，不必走完整 S0–S5；完整开发需求才由 `conductor/SKILL.md` 按器官总线调度。

| 器官 ID | 文档路径 | 单独触发词 | 核心输出 |
|---|---|---|---|
| `brainstorm` | `organs/conductor-brainstorm/ORGAN.md` | 拷问设计、需求不清、规格、change-contract、覆盖矩阵 | 澄清问题、规格要点、六段契约、覆盖矩阵 |
| `plan` | `organs/conductor-plan/ORGAN.md` | 规划、执行图、路线、编排、下一步 | JSON 执行图 + mermaid + `plan_run.py` 状态机 |
| `debug` | `organs/conductor-debug/ORGAN.md` | 报错、行为不符、根因、最小复现 | 根因链 + 复现 + 回归要求 |
| `impact` | `organs/conductor-impact/ORGAN.md` | 影响面、波及范围、改哪里影响谁 | 调用方 + 建议测试草稿（须核实） |
| `ledger` | `organs/conductor-ledger/ORGAN.md` | 别漏需求、台账、勾销、断点 | 承诺台账 + check 门禁 |
| `memory` | `organs/conductor-memory/ORGAN.md` | overview、会话记录、经验沉淀、回写 | L0 主文件 + `.details.md` + 回写草稿 |
| `tdd` | `organs/conductor-tdd/ORGAN.md` | 写测试、RED-GREEN、验证命令、编码规则 | 红绿证据 + `verify.py` |
| `review` | `organs/conductor-review/ORGAN.md` | 评审、代码审查、代码考古、PR 复盘、新人可懂度 | 独立评审 + review gate + 审计结论 |
| `subagent` | `organs/conductor-subagent/ORGAN.md` | 派子代理、并行任务、批量调研 | 任务 brief + 派发与复核 |
| `git` | `organs/conductor-git/ORGAN.md` | 提交、发版、release、CHANGELOG、回滚 | 提交纪律 + 发版清单 |
| `sdd` | `organs/conductor-sdd/ORGAN.md` | SDD、spec-kit、speckit、specify、规范驱动 | `specs/NNN-feature/{spec,plan,tasks}.md` + 追溯链核对 |
| `simplify` | `organs/conductor-simplify/ORGAN.md` | 精简、简化代码、重构整理、去重复 | 快查判据结论 + refactor commit + 重跑证据，或"未命中" |
| `cost` | `organs/conductor-cost/ORGAN.md` | 成本、花费、积分、预算、账单 | `.conductor/costs/<sid>.json` + 分阶段 token 账单 + 预算对比 |
| `sync` | `organs/conductor-sync/ORGAN.md` | 同步、安装、更新 conductor、完整性测试 | 单技能同步 + 三测试 |

## 减负入口（少读文档）

- **`scripts/route.py`**：S1 路由卡编译器。喂语义三问结论 + 客观信号 → 输出 1.5k 卡（场景/路径/档位/器官链/省掉/脚本/门禁）；`--explain` 可直接贴进声明，`-h` 看信号表。**默认用它代替读 `planning-core.md`+`cost-tiers.md`+`organ-registry.md`+`scenarios.md`（省 ~47.5k 字符）**；复杂场景链/规则冲突才回退读文档（文档是判据真相源）。
- **`organs/conductor-plan/scripts/plan_run.py verify-cards`**：校验 `action-cards.json` 里动作→文档切片的行号未越界。`next` 返回的 `action_card.read:[{file,lines,why}]` 让执行期只读行号切片，不读整份器官文档。

## 调用纪律

1. **名字即路由**：用户说 `plan` / `review` / `debug` 等器官名或触发词，直接读上表文档；不要把器官当成独立 skill 去加载。
2. **文档内相对路径**：器官 `ORGAN.md` 里的 `./references/...`、`./scripts/...` 相对该器官目录；跨器官 `../conductor-X/...` 相对 `organs/`；指向 conductor 本体的脚本用 `../../scripts/...`。
3. **门禁仍归 conductor**：器官只给结论和证据，是否放行、是否进入下一阶段仍由 `conductor/SKILL.md` 的硬门禁决定。
4. **单入口安装**：同步脚本只复制 `conductor/` 一个目录；全局 `~/.workbuddy/skills/` 下不再出现 `conductor-*` 平级目录。
