from fastapi import APIRouter, HTTPException
from app.services.dataset_store import get_meta, load_df
from app.services.eda import numeric_summary, categorical_summary, missing_summary, correlation_matrix
from app.services.charts import build_charts
from app.services.insights import generate_insights

router = APIRouter()

@router.get('/datasets/{dataset_id}/analyze')
def analyze(dataset_id: str):
    try:
        meta = get_meta(dataset_id)
        df = load_df(dataset_id)
        # attach name for insight summary context
        try:
            df.attrs['name'] = meta.get('name', dataset_id)
        except Exception:
            pass
        num = numeric_summary(df)
        cat = categorical_summary(df)
        miss = missing_summary(df)
        corr = correlation_matrix(df)
        charts = build_charts(df)
        insight_report = generate_insights(df, num, cat, miss)
        insights = insight_report.get('insights', []) if isinstance(insight_report, dict) else (insight_report or [])
        return {
            'dataset_id': dataset_id,
            'name': meta.get('name', dataset_id),
            'rows': len(df),
            'columns': len(df.columns),
            'numeric_summary': num,
            'categorical_summary': cat,
            'missing_summary': miss,
            'correlation': corr,
            'charts': charts,
            'insights': insights,               # backward compatible (list)
            'insight_report': insight_report,   # new structured report
        }
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
