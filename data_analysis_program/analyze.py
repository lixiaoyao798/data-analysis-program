from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


SUPPORTED_AGGS = {"sum", "mean", "median", "min", "max", "count", "nunique"}
DATE_FREQ_ALIASES = {
    "D": "D",
    "day": "D",
    "daily": "D",
    "日": "D",
    "天": "D",
    "W": "W",
    "week": "W",
    "weekly": "W",
    "周": "W",
    "M": "ME",
    "ME": "ME",
    "month": "ME",
    "monthly": "ME",
    "月": "ME",
    "Q": "QE",
    "QE": "QE",
    "quarter": "QE",
    "季度": "QE",
    "Y": "YE",
    "YE": "YE",
    "year": "YE",
    "年度": "YE",
    "年": "YE",
}


@dataclass
class ReportSection:
    title: str
    body: str


def read_dataset(path: Path, sheet: str | int | None = None) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Data file not found: {path}")

    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path, sheet_name=0 if sheet is None else sheet)

    if suffix in {".csv", ".txt"}:
        last_error: Exception | None = None
        for encoding in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
            try:
                return pd.read_csv(path, encoding=encoding)
            except UnicodeDecodeError as exc:
                last_error = exc
        if last_error:
            raise last_error

    if suffix in {".tsv"}:
        return pd.read_csv(path, sep="\t")

    raise ValueError(f"Unsupported file type: {suffix}. Use CSV, TSV, XLS, or XLSX.")


def clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(col).strip() for col in df.columns]
    return df


