# 原子动作模板库（conductor 模式专用）

> 供 `plan_run.py expand` 使用：执行图里的 `skill` 粗节点带 `route_ref`（如 `brainstorm/S2-clarify`），
> 展开时按本文件的模板替换成原子动作子节点，自动接好 edges。
> **每个模板 = 一个 `### <template_id>` 标题 + 紧邻的一个 JSON 块**（脚本按此格式解析，勿改结构）。

## 使用纪律

1. 模板是**默认动作**，展开时执行方可按本次上下文微调 `command` 的参数（文件/符号/主题），但**不得删 step、不得弱化 exit_check**。
2. `exit_check.kind` 只取四值：`exit_code`（命令退出码）/ `file_content`（文件内容断言）/ `user_confirm`（用户确认）/ `judgment`（带依据的判定，必须写 expect 的判据）。
3. 带 `when` 字段的模板是**条件模板**：不满足条件时 `plan_run.py expand` 生成 `skipped` 状态的占位节点（保留路线完整性，不删除）。
4. 所有模板的字段与 `execution-graph-schema.md` 第二节 Node 对齐；展开后重跑 `plan_validate.py` 必须 PASS。

---

### brainstorm/S2-investigate

```json
{"kind":"research","action":"先调查再开口：列目录、读相关文档与报错，把能自己查的查完","command":"ls <目标目录> && 阅读 <相关文档路径>","command_type":"file_read","exit_criteria":"已列出调查过的路径与关键发现","exit_check":{"kind":"file_content","expect":"至少 1 个已读路径 + 发现摘要","evidence":"overview 调查记录"},"on_fail":"ask","serves_task":"<当前任务 id>","atomic":true}
```

### brainstorm/S2-clarify

```json
{"kind":"ask","action":"一次问清整个 frontier（≤5 项，给 2-3 个候选），回述意图请用户确认","command":"向用户输出未决清单 + 候选选项，等待输入","command_type":"question","exit_criteria":"用户已确认关键未决项，或明示假设并允许推进","exit_check":{"kind":"user_confirm","expect":"用户回复确认/选项编号","evidence":"对话中的用户回复"},"on_fail":"ask","atomic":true}
```

### brainstorm/S2-coverage

```json
{"kind":"tool","action":"大需求：逐条抄用户原话建需求覆盖矩阵（需求→决策→FR→验收），模式切换红队复审后跑门禁","command":"python ../conductor-brainstorm/scripts/coverage_check.py --matrix <覆盖矩阵> --spec <规格>","command_type":"command","exit_criteria":"覆盖矩阵退出码 0，红队复审无漏项","exit_check":{"kind":"exit_code","expect":"0","evidence":"coverage_check.py rc=0 + 矩阵文件"},"on_fail":"retry","on_fail_next":"S2-clarify","when":"FR>=8 或 多模块 或 多场景 或 公共契约变更 或 用户说完整系统","atomic":true}
```

### brainstorm/S2-contract

```json
{"kind":"tool","action":"规格固化：从澄清输出抽取六段契约（Why/Delta/Invariants/Affected/Acceptance/Open），落 .conductor/contracts/，跑契约检查","command":"python ../conductor-brainstorm/scripts/contract_check.py --contract <契约路径>","command_type":"command","exit_criteria":"契约文件存在且检查退出码 0，Acceptance 灌入台账","exit_check":{"kind":"exit_code","expect":"0","evidence":"contract_check.py rc=0 + 契约文件路径"},"on_fail":"retry","on_fail_next":"S2-clarify","when":"standard 或 full 档","atomic":true}
```

### brainstorm/S2-contract-gate

```json
{"kind":"gate","action":"硬门禁：契约未生成或 contract_check 非 0 不进 S3","command":"确认 contract_check rc=0 且 Acceptance 已入台账","command_type":"gate_check","exit_criteria":"契约检查通过且台账已接 Acceptance","exit_check":{"kind":"exit_code","expect":"0","evidence":"contract_check rc=0 + commitment_ledger init rc=0"},"on_fail":"abort","atomic":true}
```

### tdd/RED

```json
{"kind":"tool","action":"写最小失败测试并跑出红；确认失败原因是缺该行为，不是环境/拼写","command":"python ../../scripts/verify.py <范围>","command_type":"command","exit_criteria":"verify 输出失败且失败原因=目标行为缺失","exit_check":{"kind":"exit_code","expect":"非 0 且原因匹配目标行为","evidence":"verify.py 输出片段"},"on_fail":"retry","on_fail_next":"tdd/RED","atomic":true}
```

### tdd/GREEN

```json
{"kind":"tool","action":"写最小实现让测试过；跑全量相关测试（不只单条）","command":"python ../../scripts/verify.py <全量相关范围>","command_type":"command","exit_criteria":"相关测试全绿，无 fake/mock 造假","exit_check":{"kind":"exit_code","expect":"0","evidence":"verify.py rc=0 + source_purity --strict rc=0"},"on_fail":"retry","on_fail_next":"tdd/RED","atomic":true}
```

