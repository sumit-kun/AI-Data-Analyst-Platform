import numpy as np
import pandas as pd
from typing import Any

def infer_kind(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s): return 'boolean'
    if pd.api.types.is_datetime64_any_dtype(s): return 'datetime'
    if pd.api.types.is_numeric_dtype(s): return 'numerical'
    # object: check cardinality
    nunique = s.nunique(dropna=True)
    if nunique <= max(30, int(len(s)*0.05)): return 'categorical'
    return 'text'

def safe_value(v: Any):
    if isinstance(v, (np.integer,)): return int(v)
    if isinstance(v, (np.floating,)):
        if np.isnan(v) or np.isinf(v): return None
        return float(v)
    if isinstance(v, (np.bool_,)): return bool(v)
    if pd.isna(v): return None
    if isinstance(v, pd.Timestamp): return v.isoformat()
    return v

def df_sample(df: pd.DataFrame, n: int = 10) -> list[dict[str, Any]]:
    return [{k: safe_value(v) for k,v in row.items()} for row in df.head(n).to_dict(orient='records')]

def profile_dataset(df: pd.DataFrame, dataset_id: str, name: str, size_bytes: int) -> dict:
    cols = []
    for c in df.columns:
        s = df[c]
        kind = infer_kind(s)
        missing = int(s.isna().sum())
        cols.append({
            'name': c,
            'dtype': str(s.dtype),
            'kind': kind,
            'non_null': int(s.notna().sum()),
            'missing': missing,
            'missing_pct': round((missing/len(df))*100, 2) if len(df) else 0.0,
            'unique': int(s.nunique(dropna=True)),
        })
    return {
        'dataset_id': dataset_id,
        'name': name,
        'rows': int(len(df)),
        'columns': int(len(df.columns)),
        'size_bytes': size_bytes,
        'duplicate_rows': int(df.duplicated().sum()),
        'memory_mb': round(df.memory_usage(deep=True).sum() / (1024*1024), 3),
        'column_info': cols,
        'sample_rows': df_sample(df, 10),
    }

def numeric_summary(df: pd.DataFrame) -> list[dict]:
    out = []
    for c in df.columns:
        s = df[c]
        if not pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
            continue
        x = s.dropna()
        if len(x) == 0:
            continue
        q1 = float(x.quantile(0.25)); q3 = float(x.quantile(0.75)); iqr = q3-q1
        lower = q1 - 1.5*iqr; upper = q3 + 1.5*iqr
        outliers_iqr = int(((x < lower) | (x > upper)).sum())
        mean = float(x.mean()); std = float(x.std(ddof=0)) if len(x)>1 else 0.0
        z_outliers = int((np.abs((x-mean)/(std if std else 1)) > 3).sum()) if std else 0
        out.append({
            'column': c,
            'count': int(x.count()),
            'mean': round(mean,4), 'median': round(float(x.median()),4),
            'mode': safe_value(x.mode().iloc[0]) if not x.mode().empty else None,
            'std': round(std,4), 'variance': round(float(x.var(ddof=0)),4),
            'min': safe_value(x.min()), 'max': safe_value(x.max()),
            'q1': round(q1,4), 'q3': round(q3,4), 'iqr': round(iqr,4),
            'p5': round(float(x.quantile(0.05)),4), 'p95': round(float(x.quantile(0.95)),4),
            'skewness': round(float(x.skew()),4) if len(x)>2 else None,
            'kurtosis': round(float(x.kurt()),4) if len(x)>3 else None,
            'outliers_iqr': outliers_iqr,
            'outliers_zscore': z_outliers,
        })
    return out

def categorical_summary(df: pd.DataFrame) -> list[dict]:
    out = []
    for c in df.columns:
        s = df[c]
        kind = infer_kind(s)
        if kind not in ('categorical','boolean'):
            continue
        vc = s.astype('string').fillna('<Missing>').value_counts().head(10)
        out.append({
            'column': c,
            'unique': int(s.nunique(dropna=True)),
            'top_values': [{'value': str(k), 'count': int(v)} for k,v in vc.items()],
            'most_frequent': str(vc.index[0]) if len(vc) else None,
            'least_frequent': str(vc.index[-1]) if len(vc) else None,
            'rare_categories': int((s.value_counts(normalize=True) < 0.01).sum()),
        })
    return out

def missing_summary(df: pd.DataFrame) -> list[dict]:
    out = []
    for c in df.columns:
        m = int(df[c].isna().sum())
        out.append({'column': c, 'missing': m, 'missing_pct': round((m/len(df))*100,2) if len(df) else 0.0})
    out.sort(key=lambda x: x['missing_pct'], reverse=True)
    return out

def correlation_matrix(df: pd.DataFrame) -> dict:
    num = df.select_dtypes(include=[np.number])
    # drop bools
    num = num.loc[:, [c for c in num.columns if not pd.api.types.is_bool_dtype(num[c])]]
    if num.shape[1] < 2:
        return {'columns': [], 'values': []}
    corr = num.corr(numeric_only=True).round(4).fillna(0)
    return {'columns': corr.columns.tolist(), 'values': corr.values.tolist()}