def is_probably_date(series: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    if pd.api.types.is_numeric_dtype(series):
        return False
    sample = series.dropna().astype(str).head(80)
    if sample.empty:
        return False
    date_like = sample.str.contains(r"\d{4}[-/年]\d{1,2}|^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}", regex=True)
    if date_like.mean() < 0.6:
        return False
    parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
    return parsed.notna().mean() >= 0.75


def infer_schema(df: pd.DataFrame) -> dict[str, list[str]]:
    numeric: list[str] = []
    dates: list[str] = []
    categorical: list[str] = []
    text: list[str] = []

    for col in df.columns:
        series = df[col]
        if pd.api.types.is_numeric_dtype(series):
            numeric.append(col)
        elif is_probably_date(series):
            dates.append(col)
        else:
            nunique = series.nunique(dropna=True)
            if nunique <= max(30, len(df) * 0.25):
                categorical.append(col)
            else:
                text.append(col)

    return {"numeric": numeric, "date": dates, "categorical": categorical, "text": text}


def html_table(df: pd.DataFrame, max_rows: int = 50, precision: int = 3) -> str:
    if df.empty:
        return '<p class="muted">No rows returned.</p>'

    preview = df.head(max_rows).copy()
    for col in preview.columns:
        if pd.api.types.is_float_dtype(preview[col]):
            preview[col] = preview[col].map(lambda x: "" if pd.isna(x) else round(float(x), precision))
        elif pd.api.types.is_datetime64_any_dtype(preview[col]):
            preview[col] = preview[col].dt.strftime("%Y-%m-%d")

    rows = []
    rows.append("<table>")
    rows.append("<thead><tr>")
    for col in preview.columns:
        rows.append(f"<th>{html.escape(str(col))}</th>")
    rows.append("</tr></thead><tbody>")
    for _, row in preview.iterrows():
        rows.append("<tr>")
        for value in row:
            if pd.isna(value):
                text = ""
            else:
                text = str(value)
            rows.append(f"<td>{html.escape(text)}</td>")
        rows.append("</tr>")
    rows.append("</tbody></table>")
    if len(df) > max_rows:
        rows.append(f'<p class="muted">Showing {max_rows} of {len(df)} rows.</p>')
    return "\n".join(rows)


def metric_card(label: str, value: Any, detail: str = "") -> str:
    return (
        '<div class="metric">'
        f'<div class="metric-label">{html.escape(label)}</div>'
        f'<div class="metric-value">{html.escape(str(value))}</div>'
        f'<div class="metric-detail">{html.escape(detail)}</div>'
        "</div>"
    )


def format_number(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    if isinstance(value, (int, np.integer)):
        return f"{int(value):,}"
    if isinstance(value, (float, np.floating)):
        if abs(value) >= 1000:
            return f"{float(value):,.2f}"
        return f"{float(value):.3f}".rstrip("0").rstrip(".")
    return str(value)


def svg_bar_chart(df: pd.DataFrame, label_col: str, value_col: str, title: str, max_bars: int = 12) -> str:
    rows = df[[label_col, value_col]].dropna().head(max_bars)
    if rows.empty:
        return ""

    width, height = 840, 360
    left, right, top, bottom = 120, 30, 48, 60
    plot_w, plot_h = width - left - right, height - top - bottom
    values = pd.to_numeric(rows[value_col], errors="coerce").fillna(0).to_numpy()
    labels = rows[label_col].astype(str).tolist()
    max_value = max(float(np.nanmax(values)), 1.0)
    bar_gap = 10
    bar_h = max(10, (plot_h - bar_gap * (len(rows) - 1)) / max(len(rows), 1))

    parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">',
        f'<text x="{left}" y="28" class="chart-title">{html.escape(title)}</text>',
        f'<line x1="{left}" y1="{top + plot_h}" x2="{width - right}" y2="{top + plot_h}" class="axis"/>',
    ]
    for i, (label, value) in enumerate(zip(labels, values)):
        y = top + i * (bar_h + bar_gap)
        bar_w = 0 if max_value == 0 else float(value) / max_value * plot_w
        parts.append(f'<text x="{left - 12}" y="{y + bar_h * 0.68:.1f}" text-anchor="end" class="axis-label">{html.escape(label[:22])}</text>')
        parts.append(f'<rect x="{left}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4" class="bar"/>')
        parts.append(f'<text x="{left + bar_w + 8:.1f}" y="{y + bar_h * 0.68:.1f}" class="value-label">{html.escape(format_number(value))}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def svg_line_chart(df: pd.DataFrame, x_col: str, y_col: str, title: str) -> str:
    rows = df[[x_col, y_col]].dropna()
    if len(rows) < 2:
        return ""

    width, height = 840, 360
    left, right, top, bottom = 72, 36, 48, 60
    plot_w, plot_h = width - left - right, height - top - bottom
    values = pd.to_numeric(rows[y_col], errors="coerce").fillna(0).to_numpy(dtype=float)
    min_y, max_y = float(np.nanmin(values)), float(np.nanmax(values))
    if math.isclose(min_y, max_y):
        min_y -= 1
        max_y += 1
    points = []
    for i, value in enumerate(values):
        x = left + i / max(len(values) - 1, 1) * plot_w
        y = top + (max_y - value) / (max_y - min_y) * plot_h
        points.append((x, y))

    polyline = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    labels = rows[x_col].astype(str).tolist()
    parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">',
        f'<text x="{left}" y="28" class="chart-title">{html.escape(title)}</text>',
        f'<line x1="{left}" y1="{top + plot_h}" x2="{width - right}" y2="{top + plot_h}" class="axis"/>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}" class="axis"/>',
        f'<polyline points="{polyline}" fill="none" class="line"/>',
    ]
    for x, y in points:
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" class="point"/>')
    for idx in sorted(set([0, len(labels) // 2, len(labels) - 1])):
        x, _ = points[idx]
        parts.append(f'<text x="{x:.1f}" y="{height - 24}" text-anchor="middle" class="axis-label">{html.escape(labels[idx][:16])}</text>')
    parts.append(f'<text x="{left}" y="{top + 14}" class="axis-label">{html.escape(format_number(max_y))}</text>')
    parts.append(f'<text x="{left}" y="{top + plot_h - 4}" class="axis-label">{html.escape(format_number(min_y))}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def find_columns_in_text(text: str, columns: list[str]) -> list[str]:
    normalized = text.lower().replace(" ", "")
    found = []
    for col in columns:
        key = str(col).lower().replace(" ", "")
        if key and key in normalized:
            found.append(col)
    return found


def split_dimension_words(text: str) -> list[str]:
    cleaned = re.sub(r"[，,、/和与及]", "|", text)
    return [part.strip() for part in cleaned.split("|") if part.strip()]


def guess_columns_from_phrase(phrase: str, columns: list[str]) -> list[str]:
    hits = find_columns_in_text(phrase, columns)
    if hits:
        return hits
    phrase = phrase.strip()
    fuzzy = []
    for col in columns:
        col_s = str(col)
        if phrase and (phrase in col_s or col_s in phrase):
            fuzzy.append(col)
    return fuzzy


def infer_aggregation(text: str) -> str:
    if any(word in text for word in ("平均", "均值", "人均", "客单")):
        return "mean"
    if any(word in text for word in ("中位", "median")):
        return "median"
    if any(word in text for word in ("最大", "最高", "峰值")):
        return "max"
    if any(word in text for word in ("最小", "最低")):
        return "min"
    if any(word in text for word in ("数量", "次数", "计数", "count")):
        return "count"
    return "sum"


def natural_language_plan(request: str, df: pd.DataFrame) -> dict[str, Any]:
    schema = infer_schema(df)
    columns = list(df.columns)
    numeric_cols = schema["numeric"]
    categorical_cols = schema["categorical"]
    date_cols = schema["date"]
    analyses: list[dict[str, Any]] = []
    lowered = request.lower()

    wants_profile = any(word in request for word in ("概览", "摘要", "报告", "质量", "结构")) or "summary" in lowered
    wants_missing = any(word in request for word in ("缺失", "空值", "缺漏", "missing"))
    wants_corr = any(word in request for word in ("相关", "关系", "相关性", "correlation"))
    wants_trend = any(word in request for word in ("趋势", "按月", "按日", "按周", "时间", "变化", "折线"))
    wants_chart = any(word in request for word in ("图", "可视化", "柱状", "折线", "趋势", "chart"))

    if wants_profile:
        analyses.append({"type": "profile"})
    if wants_missing:
        analyses.append({"type": "missing"})

    group_by: list[str] = []
    group_match = re.search(r"按(.+?)(统计|汇总|分组|分析|查看|看)", request)
    if group_match:
        for phrase in split_dimension_words(group_match.group(1)):
            group_by.extend(guess_columns_from_phrase(phrase, categorical_cols + date_cols + columns))
    if not group_by:
        mentioned_cats = find_columns_in_text(request, categorical_cols + date_cols)
        if mentioned_cats and any(word in request for word in ("统计", "汇总", "分组", "排名", "top", "排行")):
            group_by = mentioned_cats[:2]

    mentioned_numeric = find_columns_in_text(request, numeric_cols)
    if not mentioned_numeric and numeric_cols:
        if any(word in request for word in ("金额", "收入", "销售", "营收")):
            mentioned_numeric = [col for col in numeric_cols if any(key in str(col) for key in ("金额", "收入", "销售", "营收", "sales", "revenue"))]
        if not mentioned_numeric:
            mentioned_numeric = numeric_cols[:1]

    agg = infer_aggregation(request)
    if group_by and mentioned_numeric:
        analyses.append(
            {
                "type": "aggregate",
                "group_by": list(dict.fromkeys(group_by)),
                "metrics": [{"column": col, "agg": agg} for col in mentioned_numeric[:3]],
                "top_n": 20,
                "chart": "bar" if wants_chart else None,
            }
        )

    if wants_trend and date_cols and mentioned_numeric:
        freq = "ME"
        for key, value in DATE_FREQ_ALIASES.items():
            if key in request:
                freq = value
                break
        analyses.append(
            {
                "type": "trend",
                "date_column": date_cols[0],
                "value_column": mentioned_numeric[0],
                "agg": agg if agg in {"sum", "mean", "count", "min", "max"} else "sum",
                "freq": freq,
                "chart": "line",
            }
        )

    if wants_corr:
        analyses.append({"type": "correlation", "columns": mentioned_numeric or numeric_cols})

    if not analyses:
        analyses = [{"type": "profile"}]
        if numeric_cols and categorical_cols:
            analyses.append(
                {
                    "type": "aggregate",
                    "group_by": [categorical_cols[0]],
                    "metrics": [{"column": numeric_cols[0], "agg": "sum"}],
                    "top_n": 12,
                    "chart": "bar",
                }
            )

    return {"title": request[:60] or "Data analysis report", "analyses": analyses}


def apply_filters(df: pd.DataFrame, filters: list[dict[str, Any]] | None) -> pd.DataFrame:
    if not filters:
        return df
    result = df.copy()
    for condition in filters:
        col = condition.get("column")
        op = str(condition.get("op", "eq")).lower()
        value = condition.get("value")
        if col not in result.columns:
            continue
        series = result[col]
        typed_value = value
        if pd.api.types.is_numeric_dtype(series):
            typed_value = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
        if op in {"eq", "=", "=="}:
            result = result[series == typed_value]
        elif op in {"ne", "!=", "<>"}:
            result = result[series != typed_value]
        elif op in {"gt", ">"}:
            result = result[pd.to_numeric(series, errors="coerce") > typed_value]
        elif op in {"ge", ">="}:
            result = result[pd.to_numeric(series, errors="coerce") >= typed_value]
        elif op in {"lt", "<"}:
            result = result[pd.to_numeric(series, errors="coerce") < typed_value]
        elif op in {"le", "<="}:
            result = result[pd.to_numeric(series, errors="coerce") <= typed_value]
        elif op == "contains":
            result = result[series.astype(str).str.contains(str(value), na=False, regex=False)]
        elif op == "in" and isinstance(value, list):
            result = result[series.isin(value)]
    return result


def profile_section(df: pd.DataFrame) -> ReportSection:
    schema = infer_schema(df)
    cards = [
        metric_card("Rows", f"{len(df):,}"),
        metric_card("Columns", f"{len(df.columns):,}"),
        metric_card("Numeric Columns", len(schema["numeric"])),
        metric_card("Date Columns", len(schema["date"])),
    ]
    overview = '<div class="metrics">' + "\n".join(cards) + "</div>"

    schema_rows = []
    for col in df.columns:
        series = df[col]
        missing = series.isna().mean()
        dtype = "numeric" if col in schema["numeric"] else "date" if col in schema["date"] else "category" if col in schema["categorical"] else "text"
        schema_rows.append(
            {
                "column": col,
                "type": dtype,
                "non_null": int(series.notna().sum()),
                "missing_rate": f"{missing:.1%}",
                "unique": int(series.nunique(dropna=True)),
            }
        )
    schema_html = html_table(pd.DataFrame(schema_rows), max_rows=80)

    numeric_html = ""
    if schema["numeric"]:
        desc = df[schema["numeric"]].describe().T.reset_index().rename(columns={"index": "column"})
        numeric_html = "<h3>Numeric Summary</h3>" + html_table(desc, max_rows=80)

    return ReportSection("Dataset Profile", overview + "<h3>Schema</h3>" + schema_html + numeric_html)


def missing_section(df: pd.DataFrame) -> ReportSection:
    rows = []
    for col in df.columns:
        missing_count = int(df[col].isna().sum())
        rows.append({"column": col, "missing_count": missing_count, "missing_rate": missing_count / max(len(df), 1)})
    table = pd.DataFrame(rows).sort_values("missing_count", ascending=False)
    table["missing_rate"] = table["missing_rate"].map(lambda x: f"{x:.1%}")
    return ReportSection("Missing Values", html_table(table, max_rows=100))


def aggregate_section(df: pd.DataFrame, spec: dict[str, Any]) -> ReportSection:
    group_by = [col for col in spec.get("group_by", []) if col in df.columns]
    metrics = spec.get("metrics") or []
    top_n = int(spec.get("top_n", 30))

    named_aggs = {}
    for metric in metrics:
        col = metric.get("column")
        agg = metric.get("agg", "sum")
        if col in df.columns and agg in SUPPORTED_AGGS:
            named_aggs[f"{agg}_{col}"] = pd.NamedAgg(column=col, aggfunc=agg)
    if not named_aggs:
        named_aggs["row_count"] = pd.NamedAgg(column=df.columns[0], aggfunc="count")

    working = df.copy()
    if group_by:
        result = working.groupby(group_by, dropna=False).agg(**named_aggs).reset_index()
    else:
        result = working.agg({agg.column: agg.aggfunc for agg in named_aggs.values()}).to_frame("value").reset_index()

    sort_by = spec.get("sort_by") or next((col for col in result.columns if col not in group_by), None)
    if sort_by in result.columns:
        result = result.sort_values(sort_by, ascending=bool(spec.get("ascending", False)))
    if top_n:
        result = result.head(top_n)

    title = spec.get("title") or "Aggregate Analysis"
    body = html_table(result, max_rows=top_n or 50)
    chart = spec.get("chart")
    metric_col = next((col for col in result.columns if col not in group_by), None)
    if chart == "bar" and group_by and metric_col:
        body = svg_bar_chart(result, group_by[0], metric_col, f"{metric_col} by {group_by[0]}") + body
    return ReportSection(title, body)


def correlation_section(df: pd.DataFrame, spec: dict[str, Any]) -> ReportSection:
    columns = [col for col in spec.get("columns", []) if col in df.columns]
    if not columns:
        columns = infer_schema(df)["numeric"]
    columns = [col for col in columns if pd.api.types.is_numeric_dtype(df[col])]
    if len(columns) < 2:
        return ReportSection("Correlation", '<p class="muted">Need at least two numeric columns for correlation.</p>')
    corr = df[columns].corr(method=spec.get("method", "pearson")).reset_index().rename(columns={"index": "column"})
    return ReportSection("Correlation", html_table(corr, max_rows=100))


def trend_section(df: pd.DataFrame, spec: dict[str, Any]) -> ReportSection:
    date_col = spec.get("date_column")
    value_col = spec.get("value_column")
    if date_col not in df.columns or value_col not in df.columns:
        return ReportSection("Trend", '<p class="muted">Trend columns were not found.</p>')
    agg = spec.get("agg", "sum")
    if agg not in {"sum", "mean", "count", "min", "max"}:
        agg = "sum"
    freq = DATE_FREQ_ALIASES.get(str(spec.get("freq", "M")), spec.get("freq", "M"))

    working = df[[date_col, value_col]].copy()
    working[date_col] = pd.to_datetime(working[date_col], errors="coerce")
    working[value_col] = pd.to_numeric(working[value_col], errors="coerce")
    working = working.dropna(subset=[date_col])
    if working.empty:
        return ReportSection("Trend", '<p class="muted">No valid dates found.</p>')
    result = getattr(working.set_index(date_col)[value_col].resample(freq), agg)().reset_index()
    result[date_col] = result[date_col].dt.strftime("%Y-%m-%d")
    body = svg_line_chart(result, date_col, value_col, f"{value_col} trend") + html_table(result, max_rows=80)
    return ReportSection(spec.get("title") or "Trend", body)


def pivot_section(df: pd.DataFrame, spec: dict[str, Any]) -> ReportSection:
    index = spec.get("index")
    columns = spec.get("columns")
    values = spec.get("values")
    agg = spec.get("agg", "sum")
    if index not in df.columns or columns not in df.columns or values not in df.columns:
        return ReportSection("Pivot", '<p class="muted">Pivot columns were not found.</p>')
    pivot = pd.pivot_table(df, index=index, columns=columns, values=values, aggfunc=agg, fill_value=0).reset_index()
    pivot.columns = [str(col) for col in pivot.columns]
    return ReportSection(spec.get("title") or "Pivot Table", html_table(pivot, max_rows=80))


def preview_section(df: pd.DataFrame, spec: dict[str, Any]) -> ReportSection:
    n = int(spec.get("rows", 20))
    return ReportSection(spec.get("title") or "Data Preview", html_table(df.head(n), max_rows=n))


def execute_analyses(df: pd.DataFrame, analyses: list[dict[str, Any]], global_filters: list[dict[str, Any]] | None = None) -> list[ReportSection]:
    sections: list[ReportSection] = []
    base_df = apply_filters(df, global_filters)
    for spec in analyses:
        analysis_df = apply_filters(base_df, spec.get("filters"))
        analysis_type = spec.get("type", "profile")
        if analysis_type == "profile":
            sections.append(profile_section(analysis_df))
        elif analysis_type == "missing":
            sections.append(missing_section(analysis_df))
        elif analysis_type == "aggregate":
            sections.append(aggregate_section(analysis_df, spec))
        elif analysis_type == "correlation":
            sections.append(correlation_section(analysis_df, spec))
        elif analysis_type == "trend":
            sections.append(trend_section(analysis_df, spec))
        elif analysis_type == "pivot":
            sections.append(pivot_section(analysis_df, spec))
        elif analysis_type == "preview":
            sections.append(preview_section(analysis_df, spec))
        else:
            sections.append(ReportSection(f"Skipped: {analysis_type}", f'<p class="muted">Unknown analysis type: {html.escape(str(analysis_type))}</p>'))
    return sections


def render_report(title: str, data_path: Path, df: pd.DataFrame, sections: list[ReportSection], task: dict[str, Any]) -> str:
    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    section_html = "\n".join(
        f'<section><h2>{html.escape(section.title)}</h2>{section.body}</section>' for section in sections
    )
    task_json = html.escape(json.dumps(task, ensure_ascii=False, indent=2))
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f7f8f5;
      --ink: #18211f;
      --muted: #66736e;
      --panel: #ffffff;
      --line: #dde4df;
      --accent: #1f7a62;
      --accent-2: #9b2f45;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: "Microsoft YaHei", "Noto Sans SC", Arial, sans-serif;
      line-height: 1.55;
    }}
    header {{
      padding: 40px 44px 28px;
      background: #10201d;
      color: white;
    }}
    header h1 {{ margin: 0 0 10px; font-size: 30px; }}
    header p {{ margin: 4px 0; color: #c8d8d1; }}
    main {{ max-width: 1180px; margin: 0 auto; padding: 28px; }}
    section {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 24px;
      margin-bottom: 20px;
      box-shadow: 0 1px 2px rgba(20, 30, 25, 0.04);
    }}
    h2 {{ margin: 0 0 16px; font-size: 22px; }}
    h3 {{ margin: 22px 0 10px; font-size: 16px; color: #30423d; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ border-bottom: 1px solid var(--line); padding: 9px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #eef3ef; font-weight: 700; color: #24332f; position: sticky; top: 0; }}
    tr:hover td {{ background: #fbfcfa; }}
    .metrics {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; margin-bottom: 16px; }}
    .metric {{ border: 1px solid var(--line); border-radius: 8px; padding: 14px 16px; background: #fbfcfa; }}
    .metric-label {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .04em; }}
    .metric-value {{ font-size: 26px; font-weight: 760; margin-top: 4px; }}
    .metric-detail {{ color: var(--muted); font-size: 12px; min-height: 18px; }}
    .muted {{ color: var(--muted); }}
    .chart {{ display: block; width: 100%; height: auto; max-height: 430px; margin: 6px 0 18px; background: #fbfcfa; border: 1px solid var(--line); border-radius: 8px; }}
    .chart-title {{ fill: #24332f; font-size: 18px; font-weight: 700; }}
    .axis {{ stroke: #bdc9c2; stroke-width: 1.4; }}
    .axis-label {{ fill: #65746f; font-size: 12px; }}
    .value-label {{ fill: #34433f; font-size: 12px; }}
    .bar {{ fill: var(--accent); opacity: .9; }}
    .line {{ stroke: var(--accent-2); stroke-width: 3; }}
    .point {{ fill: var(--accent-2); stroke: white; stroke-width: 2; }}
    details {{ margin-top: 16px; }}
    pre {{ overflow: auto; background: #0e1715; color: #d8e7df; padding: 16px; border-radius: 8px; }}
  </style>
</head>
<body>
  <header>
    <h1>{html.escape(title)}</h1>
    <p>Data: {html.escape(str(data_path))}</p>
    <p>Generated: {html.escape(generated)} · Rows: {len(df):,} · Columns: {len(df.columns):,}</p>
  </header>
  <main>
    {section_html}
    <section>
      <h2>Task Definition</h2>
      <details>
        <summary>Show task JSON</summary>
        <pre>{task_json}</pre>
      </details>
    </section>
  </main>
</body>
</html>"""


def load_task(args: argparse.Namespace, df: pd.DataFrame | None = None) -> dict[str, Any]:
    if args.task:
        task_path = Path(args.task)
        with task_path.open("r", encoding="utf-8") as handle:
            task = json.load(handle)
    else:
        if df is None:
            raise ValueError("--data is required when --task is not provided.")
        task = natural_language_plan(args.ask or "生成数据分析报告", df)

    if args.data:
        task["data"] = args.data
    if args.sheet is not None:
        task["sheet"] = args.sheet
    if args.out:
        task["output"] = args.out
    return task


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Demand-driven local data analysis report generator.")
    parser.add_argument("--data", help="Path to CSV, TSV, XLS, or XLSX data file.")
    parser.add_argument("--sheet", help="Excel sheet name or index. Defaults to the first sheet.")
    parser.add_argument("--ask", help="Natural language requirement, for example: 按地区统计销售额并画图，检查缺失值。")
    parser.add_argument("--task", help="Path to a JSON task definition.")
    parser.add_argument("--out", help="Output HTML report path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        preliminary_df = None
        if args.data and not args.task:
            preliminary_df = clean_columns(read_dataset(Path(args.data), args.sheet))
        task = load_task(args, preliminary_df)
        data_path = Path(task.get("data", ""))
        if not data_path:
            raise ValueError("Task must include a data path, or pass --data.")
        sheet = task.get("sheet")
        df = preliminary_df if preliminary_df is not None else clean_columns(read_dataset(data_path, sheet))
        title = task.get("title") or "Data Analysis Report"
        analyses = task.get("analyses") or [{"type": "profile"}]
        sections = execute_analyses(df, analyses, task.get("filters"))
        out_path = Path(task.get("output") or args.out or "output/data_analysis_report.html")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(render_report(title, data_path, df, sections, task), encoding="utf-8")
        print(f"Report written: {out_path.resolve()}")
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
