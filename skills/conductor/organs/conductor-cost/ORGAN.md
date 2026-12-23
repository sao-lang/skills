---
name: conductor-cost
description: conductor 的成本管理器官。每次 L2 任务 init 建成本台账，执行中读文档/派子代理/跑工具顺手 log，收尾 report 出账单并与档位预算对比——超预算退出 1，把"省积分"从临场自觉变成可核算的账。
---
> **内部器官文档**：本文件不是独立安装的 skill，而是 `conductor` 的内部能力。由 `conductor/SKILL.md` 或 `references/organs/INDEX.md` 按名字读取执行；门禁与放行仍归 conductor。

# conductor-cost · 成本管理器官

> **器官类型**：代谢（能量表） —— 记录并结算每次 conductor 调用的资源消耗，让成本可见、可比、可省。
> 依据：cost-tiers.md 的核心认知——成本大头在**入口文档体积 + 每轮强制步骤 + 独立 review 子代理**，不在脚本本身。档位（lite/standard/full）是事前预算，本器官是事后决算，两者对得上才算管住。

## 生命周期

```
S1 路由出卡（档位已知）→ init 建账
执行中：每次读文档 / 派子代理 / 跑脚本 → log 一条（顺手，不打断主线）
S5 收尾 → report 出账单 + close 结算 → 摘要行写进 overview 收尾三节
```

## 用法（脚本 `scripts/cost_ledger.py`）

```bash
python ../../organs/conductor-cost/scripts/cost_ledger.py init  --sid <8位hash> --tier <lite|standard|full>
python ../../organs/conductor-cost/scripts/cost_ledger.py log   --sid <sid> --stage S2 --doc <读的文档路径> [--tool route.py] [--subagents 1] [--note "grill-design 全文"]
python ../../organs/conductor-cost/scripts/cost_ledger.py report --sid <sid>   # 分阶段账单 + 预算对比，超预算退出 1
python ../../organs/conductor-cost/scripts/cost_ledger.py close  --sid <sid>   # 结算 + 出 overview 摘要行
```

## 记账纪律

1. **log 什么**：读的文档/大文件（--doc 自动按字符数估 token）、产出大块文本（--chars）、子代理派发数（每个粗估 3k）、脚本调用只计数
2. **不记什么**：日常小工具调用（git/grep）、参数拼接——记账成本必须远低于被记的成本
3. **token 是估算值**（混合文本 ≈ chars/3）：只用于相对比较与预算判断，不冒充精确计费
4. **默认预算**：lite≈15k / standard≈60k / full≈150k tokens（`--budget` 可覆盖；项目可自定）

## 预算门禁

- `report` 退出 1 = 超预算 → 必须在收尾汇报"遗留清单"节写明超在哪、下次怎么省（对照 cost-tiers 裁剪表逐项核"省掉"声明）
- 超预算不阻断交付（活已干完），但**必须留账**——连续两次同档位超预算 = cost-tiers 判据需要修订的信号，登记 roadmap
- 大头提示：report 会指出最贵阶段；典型 cost 陷阱：全文读 organ 文档（该用 action_card 切片）、standard 档跑 full 的 grill-design、子代理 brief 塞全文

## 输入 → 输出

输入：执行事件（读文档路径/字符数/子代理数/工具名）。
输出：`.conductor/costs/<sid>.json` 台账 + 收尾账单（分阶段 token + 预算对比 + 大头提示）+ overview 摘要行。

## 降级

- 脚本缺失 → 人工估算并在收尾写"成本未机器核算（原因）"，禁止静默跳过
- lite 档可以不 init（任务太小，记账成本不划算）；standard/full 默认全流程

## 方法源

`../../references/01-routing/cost-tiers.md`（档位判定与裁剪表——预算的事前半边）；
`../../references/05-meta/roadmap.md`（连续超预算 = 判据修订信号）。
