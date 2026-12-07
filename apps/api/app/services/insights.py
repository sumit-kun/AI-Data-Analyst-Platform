import numpy as np
import pandas as pd
import re
from app.services.eda import infer_kind


def _sid(s: str) -> str:
    s = re.sub(r'[^A-Za-z0-9_]+', '_', str(s)).strip('_')
    return s[:60] or 'col'


def _pct(part, whole):
    return (part / whole * 100) if whole else 0.0


def _is_id_like(name: str, s: pd.Series, n_rows: int) -> bool:
    lname = str(name).lower().strip()
    tokens = ['id', 'uuid', 'guid', 'code', 'key']
    looks = any(lname == t or lname.endswith('_' + t) or lname.startswith(t + '_') for t in tokens)
    nunique = s.nunique(dropna=True)
    ratio = (nunique / n_rows) if n_rows else 0
    return looks and ratio > 0.8


def _num_cols(df: pd.DataFrame):
    cols = []
    for c in df.columns:
        s = df[c]
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            if not _is_id_like(c, s, len(df)):
                cols.append(c)
    return cols


def _cat_cols(df: pd.DataFrame):
    out = []
    for c in df.columns:
        if infer_kind(df[c]) in ('categorical', 'boolean'):
            out.append(c)
        elif pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c]):
            # low-cardinality numeric can be category-like
            s = df[c].dropna()
            if len(s) and s.nunique() <= 12 and (s.nunique()/max(len(df),1)) < 0.05 and not _is_id_like(c, s, len(df)):
                out.append(c)
    return out


def _insight(category, severity, score, title, finding, evidence, interpretation, importance, recommendation, chart_id=None):
    return {
        'category': category,
        'severity': severity,
        'score': round(float(score), 2),
        'title': title,
        'finding': finding,
        'evidence': evidence,
        'interpretation': interpretation,
        'importance': importance,
        'recommendation': recommendation,
        'chart_id': chart_id,
        # backward compatible fields for existing UI
        'what': finding,
        'why': importance,
        'indicates': interpretation,
        'next': recommendation,
    }


