import numpy as np
import pandas as pd
from typing import Any
import re
from app.services.eda import infer_kind, safe_value

MAX_POINTS = 5000
PALETTE = ['#6366F1', '#8B5CF6', '#06B6D4', '#10B981', '#F59E0B', '#F43F5E', '#3B82F6', '#14B8A6']


def _sid(s: str) -> str:
    s = re.sub(r'[^A-Za-z0-9_]+', '_', str(s)).strip('_')
    return s[:60] or 'col'



def _sample(series: pd.Series, n=MAX_POINTS):
    s = series.dropna()
    if len(s) > n:
        s = s.sample(n, random_state=42)
    return s


def _is_id_column(name: str, s: pd.Series, n_rows: int) -> bool:
    lname = str(name).lower().strip()
    id_tokens = ['id', 'uuid', 'guid', 'code', 'key']
    looks_like_id = any(lname == t or lname.endswith('_' + t) or lname.startswith(t + '_') for t in id_tokens)
    nunique = s.nunique(dropna=True)
    unique_ratio = (nunique / n_rows) if n_rows else 0
    if looks_like_id and unique_ratio > 0.9:
        return True
    # numeric sequential/high-cardinality identifiers
    if looks_like_id and pd.api.types.is_integer_dtype(s) and unique_ratio > 0.6:
        return True
    return False


def _is_binary_series(s: pd.Series) -> bool:
    vals = set(pd.Series(s.dropna().unique()).tolist())
    if len(vals) == 0:
        return False
    if len(vals) <= 2:
        return True
    return False


def _numeric_role(name: str, s: pd.Series, n_rows: int) -> str:
    if _is_id_column(name, s, n_rows):
        return 'id'
    nunique = s.nunique(dropna=True)
    if nunique <= 2:
        return 'binary'
    # low-cardinality numeric codes often behave categorical
    if pd.api.types.is_integer_dtype(s) and nunique <= 12 and nunique / max(n_rows, 1) < 0.05:
        return 'categorical_numeric'
    return 'continuous'


def _format_pct(x: float) -> str:
    return f"{x:.1f}%"


def _skew_text(skew: float | None) -> str:
    if skew is None:
        return 'distribution shape could not be reliably assessed'
    if skew > 1:
        return f"positively skewed (skewness {skew:.2f}), with a longer right tail"
    if skew < -1:
        return f"negatively skewed (skewness {skew:.2f}), with a longer left tail"
    if abs(skew) < 0.3:
        return f"roughly symmetric (skewness {skew:.2f})"
    return f"mildly skewed (skewness {skew:.2f})"


