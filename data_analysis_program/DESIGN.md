# 程序设计说明

## 目标

构建一个“根据需求执行数据分析任务”的本地程序。当前版本优先保证可运行、可扩展、低依赖：

- 输入：CSV、TSV、Excel，或未来扩展数据库/接口。
- 需求：自然语言一句话，或结构化 JSON 任务。
- 输出：HTML 分析报告，包含摘要、表格和 SVG 图表。
- 执行：本地 Python CLI，不依赖在线服务。

## 架构

```text
用户需求
  |
  |-- 自然语言 -- natural_language_plan() --\
  |                                          |--> 统一 Task JSON
  |-- JSON 配置 ----------------------------/
       |
       v
read_dataset() -> clean_columns() -> execute_analyses()
       |                         |
       |                         |-- profile_section()
       |                         |-- missing_section()
       |                         |-- aggregate_section()
       |                         |-- trend_section()
       |                         |-- correlation_section()
       |                         |-- pivot_section()
       |                         |-- preview_section()
       v
render_report() -> HTML 报告
```

## 核心模块

`read_dataset`
: 负责读取 CSV、TSV、Excel。CSV 会自动尝试 UTF-8、GB18030、GBK 等常见编码。

`natural_language_plan`
: 将一句自然语言需求转换成内部任务配置。当前是关键词和字段名匹配规则，适合 MVP；后续可以替换成大模型解析器。

`execute_analyses`
: 分析调度器。它接收统一 Task JSON，把每个 `analysis` 分派给对应分析函数。

`render_report`
: 把所有分析结果渲染为 HTML。图表使用内联 SVG，避免安装 `matplotlib`。

## Task JSON 合约

```json
{
  "title": "报告标题",
  "data": "数据文件路径",
  "output": "报告输出路径",
  "filters": [],
  "analyses": []
}
```

每个 `analysis` 至少包含 `type`。当前支持：

- `profile`
- `missing`
- `aggregate`
- `trend`
- `correlation`
- `pivot`
- `preview`

## 扩展点

1. 新增分析类型

在 `analyze.py` 中增加一个 `xxx_section(df, spec)` 函数，然后在 `execute_analyses()` 里注册：

```python
elif analysis_type == "xxx":
    sections.append(xxx_section(analysis_df, spec))
```

2. 接入大模型需求解析

保留 Task JSON 作为中间表示。大模型只负责把自然语言转换成 Task JSON，执行层保持确定性。

3. 增加数据源

新增 `read_sqlite()`、`read_mysql()` 等函数，然后在 `read_dataset()` 或新的数据加载调度器里接入。

4. 增加输出格式

当前 HTML 是主输出。后续可增加 Excel、PDF、Markdown，推荐仍复用 `ReportSection` 作为中间结果。

## 设计取舍

- 使用规则解析自然语言：稳定、离线、可解释，但复杂需求覆盖有限。
- 使用 HTML + SVG 图表：免安装额外绘图库，但图表类型较基础。
- 使用 JSON 作为任务合约：便于调试、保存、复用，也便于未来接 UI 或大模型。
