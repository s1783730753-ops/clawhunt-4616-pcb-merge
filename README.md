# PCB 订单要求归并 + 冲突检查（ClawHunt #4616 原型）

一个不依赖第三方库的 Python CLI：输入同一个订单从图纸、PDF、邮件、备注等多处提取出来的条目，输出一份可追溯的「订单要求清单」，并生成浏览器对照页、CSV 和 JSON。

它只做第 4/5 张单的范围：**归并、冲突、未提及、出处、对照页**；不读原始 Altium/CAD/手写（那是第 1–3 张单）。

## 快速运行

```bash
python pcb_merge.py testdata/orders/PCB-2026-001.json \
  -o /tmp/order.json \
  --html /tmp/order.html \
  --csv /tmp/order.csv
```

- CLI 输出一行摘要：要求项数、冲突数、需复核数、未提及数、未能归类数。
- `--output` 省略时写到 `<input>.requirements.json`。
- Python 3.10+；不需要安装任何包。CSV 可用 Excel 打开；JSON 可继续进下游。

## 输入约定

入口可以是列表，或带 `entries` / `items` / `extracted_entries` / `records` / `blocks` 的对象：

```json
{
  "order_id": "PCB-2026-001",
  "entries": [
    {
      "quote": "Surface finish: ENIG",
      "source": {"file": "drawing.pdf", "page": 1, "location": "technical notes"},
      "status": "confirmed",
      "type": "text",
      "content": "Surface finish: ENIG"
    }
  ]
}
```

- `quote`、`source`、`status`、`content` 保留原语义；`status` 只接受 `confirmed` / `needs_review`。
- 如果上游已经给出了 `item`/`field`/`requirement` 与 `value`，优先使用；否则从 `content`/`quote` 识别要求项并归一化。
- 支持把 `sources: [{items: [...]}]` 形式的来源包展开。
- 一条 `content` 里可用分号/换行分隔多项要求；同一来源的重复条目会合并出处，但不会丢掉原文。

## 输出约定

JSON 顶层：

- `requirements[]`：`item`、`key`、`value`、`status`、`conflict`、`resolved_by_precedence`、`sources[]`；冲突时另有 `conflict_values[]`，按优先级解决时另有 `precedence_basis`。
- `missing[]`：全部常见要求项里完全没有出现过的项。
- `unresolved[]`：能读出出处但无法归类的条目，保留 quote/source，不静默丢弃。
- `summary`：总数、冲突数、未解决冲突数、需复核数、未提及数。

## 归并 / 冲突规则

1. **识别**：优先显式 `item`，否则按 17 个要求项的中英文别名匹配（层数、板厚、铜厚、板材、表面处理、阻焊颜色、字符颜色、阻抗、公差、验收标准、特殊工艺、拼板方式、交期、外形尺寸、锡膏类型、表面镀层、电测方式）。
2. **归一化**：例如 `35 µm`/`1 oz` 铜厚同值；`63 mil`/`1.6 mm` 板厚同值；`层数：6 层`/`Layers: 6` 同值；`ENIG`/`沉金`、`HASL`/`喷锡` 同义；英文字母与中文颜色统一。
3. **归并**：同项同归一值合成一行，保留全部出处与原文。
4. **冲突**：同项出现不同归一值时不自动取值，`conflict=true`、`status=needs_review`，并列出各组原文。
5. **优先级**：如果某条来源明确写了「以邮件为准/以图纸为准/以 PDF 为准/以备注为准」，按该来源处理，`resolved_by_precedence=true` 并保留依据；仍会标注曾存在冲突。
6. **未提及**：常见要求项完全没出现时进入 `missing`，提醒人工确认。
7. **未归类**：无法识别要求项的条目进入 `unresolved`，保留原文。

## 测试集与指标

`testdata/orders/` 有 20 个模拟订单；每个订单的要求分布在 4 种来源中，8 个要求项，另有 9 个常见项未提及。`testdata/answers/` 是标准结果；`eval/evaluate.py` 重跑并检查：

- 10 个未解决的冲突订单 + 3 个按邮件优先级解决的订单
- 3 个带 `needs_review` 来源的订单
- 所有 20 个订单都带遗漏

当前测试结果（`eval/results.json`）：

```json
{
  "orders": 20,
  "requirements": 160,
  "missed": 0,
  "confirmed_wrong": 0,
  "conflict_missed": 0,
  "resolved_wrong": 0,
  "missing_missed": 0,
  "needs_review": 13,
  "review_ratio": 0.081
}
```

即：漏掉 0；标为确定却错 0；预埋冲突全部检出；未提及项全部命中；需人工复核占比 8.1%，如实报告。

重新生成和评测：

```bash
python generate_testset.py
python evaluate.py
```

每条测试订单还会在 `testdata/reports/` 生成 JSON、HTML、CSV。

## 已知限制

- 本原型接受「已经提取好的条目」，不包含 PDF/Altium/CAD 的原始解析（第 1–3 张单）。
- 要求项识别是规则匹配；遇到未收录写法时会进入 `unresolved` 或 `needs_review`，不会当作确定值。
- 版式/表格 OCR、手写识别和真实客户资料不在本原型范围；测试集全部为合成数据。
- 当前未实现 Excel `.xlsx` 导出；提供 CSV（可用 Excel 打开）。如需可再加 openpyxl。
- 这是一份可运行原型/工程样机，未见真实客户 PCB 商业委托案例。

## 文件

- `pcb_merge.py` CLI 与归并引擎
- `generate_testset.py` 20 个模拟订单与标准答案生成器
- `evaluate.py` 指标评测
- `testdata/` 订单、答案、报告
- `eval/results.json` 最近一次评测结果
- `demo.json` / `demo.out.json` 一个烟测样例

## 许可

本原型为任务 #4616 的原创实现；未使用真实客户资料。