def build_charts(df: pd.DataFrame) -> list[dict[str, Any]]:
    charts: list[dict[str, Any]] = []
    n_rows = len(df)
    if n_rows == 0:
        return charts

    # classify columns
    num_cols_all = [c for c in df.columns if infer_kind(df[c]) == 'numerical']
    datetime_cols = [c for c in df.columns if infer_kind(df[c]) == 'datetime']
    bool_cols = [c for c in df.columns if infer_kind(df[c]) == 'boolean']
    cat_cols = [c for c in df.columns if infer_kind(df[c]) == 'categorical']

    numeric_roles = {c: _numeric_role(c, df[c], n_rows) for c in num_cols_all}
    id_cols = [c for c, r in numeric_roles.items() if r == 'id']
    binary_num_cols = [c for c, r in numeric_roles.items() if r == 'binary']
    continuous_cols = [c for c, r in numeric_roles.items() if r == 'continuous']
    categorical_numeric = [c for c, r in numeric_roles.items() if r == 'categorical_numeric']

    # treat low-cardinality numeric as categorical for charting
    cat_like = cat_cols + categorical_numeric

    # ---------- Data quality / missing ----------
    miss = df.isna().sum()
    miss = miss[miss > 0].sort_values(ascending=False).head(20)
    total_missing = int(df.isna().sum().sum())
    dup = int(df.duplicated().sum())
    if len(miss) > 0:
        top_col = str(miss.index[0])
        top_pct = (miss.iloc[0] / n_rows * 100) if n_rows else 0
        charts.append({
            'id': 'missing_bar', 'type': 'bar', 'section': 'quality',
            'title': 'Missing Values by Column',
            'x': miss.index.tolist(), 'y': [int(v) for v in miss.values.tolist()],
            'x_label': 'Column', 'y_label': 'Missing values', 'color_role': 'warning',
            'explanation': f"'{top_col}' has the most missing values ({int(miss.iloc[0])}, {_format_pct(top_pct)} of rows). Columns with high missingness should be reviewed before modeling or reporting."
        })
        sample = df.head(min(len(df), 200))
        cols = sample.columns[:25].tolist()
        z = sample[cols].isna().astype(int).T.values.tolist()
        charts.append({
            'id': 'missing_heatmap', 'type': 'heatmap', 'section': 'quality',
            'title': 'Missing Value Pattern (Sample)',
            'z': z, 'x': list(range(len(sample))), 'y': cols, 'color_role': 'missing',
            'x_label': 'Row index (sample)', 'y_label': 'Column',
            'explanation': 'This heatmap shows where missing values occur across a sample of rows. Solid bands or clusters can indicate systematic data collection issues rather than random gaps.'
        })

    charts.append({
        'id': 'quality_overview', 'type': 'bar', 'section': 'quality',
        'title': 'Dataset Quality Overview',
        'x': ['Rows', 'Columns', 'Duplicate Rows', 'Missing Cells'],
        'y': [int(n_rows), int(len(df.columns)), dup, total_missing],
        'x_label': 'Metric', 'y_label': 'Count', 'color_role': 'primary',
        'explanation': f"The dataset contains {n_rows:,} rows and {len(df.columns)} columns, with {dup:,} duplicate rows and {total_missing:,} missing cells. This gives a quick baseline for data reliability."
    })

    # ---------- Distributions (continuous numeric) ----------
    # prioritize numeric columns with variance and meaningful names
    scored = []
    for c in continuous_cols:
        s = pd.to_numeric(df[c], errors='coerce').dropna()
        if len(s) < 5:
            continue
        nunique = s.nunique()
        if nunique < 5:
            continue
        std = float(s.std(ddof=0)) if len(s) > 1 else 0.0
        scored.append((std, nunique, c))
    scored.sort(reverse=True)
    selected_continuous = [c for _, _, c in scored[:6]]

    for c in selected_continuous:
        s = _sample(pd.to_numeric(df[c], errors='coerce'))
        arr = s.to_numpy(dtype=float)
        if len(arr) < 5:
            continue
        mean = float(np.mean(arr)); median = float(np.median(arr)); std = float(np.std(arr))
        skew = float(pd.Series(arr).skew()) if len(arr) > 2 else None
        q1 = float(np.quantile(arr, 0.25)); q3 = float(np.quantile(arr, 0.75)); iqr = q3-q1
        outliers = int(((arr < q1 - 1.5*iqr) | (arr > q3 + 1.5*iqr)).sum()) if iqr >= 0 else 0
        out_pct = (outliers / len(arr) * 100) if len(arr) else 0
        charts.append({
            'id': f"hist_{_sid(c)}", 'type': 'histogram', 'section': 'distribution',
            'title': f"Distribution of {c}",
            'x': [safe_value(v) for v in arr.tolist()],
            'x_label': c, 'y_label': 'Count', 'color_role': 'primary',
            'mean': safe_value(mean), 'median': safe_value(median),
            'explanation': f"{c} is {_skew_text(skew)}. Mean is {mean:,.2f}, median is {median:,.2f}, and standard deviation is {std:,.2f}, indicating {'wide' if std > abs(mean) and mean != 0 else 'moderate'} spread."
        })
        charts.append({
            'id': f"box_{_sid(c)}", 'type': 'box', 'section': 'outliers',
            'title': f"Outlier Check: {c}",
            'y': [safe_value(v) for v in arr.tolist()],
            'y_label': c, 'x_label': c, 'color_role': 'violet',
            'explanation': f"The box plot shows median {median:,.2f} (IQR {q1:,.2f} to {q3:,.2f}). {outliers} points ({_format_pct(out_pct)}) fall outside the 1.5×IQR range, which may represent outliers or genuine extreme values."
        })

    # ---------- Categorical / binary ----------
    # boolean and binary numeric columns as donut/count
    binary_like = bool_cols + [c for c in binary_num_cols if c not in bool_cols]
    for c in binary_like[:4]:
        vc = df[c].astype('string').fillna('<Missing>').value_counts().head(10)
        labels = vc.index.tolist(); values = [int(v) for v in vc.values.tolist()]
        top = values[0] if values else 0
        top_pct = (top / n_rows * 100) if n_rows else 0
        charts.append({
            'id': f"donut_{_sid(c)}", 'type': 'donut', 'section': 'categorical',
            'title': f"Composition: {c}",
            'labels': labels, 'values': values, 'color_role': 'categorical',
            'explanation': f"'{labels[0] if labels else 'N/A'}' accounts for {top_pct:.1f}% of rows. This binary/categorical split is useful for understanding class balance."
        })

    for c in cat_like[:6]:
        vc = df[c].astype('string').fillna('<Missing>').value_counts().head(12)
        labels = vc.index.tolist(); values = [int(v) for v in vc.values.tolist()]
        if len(labels) == 0:
            continue
        top_share = (values[0] / sum(values) * 100) if sum(values) else 0
        use_donut = len(labels) <= 5
        charts.append({
            'id': f"cat_{_sid(c)}", 'type': 'donut' if use_donut else 'barh', 'section': 'categorical',
            'title': f"Category Breakdown: {c}",
            **({'labels': labels, 'values': values} if use_donut else {'y': labels[::-1], 'x': values[::-1], 'x_label': 'Count', 'y_label': c}),
            'color_role': 'categorical',
            'explanation': f"'{labels[0]}' is the most frequent category ({values[0]:,} rows, {top_share:.1f}% of shown values). " + ("The distribution is fairly concentrated." if top_share > 50 else "Categories are relatively spread out.")
        })

    # ---------- Relationships / correlation ----------
    if len(continuous_cols) >= 2:
        corr_df = df[continuous_cols[:12]].corr(numeric_only=True).round(3)
        charts.append({
            'id': 'corr_heatmap', 'type': 'heatmap', 'section': 'correlation',
            'title': 'Correlation Heatmap (Numeric Features)',
            'z': corr_df.values.tolist(), 'x': corr_df.columns.tolist(), 'y': corr_df.index.tolist(),
            'color_role': 'diverging', 'annotate': True,
            'explanation': 'This heatmap shows linear relationships between numeric features. Values near +1 indicate strong positive correlation, near -1 strong negative correlation, and near 0 weak linear relationship.'
        })

        # top correlated pairs
        pairs = []
        cols = corr_df.columns.tolist()
        for i, a in enumerate(cols):
            for j, b in enumerate(cols):
                if j <= i: continue
                v = corr_df.loc[a, b]
                if pd.notna(v):
                    pairs.append((abs(float(v)), float(v), a, b))
        pairs.sort(reverse=True)
        for abs_v, v, a, b in pairs[:3]:
            d = df[[a, b]].dropna()
            if len(d) < 5: continue
            if len(d) > MAX_POINTS: d = d.sample(MAX_POINTS, random_state=42)
            direction = 'positive' if v > 0 else 'negative'
            strength = 'strong' if abs_v >= 0.7 else 'moderate' if abs_v >= 0.4 else 'weak'
            charts.append({
                'id': f"scatter_{_sid(a)}__{_sid(b)}", 'type': 'scatter', 'section': 'relationships',
                'title': f"Relationship: {a} vs {b}",
                'x': [safe_value(x) for x in d[a].tolist()], 'y': [safe_value(y) for y in d[b].tolist()],
                'x_label': a, 'y_label': b, 'color_role': 'accent',
                'explanation': f"{a} and {b} show a {strength} {direction} correlation (r = {v:.2f}). This suggests values tend to move {'together' if v>0 else 'in opposite directions'}, but correlation does not prove causation."
            })

    # numeric by category
    if continuous_cols and cat_like:
        cat = cat_like[0]
        top_cats = df[cat].astype('string').fillna('<Missing>').value_counts().head(6).index.tolist()
        for num in selected_continuous[:2]:
            series = []
            means = []
            for k in top_cats:
                vals = pd.to_numeric(df.loc[df[cat].astype('string').fillna('<Missing>') == k, num], errors='coerce').dropna()
                if len(vals) == 0: continue
                if len(vals) > 1000: vals = vals.sample(1000, random_state=42)
                series.append({'name': str(k), 'y': [safe_value(v) for v in vals.tolist()]})
                means.append((str(k), float(vals.mean())))
            if len(series) >= 2:
                means.sort(key=lambda x: x[1], reverse=True)
                charts.append({
                    'id': f"boxcat_{_sid(num)}_by_{_sid(cat)}", 'type': 'box_group', 'section': 'relationships',
                    'title': f"{num} by {cat}",
                    'series': series, 'y_label': num, 'x_label': cat, 'color_role': 'multi',
                    'explanation': f"Across {cat} groups, '{means[0][0]}' has the highest average {num} ({means[0][1]:,.2f}) while '{means[-1][0]}' has the lowest ({means[-1][1]:,.2f}). This comparison can highlight meaningful group differences."
                })

    # ---------- Time series ----------
    if datetime_cols and continuous_cols:
        dcol = datetime_cols[0]
        dser = pd.to_datetime(df[dcol], errors='coerce')
        tmp = df.copy()
        tmp[dcol] = dser
        tmp = tmp.dropna(subset=[dcol])
        if len(tmp) >= 3:
            span_days = (tmp[dcol].max() - tmp[dcol].min()).days
            if span_days > 120:
                tmp['_period'] = tmp[dcol].dt.to_period('M').astype(str)
                period_label = 'Month'
            elif span_days > 14:
                tmp['_period'] = tmp[dcol].dt.to_period('W').astype(str)
                period_label = 'Week'
            else:
                tmp['_period'] = tmp[dcol].dt.date.astype(str)
                period_label = 'Day'
            for num in selected_continuous[:2]:
                g = tmp.groupby('_period', dropna=True)[num].mean().reset_index().sort_values('_period')
                if len(g) < 2: continue
                yvals = [safe_value(v) for v in g[num].tolist()]
                # simple trend
                yclean = pd.to_numeric(g[num], errors='coerce').dropna()
                trend = 'stable'
                if len(yclean) >= 2 and float(yclean.iloc[0]) != 0:
                    change = ((float(yclean.iloc[-1]) - float(yclean.iloc[0])) / abs(float(yclean.iloc[0]))) * 100
                    if change > 5: trend = f"upward ({change:.1f}% change from first to last period)"
                    elif change < -5: trend = f"downward ({change:.1f}% change from first to last period)"
                    else: trend = f"relatively stable ({change:.1f}% change overall)"
                charts.append({
                    'id': f"trend_{_sid(num)}_over_{_sid(dcol)}", 'type': 'line', 'section': 'timeseries',
                    'title': f"{num} Trend over Time ({period_label})",
                    'x': g['_period'].astype(str).tolist(), 'y': yvals,
                    'x_label': period_label, 'y_label': f"Average {num}", 'color_role': 'trend',
                    'explanation': f"Average {num} shows a {trend} across the observed period. Time-based aggregation helps reveal patterns that raw rows can hide."
                })

    # ID column note (useful, not a meaningless chart)
    if id_cols:
        charts.append({
            'id': 'id_columns_note', 'type': 'note', 'section': 'quality',
            'title': 'Identifier Columns Detected',
            'color_role': 'info',
            'columns': id_cols[:10],
            'explanation': f"Detected identifier-like columns: {', '.join(id_cols[:10])}. These were excluded from distribution/outlier charts because IDs are unique keys, not meaningful numeric measures."
        })

    return charts