### tdd/REFACTOR

```json
{"kind":"think","action":"保持绿的前提改善结构，不改行为","command":"改结构后重跑 verify","command_type":"command","exit_criteria":"重构后测试仍全绿","exit_check":{"kind":"exit_code","expect":"0","evidence":"verify.py rc=0"},"on_fail":"retry","on_fail_next":"tdd/GREEN","atomic":true}
```

### tdd/EVIDENCE

```json
{"kind":"gate","action":"S4 证据门禁：只认 verify.py 输出，裸跑测试框架不算","command":"python ../../scripts/verify.py <全量>","command_type":"gate_check","exit_criteria":"verify 全绿且 source_purity --strict 通过","exit_check":{"kind":"exit_code","expect":"0","evidence":"verify.py rc=0 + source_purity rc=0"},"on_fail":"abort","atomic":true}
```

### impact/SCAN

```json
{"kind":"tool","action":"跑影响面扫描：符号/文件/diff → 直接引用者","command":"python ../../scripts/impact_analysis.py --symbols <符号> --files <文件> --diff","command_type":"command","exit_criteria":"拿到直接引用者清单（含文件:行号）","exit_check":{"kind":"file_content","expect":"引用者清单非空或显式'无引用'","evidence":"impact_analysis 输出"},"on_fail":"ask","when":"跨模块 或 full 或 契约 Delta 含公共契约/接口变更","atomic":true}
```

### impact/CHAIN

```json
{"kind":"think","action":"连锁推演：对每个直接引用者再问'它的消费方会怎样'，推到二阶/三阶直至收敛；每阶标依据","command":"逐阶写出消费方与影响，未推演不得宣称核完","command_type":"judgment","exit_criteria":"每条影响链推到收敛或系统边界，每阶有源码依据","exit_check":{"kind":"judgment","expect":"每阶带 文件:行号 依据，末端标'收敛/边界'","evidence":"overview 影响面章节"},"on_fail":"ask","atomic":true}
```

### impact/LEDGER

```json
{"kind":"tool","action":"把影响面输出灌入承诺台账，后续逐条勾销","command":"python ../../scripts/impact_analysis.py ... | python ../conductor-ledger/scripts/commitment_ledger.py init --stdin","command_type":"command","exit_criteria":"台账 init 成功，无重复 id","exit_check":{"kind":"exit_code","expect":"0","evidence":"commitment_ledger init rc=0"},"on_fail":"abort","atomic":true}
```

### debug/LOCATE

```json
{"kind":"research","action":"定位现象：现象描述 + 收集证据（日志/复现/报错），不急着猜原因","command":"收集报错栈、日志、最小输入","command_type":"file_read","exit_criteria":"现象与证据已写入根因台账","exit_check":{"kind":"file_content","expect":"现象/证据两栏非空","evidence":"根因台账"},"on_fail":"ask","serves_task":"<当前任务 id>","atomic":true}
```

### debug/ROOTCAUSE

```json
{"kind":"think","action":"第一性原理：现象≠原因。逐层问为什么，区分症状/根因、手段/目标；构造最小复现验证假设","command":"对每条因果链写 假设/证据/结论，跑最小复现","command_type":"judgment","exit_criteria":"根因有复现支撑，因果链写进台账","exit_check":{"kind":"judgment","expect":"每个假设有证据或已被推翻，复现可稳定触发","evidence":"根因台账 假设/证据/结论"},"on_fail":"retry","on_fail_next":"debug/LOCATE","serves_task":"<当前任务 id>","atomic":true}
```

### review/DISPATCH

```json
{"kind":"skill","action":"派全新上下文子代理做独立 review：七维 + 接线四问 + 功能遗漏/断点，红队视角找反例","command":"派新子代理，brief 自包含 diff + 规格 + 完成标准","command_type":"judgment","exit_criteria":"收到新子代理报告（非复用旧报告），含 Blocker 分级","exit_check":{"kind":"file_content","expect":"报告含 Blocker/Should/Nit 与 文件:行号","evidence":"overview 独立 review 章节"},"on_fail":"retry","on_fail_next":"review/DISPATCH","when":"standard 或 full 档","atomic":true}
```

### review/GATE

```json
{"kind":"gate","action":"review 门禁：Blocker=0 才放行；有 Blocker → 返修后重派新子代理复审","command":"python ../../scripts/review_gate.py <报告>","command_type":"gate_check","exit_criteria":"review_gate 退出 0，Blocker=0","exit_check":{"kind":"exit_code","expect":"0","evidence":"review_gate rc=0"},"on_fail":"retry","on_fail_next":"tdd/RED","atomic":true}
```

### git/STAGE

