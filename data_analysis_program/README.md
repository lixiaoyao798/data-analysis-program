# 需求驱动数据分析程序

这是一个本地可运行的数据分析任务 MVP。它可以读取 CSV、TSV、Excel，根据自然语言需求或 JSON 任务配置生成 HTML 分析报告。

## 能做什么

- 数据集概览：行列数、字段类型、缺失率、数值统计。
- 缺失值检查：每个字段的缺失数量和缺失率。
- 分组汇总：按一个或多个维度做 sum、mean、median、min、max、count、nunique。
- 趋势分析：按日、周、月、季度、年聚合时间序列。
- 相关性分析：对数值字段生成相关系数矩阵。
- 透视表：按 index、columns、values 生成 pivot table。
- 报告输出：单个 HTML 文件，包含表格和内联 SVG 图表。

## 快速运行

在项目根目录运行：

```powershell
& 'C:\Users\admin\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' data_analysis_program/analyze.py --task data_analysis_program/examples/sales_task.json
```

生成报告：

```text
output/sales_sample_report.html
```

也可以直接用一句需求：

```powershell
& 'C:\Users\admin\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' data_analysis_program/analyze.py --data data_analysis_program/examples/sales_sample.csv --ask "按地区统计销售额并画图，检查缺失值，分析销售额和利润的相关性" --out output/ask_report.html
```

## JSON 任务格式

```json
{
  "title": "销售分析报告",
  "data": "data.csv",
  "output": "output/report.html",
  "filters": [
    {"column": "地区", "op": "eq", "value": "华东"}
  ],
  "analyses": [
    {"type": "profile"},
    {"type": "missing"},
    {
      "type": "aggregate",
      "group_by": ["地区"],
      "metrics": [{"column": "销售额", "agg": "sum"}],
      "sort_by": "sum_销售额",
      "top_n": 10,
      "chart": "bar"
    },
    {
      "type": "trend",
      "date_column": "日期",
      "value_column": "销售额",
      "agg": "sum",
      "freq": "月",
      "chart": "line"
    },
    {
      "type": "correlation",
      "columns": ["销售额", "利润", "订单数"]
    }
  ]
}
```

## 分析类型

`profile`
: 数据概览和字段画像。

`missing`
: 缺失值报告。

`aggregate`
: 分组汇总。常用字段：`group_by`、`metrics`、`sort_by`、`top_n`、`chart`。

`trend`
: 时间趋势。常用字段：`date_column`、`value_column`、`agg`、`freq`。

`correlation`
: 数值字段相关性。

`pivot`
: 透视表。字段：`index`、`columns`、`values`、`agg`。

`preview`
: 数据预览。字段：`rows`。

## 下一步可以扩展

- 接入大模型，把自然语言需求解析成更完整的 JSON 任务。
- 增加异常检测、同比环比、贡献度拆解、漏斗分析。
- 增加数据库连接器，例如 SQLite、MySQL、PostgreSQL。
- 增加 Excel/PDF 导出。
