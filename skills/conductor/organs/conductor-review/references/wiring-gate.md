# 行为接线门禁（wiring-gate）· 反假绿

> 2026-11-24 新增。这是 conductor 唯一判定"功能是否真的生效"的机器门禁。
> 起因：lll 项目 12/12 门禁全绿 + 独立 review 多轮 Clean，但全模块接线体检结论是
> **系统性假接**（6 种死法）。根因是旧门禁只查文本/符号/存在性，从不验证运行时行为。

## 铁律

1. **只认真实执行的退出码**，不接受任何文本形式的"已通过"（措辞/表格填字/PASS 字样/裸 evidence 都不算）。
2. 每条验收必须是"**用户真实写法 → 可观测外部结果 → 可执行命令**"三元组，测的是接线，不是内部函数。
3. 有 Blocker（退出 1）禁止收尾——无论 overview 写得多漂亮、review 措辞多干净。

## 接线验收矩阵格式

放在 `.conductor/contracts/<date>/<slug>.wiring.md`（跟随契约同目录），markdown 表格，表头含五列：

| 能力 | 用户写法 | 可观测结果 | 验证命令 | spy断言 |
|---|---|---|---|---|
| ModelCapability | `Agent(system='x').use(ModelCapability).say('hi')` | response 非空、usage>0 | `pytest tests/r4/test_real_llm.py -q → 命令须真实执行` | `usage_spy.called` |
| MemoryCapability | `Agent(...).use(MemoryCapability).say('记住X'); .say('X?')` | 第二次回答引用 X | `pytest tests/r7/test_memory_hook.py -q` | `recall_spy.called` |
| SecurityCapability | `Agent(security=cap).say('危险操作')` | 审批被触发且拒绝生效 | `pytest tests/r9/test_facade_security.py -q` | `approval_spy.called` |

列说明：
- **能力**：对应契约 Acceptance / FR 的能力名。
- **用户写法**：必须从**公开入口**出发（`Agent(...)` / `app.` / `client.` / `say()` / `.use()` / CLI / HTTP）。写 `_internal_helper()` 会被判 FAIL（测内部不测接线）。
- **可观测结果**：外部可观察的产出（返回值/副作用/事件/数据），不能写"已实现/函数被调用/符号存在"。
- **验证命令**：脚本会**真实执行**它（cwd 由 `--cwd` 指定），只认 exit 0。
- **spy断言**（可选）：声明哪个探针必须被命中；脚本会交叉核对测试里是否真有 `called`/`assert_called` 断言，防止"声称注入生效却无探针证据"。

## 运行

```bash
python organs/conductor-review/scripts/wiring_gate.py check \
  --matrix .conductor/contracts/2026-11-24/<slug>.wiring.md \
  --path src --tests tests --cwd . \
  --evidence-out .conductor/evidence/<slug>-wiring.json \
  --expect-consumer <CapabilityClassName>   # 可选：显式声明应有消费者的类
```

`check` = `verify`（执行矩阵命令）+ `scan`（反假绿扫描），任一 FAIL 退出 1。

证据文件（`.json`）含每条命令的：UTC 时间戳、真实退出码、命令原文、输出摘要、内容 hash、耗时——全部由脚本生成，不可手写伪造。

## 反假绿扫描规则（scan）

| 规则 | 判定 | 严重度 |
|---|---|---|
| `reverse-fixation` | 测试断言缺陷值（None/0/空/False）且上下文承认"当前行为/占位/known issue"——把 bug 写成期望 | FAIL |
| `dead-store` | `self.x = <注入参数>` 后，生产代码全仓再无 `self.x` 读取——存字段不读的死注入 | FAIL |
| `unconsumed-capability` | `--expect-consumer` 列出的能力类定义了但生产代码零引用——登记名字冒充能力 | FAIL |
| `spy-missing` | 矩阵声明 spy 断言但测试代码里找不到对应 `called`/`assert_called` | FAIL |

## 6 种死法与本门禁的对应

历史接线体检总结的 6 种死法，本门禁逐一对付：

1. 存字段不读 → `dead-store` 扫描
2. 默认新建替换 → 用户写法必须走公开入口 + spy 断言（注入的对象必须真被调用）
3. 硬编码旁路 → 可观测结果必须是外部产出（旁路拿不到期望产出，命令失败）
4. 只取 prompt 不调方法 → spy 断言（`reflector_spy.called` 缺失即 FAIL）
5. 登记名字冒充能力 → `unconsumed-capability` 扫描（`--expect-consumer`）
6. 测试反向固化 → `reverse-fixation` 扫描

## 降级与边界

- **无外部可观测行为的变更**（纯文档、纯重构且行为不变）：不跑矩阵，但必须在 overview 显式写"本变更无外部可观测行为（理由）"，否则按未验收处理。wiring_gate 本身**不提供 `--waived` 后门**——绕过只能靠不调用它，那会在 SKILL.md 硬门禁与 overview 留痕中被发现。
- `scan` 的默认严格度不可 `--non-strict`（与 scan_gaps/source_purity 不同）；这是刻意设计：行为门禁一旦可静默降级就退回假绿。确需豁免某条命中，修代码或修测试，不修门禁。