```json
{"kind":"tool","action":"只暂存本任务精确文件，禁 git add -A/.; 提交前 status --short + diff --cached --stat 两步核对","command":"git add <精确文件列表> && git status --short && git diff --cached --stat","command_type":"command","exit_criteria":"暂存区只有本任务文件，两步核对通过","exit_check":{"kind":"file_content","expect":"暂存清单与任务变更清单一致","evidence":"git status/diff 输出"},"on_fail":"abort","atomic":true}
```

### git/COMMIT

```json
{"kind":"tool","action":"按 type(scope): 中文简述 提交，body 说为什么；hooks 失败修根因禁 --no-verify","command":"git commit -m '<type>(<scope>): <简述>' && git log --oneline -1","command_type":"command","exit_criteria":"提交成功，hash 记入 overview","exit_check":{"kind":"exit_code","expect":"0","evidence":"git log --oneline -1 + overview commit hash"},"on_fail":"abort","atomic":true}
```

### ledger/INIT

```json
{"kind":"tool","action":"S0/S1 采集隐含清单：机器能扫的自动扫，人只补语义；增量合并保留状态","command":"python ../conductor-ledger/scripts/commitment_ledger.py init --ledger .conductor/ledgers/commitment-ledger.json --from-modules <模块目录>","command_type":"command","exit_criteria":"台账建好，无重复 id","exit_check":{"kind":"exit_code","expect":"0","evidence":"commitment_ledger init rc=0"},"on_fail":"abort","atomic":true}
```

### ledger/CHECK

```json
{"kind":"gate","action":"S5 放行门禁：台账零未勾销，verified 挂有效 evidence，skipped 填 reason","command":"python ../../scripts/commitment_ledger.py check --ledger .conductor/ledgers/commitment-ledger.json --strict","command_type":"gate_check","exit_criteria":"check --strict 退出 0","exit_check":{"kind":"exit_code","expect":"0","evidence":"commitment_ledger check rc=0"},"on_fail":"abort","atomic":true}
```

### memory/LOCATE

```json
{"kind":"tool","action":"定位 overview：跑 overview_path.py，同会话 append，路径只认返回值","command":"python ../../scripts/overview_path.py --project-root . --topic '<主题>'","command_type":"command","exit_criteria":"返回 path/action/sid，写入 README/gitignore","exit_check":{"kind":"exit_code","expect":"0","evidence":"overview_path 输出 JSON"},"on_fail":"abort","atomic":true}
```

### memory/RECORD

```json
{"kind":"action","action":"只记有后续影响的内容；L0 ≤8 行，详情进 .details.md，review 报告内嵌主文件","command":"按 .conductor/README.md 分类写入 overview 主文件/详情文件","command_type":"file_write","exit_criteria":"overview 含本轮决策/证据/未完成项，目录无违规","exit_check":{"kind":"file_content","expect":"主文件 L0 ≤8 行 + overview_path --audit violations=null","evidence":"overview 文件 + audit 输出"},"on_fail":"abort","atomic":true}
```

### memory/DISTILL

```json
{"kind":"tool","action":"S5 沉淀：从 overview 抽有后续影响的条目，补成触发→动作；默认 dry-run，人工确认后 --apply","command":"python ../conductor-memory/scripts/learn_capture.py --dry-run <overview>","command_type":"command","exit_criteria":"草稿产出且经人工确认；无经验则写'本次无新增经验'","exit_check":{"kind":"user_confirm","expect":"人工确认草稿或无新增说明","evidence":"learn_capture 输出 + overview 留痕"},"on_fail":"abort","when":"standard 或 full 档且 review gate 已过","atomic":true}
```

### subagent/DISPATCH

```json
{"kind":"skill","action":"每个独立任务派全新上下文子代理；brief 自包含产出/输入/完成标准原文，看不到主对话","command":"按任务集逐个派发（无写冲突可并行）","command_type":"judgment","exit_criteria":"每个任务都有对应子代理返回，brief 逐条可核对","exit_check":{"kind":"file_content","expect":"任务数=子代理返回数，brief 含完成标准","evidence":"子代理返回摘要"},"on_fail":"retry","on_fail_next":"subagent/DISPATCH","when":"≥2 独立任务","atomic":true}
```

### sync/VERIFY

```json
{"kind":"tool","action":"同步后依次跑三套完整性测试，全绿才算健康","command":"python ../conductor-sync/scripts/organ_contract_test.py && python ../conductor-sync/scripts/organ_effect_test.py && python ../conductor-sync/scripts/script_parity_test.py","command_type":"command","exit_criteria":"三测试退出码全 0","exit_check":{"kind":"exit_code","expect":"0","evidence":"三测试 PASS 计数"},"on_fail":"abort","when":"改了 conductor 单技能包文件","atomic":true}
```

---

## 模板扩展

新增模板遵循文件头格式（`### <id>` + 紧邻 JSON 块），并把 id 写入对应场景 adapter 的 `route_ref`。
模板的 `exit_check` 是门禁——**宁可写严不写松**；松判据等于给 AI 留自由发挥的口子。