def generate_insights(df: pd.DataFrame, numeric: list[dict], categorical: list[dict], missing: list[dict]) -> dict:
    insights = []
    n = len(df)
    cols = list(df.columns)

    # Data quality: missing
    high_missing = [m for m in missing if m.get('missing_pct', 0) >= 20]
    for m in sorted(high_missing, key=lambda x: x['missing_pct'], reverse=True)[:4]:
        pct = float(m['missing_pct'])
        sev = 'high' if pct >= 50 else 'medium'
        score = 70 + min(25, pct / 4)
        insights.append(_insight(
            'Data Quality Warnings', sev, score,
            f"High missingness in '{m['column']}'",
            f"'{m['column']}' has substantial missing data.",
            f"{m['missing']:,} of {n:,} rows are missing ({pct:.2f}%).",
            "This pattern suggests incomplete capture, optional fields, or an upstream data issue. Missingness at this level can bias summaries and model outputs.",
            "High missingness reduces trust in any metric using this column and may distort comparisons.",
            "Confirm whether the field is required. If needed, impute with a documented rule, or exclude the column from calculations until fixed.",
            chart_id='missing_bar' if any(x.get('id') == 'missing_bar' for x in []) else 'missing_bar'
        ))

    # Duplicates
    dups = int(df.duplicated().sum())
    if dups > 0:
        pct = _pct(dups, n)
        sev = 'high' if pct >= 10 else 'medium'
        score = 65 + min(25, pct)
        insights.append(_insight(
            'Data Quality Warnings', sev, score,
            'Duplicate rows detected',
            'The dataset contains repeated rows.',
            f"{dups:,} duplicate rows found ({pct:.2f}% of dataset).",
            "Duplicates often come from repeated ingestion, export issues, or missing unique keys.",
            "Duplicate rows can inflate counts, revenue totals, and averages.",
            "Inspect duplicates and deduplicate using a business key (e.g., order/transaction/customer ID + date).",
            chart_id='quality_overview'
        ))

    # Constant columns
    for c in cols:
        nun = df[c].nunique(dropna=False)
        if nun <= 1:
            val = df[c].dropna().iloc[0] if df[c].notna().any() else 'all missing'
            insights.append(_insight(
                'Data Quality Warnings', 'low', 45,
                f"Constant column '{c}'",
                f"'{c}' does not vary in the dataset.",
                f"Only 1 unique value detected (example: {val!r}).",
                "A constant column carries no analytical signal for segmentation or prediction.",
                "Keeping constant columns adds noise and clutter to analysis.",
                "Drop it from reporting/models unless it is required for schema completeness.",
                chart_id='quality_overview'
            ))

    # Outliers / skewness from numeric summary
    for col in numeric:
        name = col['column']
        count = col.get('count') or 0
        out = int(col.get('outliers_iqr') or 0)
        if count > 0 and out > 0:
            pct = _pct(out, count)
            if pct >= 1:
                skew = col.get('skewness')
                sev = 'medium' if pct < 10 else 'high'
                score = 55 + min(30, pct * 1.5)
                skew_note = f" Skewness is {skew:.2f}." if isinstance(skew, (int, float)) else ""
                insights.append(_insight(
                    'Anomalies', sev, score,
                    f"Outliers detected in '{name}'",
                    f"'{name}' contains values far outside its typical range.",
                    f"{out:,} rows ({pct:.2f}%) are outside the 1.5×IQR range (Q1={col.get('q1')}, Q3={col.get('q3')}, IQR={col.get('iqr')}).{skew_note}",
                    "These points may be legitimate extremes (e.g., premium purchases) or data-entry/system errors.",
                    "Outliers can heavily influence averages, trends, and model behavior.",
                    "Review extreme records, verify source accuracy, and consider robust metrics (median) or capping for modeling.",
                    chart_id=f"box_{_sid(name)}"
                ))

        skew = col.get('skewness')
        if isinstance(skew, (int, float)) and abs(skew) > 1 and count >= 20:
            direction = 'right-skewed' if skew > 0 else 'left-skewed'
            tail = 'high' if skew > 0 else 'low'
            insights.append(_insight(
                'Important Patterns', 'low', 48 + min(15, abs(skew) * 3),
                f"Skewed distribution for '{name}'",
                f"'{name}' is {direction}.",
                f"Skewness = {skew:.2f}; mean = {col.get('mean')}, median = {col.get('median')}.",
                f"Most values cluster on one side with a longer {tail}-value tail. Mean and median differ, which is typical for skewed data.",
                "Skew affects how 'typical' values should be reported and can break assumptions in some statistical models.",
                "Use median/IQR for reporting and consider a log transform when modeling.",
                chart_id=f"hist_{_sid(name)}"
            ))

    # Correlations
    num_df = df[_num_cols(df)].select_dtypes(include=[np.number])
    num_df = num_df.loc[:, [c for c in num_df.columns if not pd.api.types.is_bool_dtype(num_df[c])]]
    corr_pairs = []
    if num_df.shape[1] >= 2:
        corr = num_df.corr(numeric_only=True)
        cols_num = corr.columns.tolist()
        for i, a in enumerate(cols_num):
            for j, b in enumerate(cols_num):
                if j <= i: continue
                v = corr.loc[a, b]
                if pd.notna(v) and abs(float(v)) >= 0.5:
                    corr_pairs.append((abs(float(v)), float(v), a, b))
        corr_pairs.sort(reverse=True)
        for abs_v, v, a, b in corr_pairs[:5]:
            direction = 'positive' if v > 0 else 'negative'
            strength = 'strong' if abs_v >= 0.7 else 'moderate'
            sev = 'medium' if abs_v >= 0.85 else 'low'
            insights.append(_insight(
                'Important Patterns', sev, 55 + abs_v * 25,
                f"{strength.title()} {direction} correlation: {a} and {b}",
                f"'{a}' and '{b}' move {'together' if v>0 else 'in opposite directions'}.",
                f"Pearson correlation = {v:.3f} (|r|={abs_v:.3f}, {strength} {direction}).",
                "This indicates a linear relationship in the observed data. It may reflect a real linkage, a shared driver, or a derived metric.",
                "Correlated features can be useful signals but can also cause multicollinearity in models.",
                "Validate with domain context and scatter plot review before using for decisions or causal claims.",
                chart_id=f"scatter_{_sid(a)}__{_sid(b)}" if abs_v >= 0.4 else 'corr_heatmap'
            ))

    # Category dominance / imbalance
    for col in categorical[:8]:
        name = col.get('column')
        top_values = col.get('top_values') or []
        unique = int(col.get('unique') or 0)
        if not top_values or n == 0:
            continue
        top = top_values[0]
        top_pct = _pct(int(top['count']), n)
        if top_pct >= 60:
            sev = 'medium' if top_pct < 85 else 'high'
            insights.append(_insight(
                'Important Patterns', sev, 50 + min(30, (top_pct - 50) * 0.8),
                f"Category concentration in '{name}'",
                f"One category dominates '{name}'.",
                f"Top category '{top['value']}' appears in {int(top['count']):,}/{n:,} rows ({top_pct:.2f}%). Unique categories: {unique}.",
                "The distribution is imbalanced, so aggregate metrics may mostly reflect the dominant category.",
                "Imbalance can hide underperforming or minority segments.",
                "Segment KPIs by category and check whether the dominance is expected for the business/process.",
                chart_id=f"cat_{_sid(name)}"
            ))
        # rare categories
        rare = int(col.get('rare_categories') or 0)
        if rare >= 3 and unique >= 10:
            insights.append(_insight(
                'Anomalies', 'low', 42 + min(10, rare),
                f"Many rare categories in '{name}'",
                f"'{name}' has a long tail of infrequent values.",
                f"{rare} categories each represent less than 1% of rows (total unique: {unique}).",
                "This can indicate high cardinality, inconsistent labels, or genuinely sparse segments.",
                "Rare categories complicate grouping and may create noisy charts/models.",
                "Consider grouping rare values into 'Other' or standardizing labels.",
                chart_id=f"cat_{_sid(name)}"
            ))

    # Simple business-style concentration insight (if a money-like numeric exists)
    money_like = [c for c in num_df.columns if any(k in str(c).lower() for k in ['revenue', 'sales', 'amount', 'price', 'profit', 'total'])]
    cat_like = [c for c in _cat_cols(df) if c in df.columns]
    if money_like and cat_like:
        mcol = money_like[0]
        ccol = cat_like[0]
        try:
            grp = df.groupby(df[ccol].astype('string').fillna('<Missing>'))[mcol].sum(numeric_only=True).sort_values(ascending=False)
            total = float(grp.sum())
            if total > 0 and len(grp) >= 3:
                top3 = float(grp.head(3).sum())
                share = _pct(top3, total)
                if share >= 50:
                    insights.append(_insight(
                        'Key Discoveries', 'medium', 72,
                        f"{mcol} concentration by {ccol}",
                        f"A small number of {ccol} values contribute most of {mcol}.",
                        f"Top 3 {ccol} categories contribute {share:.2f}% of total {mcol} ({top3:,.2f} of {total:,.2f}).",
                        "Performance is concentrated, meaning results depend heavily on a few segments.",
                        "Changes in these top segments can materially move overall totals.",
                        f"Drill into top {ccol} segments and compare margin/volume/return drivers to protect them.",
                        chart_id=f"cat_{_sid(ccol)}"
                    ))
        except Exception:
            pass

    # Time trend insight
    date_cols = [c for c in df.columns if infer_kind(df[c]) == 'datetime']
    if date_cols and len(num_df.columns) > 0:
        dcol = date_cols[0]
        mcol = money_like[0] if money_like else list(num_df.columns)[0]
        try:
            tmp = df[[dcol, mcol]].copy()
            tmp[dcol] = pd.to_datetime(tmp[dcol], errors='coerce')
            tmp[mcol] = pd.to_numeric(tmp[mcol], errors='coerce')
            tmp = tmp.dropna()
            if len(tmp) >= 5:
                span_days = (tmp[dcol].max() - tmp[dcol].min()).days
                if span_days > 120:
                    tmp['_p'] = tmp[dcol].dt.to_period('M').astype(str)
                elif span_days > 14:
                    tmp['_p'] = tmp[dcol].dt.to_period('W').astype(str)
                else:
                    tmp['_p'] = tmp[dcol].dt.date.astype(str)
                g = tmp.groupby('_p')[mcol].mean()
                if len(g) >= 2 and float(g.iloc[0]) != 0:
                    change = ((float(g.iloc[-1]) - float(g.iloc[0])) / abs(float(g.iloc[0]))) * 100
                    if abs(change) >= 5:
                        direction = 'increased' if change > 0 else 'decreased'
                        insights.append(_insight(
                            'Key Discoveries', 'medium', 68,
                            f"{mcol} trend over time",
                            f"Average {mcol} {direction} over the observed period.",
                            f"First-period average = {float(g.iloc[0]):,.2f}, last-period average = {float(g.iloc[-1]):,.2f} ({change:+.2f}%).",
                            "This indicates a directional shift rather than random fluctuation (based on period averages).",
                            "Trend direction can inform planning, forecasting, and anomaly investigation.",
                            "Break the trend down by category/region to identify what is driving the change.",
                            chart_id=f"trend_{_sid(mcol)}_over_{_sid(dcol)}"
                        ))
        except Exception:
            pass

    # fallback
    if not insights:
        insights.append(_insight(
            'Opportunities for Further Investigation', 'low', 20,
            'No major automated red flags detected',
            'Initial automated checks did not find severe issues.',
            f"Checked {len(cols)} columns across {n:,} rows for missingness, duplicates, outliers, skewness, correlations, and category imbalance.",
            "The dataset appears reasonably clean for first-pass exploration.",
            "You can move from quality checks to business/domain questions.",
            "Use AI Chat to ask targeted questions (e.g., top drivers, trends, segment comparisons).",
            chart_id='quality_overview'
        ))

    # rank and group
    insights.sort(key=lambda x: (x.get('score', 0), {'high':3,'medium':2,'low':1}.get(x.get('severity','low'),1)), reverse=True)
    # dedupe by title
    seen = set(); deduped = []
    for ins in insights:
        k = ins['title']
        if k in seen: continue
        seen.add(k); deduped.append(ins)
    insights = deduped[:18]

    category_order = ['Key Discoveries', 'Important Patterns', 'Data Quality Warnings', 'Anomalies', 'Opportunities for Further Investigation']
    grouped = {k: [i for i in insights if i.get('category') == k] for k in category_order}
    # include any other categories
    for i in insights:
        if i.get('category') not in grouped:
            grouped.setdefault(i['category'], []).append(i)

    # Executive summary
    top = insights[:3]
    dq = [i for i in insights if i['category'] == 'Data Quality Warnings']
    pats = [i for i in insights if i['category'] in ('Important Patterns','Key Discoveries')]
    anoms = [i for i in insights if i['category'] == 'Anomalies']
    summary = {
        'dataset_overview': f"Dataset '{df.attrs.get('name','selected dataset')}' contains {n:,} rows and {len(cols)} columns ({len(_num_cols(df))} numeric, {len(_cat_cols(df))} categorical/binary).",
        'key_discoveries': [i['finding'] for i in top],
        'major_relationships': [i['title'] for i in pats if 'correlation' in i['title'].lower() or 'trend' in i['title'].lower()][:3],
        'data_quality_issues': [i['title'] for i in dq][:4],
        'unusual_observations': [i['title'] for i in anoms][:4],
        'recommended_next_analyses': [i['recommendation'] for i in top[:3]],
    }

    return {
        'insights': insights,
        'grouped': grouped,
        'summary': summary,
        'counts': {k: len(v) for k, v in grouped.items()},
        'total': len(insights),
    }
