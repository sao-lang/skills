# 会话记录（两-tier，省 token）

> **主文件只放 L0（≤8 行）+ 改码时的 review 章节**；环境、L1 摘要、决策、证据、变更清单进 `.details.md`。
> 续接**只读主文件**；需要历史细节才按路径打开详情。禁止把整份历史灌进上下文。

## 文件结构

```
.conductor/overviews/YYYY-MM-DD/<sid>-<主题>.md            ← 主文件：L0 + review 章节
.conductor/overviews/YYYY-MM-DD/<sid>-<主题>.details.md    ← 详情：L1/L2（按需打开）
```

`sid` 来自 `.conductor/session.json` 的 8 位短 hash；同会话 append，换任务 `--new-session`。conductor 产物全部收在 `.conductor/` 内分类存放（布局说明见 `.conductor/README.md`，overview_path.py 首次使用自动生成），禁止在项目其他位置落文件。

## overview 纪律（硬规则，违反 = 未完成）

1. **一个 sid 只允许一个主文件**：新主题追加为主文件的新章节（`## <新主题>`），要分开就显式 `--new-session` 换 sid；禁止同 sid 再造第二个无后缀文件。
2. **附属内容只用注册后缀**：详情/独立 review/问题清单等附属文件必须命名为 `<任意>.<后缀>.md`，后缀只限 `.details` / `.review` / `.review2…N` / `.questions` / `.debts` / `.changes`；无后缀的 `<sid>-*.md` 就是主文件，没有第三种形态。
3. **子代理产出回写主 overview**：独立 review 报告内嵌主文件 `## 独立 review 报告` 章节，不单独落盘；确需落盘的用注册后缀。
4. **路径只认脚本返回值**：overview 文件路径一律以 `overview_path.py` 返回的 `path` 为准，禁止手拼；台账/基线/契约同理按 `.conductor/` 分类落位。
5. **随时自查**：`overview_path.py --project-root . --audit` 列出同 sid 多主文件违规，非空则先收敛再继续。

## 主文件模板（默认只有这一段）

```markdown
# 会话摘要：<主题>

## L0 索引卡（≤8 行）
- 场景 / 路径 / 档位：<...>
- 当前闸门：<未过门禁 + 缺口数 | 全绿>
- 产物：<路径，无则"无">
- 未完成：<≤3 条>
- 下一步：<断点必填，格式"阶段 + 动作 + 器官/命令"，例"S3 执行任务 T-003（plan_run next）"；SDD 模式"implement 执行 tasks.md 未勾销任务"；**收尾门禁全绿前禁止留空**——用户说"继续"时以此行恢复断点，见 SKILL.md 会话续接纪律>
- 省掉：<步骤 + 一句依据 + 可核对信号>   ← 例："省掉 TDD（无代码改动；diff 仅 docs/）"；review_gate 反向验证会核对

## 独立 review 报告        ← 仅改码场景；standard/full 内嵌，多轮用 ### Round N
- 结论：Blocker <N> / Should <N> / Nit <N>
- Findings：<文件:行号 + 后果 + 改法>
- Fix loop：<轮次与证据>

## 轻量复核（lite）        ← lite 档替代上节，review_gate --lite 校验
- 档位: lite
- Blocker = 0
- 意图一致：<文件:行号>
- 边界与错误：<文件:行号 或"无新增风险"+依据>
- 证据：verify.py 退出码 0；source_purity 退出码 0

## 详情
- <同名>.details.md（需要历史决策/证据/变更清单时再读）
```

## 详情模板（`.details.md`，按需写、按需读）

```markdown
# 详情：<主题>
## 环境
- 日期 / 项目 / OS / 运行时 / Agent
## L1 摘要（≤6 条）
1. ...
## 关键决策（≤5 条）
- 决策 — 理由（否决也记一行，防重复踩坑）
## 验证证据
- <命令> — 退出码 <N> / 覆盖率 <X%>
## 变更清单（≤15 行）
- <路径:行号> — <摘要>
## 未完成项与下一步（完整）
- <...>
```

## 记什么 / 不记什么

- **记**：诉求与决策、带状态的问题（已解决/待跟进/已否决/环境阻断）、产物路径、验证证据、未完成项。
- **不记**：闲聊、未采纳未落实的调研过程、试错命令、重复状态复述、大段器官输出（用路径引用）。
- 判定："会影响项目后续或下次会话吗？" 否 → 不记；是 → 只记结论与证据。

## 加载协议

1. S0 跑 `../scripts/overview_path.py` 定位主文件；`action=append` 追加，`create` 新建。
2. 只读 L0；需要历史决策/验证细节 → 打开 `.details.md`；再需要才进其他 `.xxx.md`。
3. 详情 >30 行才再拆独立文件，主文件只留一行路径。
4. review 报告必须内嵌主文件（门禁要求），不拆成 `.review.md`。

## 纪律

- 脱敏：密钥/token/PII 不写。
- 证据化：命令 + 退出码 / 覆盖率数字，禁止"测试通过"空话。
- 追加不覆盖：同会话多轮叠加时间戳小节，同步更新 L0 的闸门/未完成项/下一步。
- 状态文件：`.conductor/session.json` 只存 `sid`；`.conductor/ledgers/commitment-ledger.json` 紧凑存，详情用 `commitment_ledger.py show` 看；两者均自动加入 `.gitignore`（overviews 与 contracts 跟踪入版本库）。
