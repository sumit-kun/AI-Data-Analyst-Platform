from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.services.dataset_store import load_df, get_meta, resolve_db_path
from app.services.eda import missing_summary, numeric_summary, categorical_summary
from app.core.config import settings
import json
import pandas as pd

router = APIRouter()

class ChatRequest(BaseModel):
    dataset_id: str
    message: str


def _local_answer(df, question: str) -> str:
    q = question.lower()
    if 'summary' in q or 'overview' in q or 'describe' in q:
        miss = int(df.isna().sum().sum()); dups=int(df.duplicated().sum())
        num_cols = len(df.select_dtypes(include=['number']).columns)
        cat_cols = len(df.select_dtypes(exclude=['number','datetime']).columns)
        return f"Dataset has {len(df)} rows and {len(df.columns)} columns. Missing cells: {miss}. Duplicate rows: {dups}. Numeric columns: {num_cols}. Categorical/text columns: {cat_cols}."
    if 'missing' in q:
        ms = df.isna().sum().sort_values(ascending=False); ms=ms[ms>0].head(8)
        return 'No missing values detected.' if len(ms)==0 else 'Top missing columns: ' + ', '.join([f"{i} ({int(v)})" for i,v in ms.items()])
    if 'duplicate' in q:
        return f"Duplicate rows: {int(df.duplicated().sum())}."
    if 'correl' in q:
        num=df.select_dtypes(include=['number'])
        num = num.loc[:, [c for c in num.columns if not pd.api.types.is_bool_dtype(num[c])]]
        if num.shape[1] < 2: return 'Not enough numeric columns for correlation.'
        corr=num.corr().abs(); pairs=[]
        for i,a in enumerate(corr.columns):
            for j,b in enumerate(corr.columns):
                if j<=i: continue
                v=corr.loc[a,b]
                if pd.notna(v): pairs.append((float(v),a,b))
        pairs.sort(reverse=True)
        return 'Top correlations: ' + '; '.join([f"{a} vs {b} ({v:.2f})" for v,a,b in pairs[:5]])
    if 'column' in q:
        return "Columns: " + ", ".join([str(c) for c in df.columns[:40]])
    for c in df.columns:
        if str(c).lower() in q:
            s=df[c]
            if pd.api.types.is_numeric_dtype(s):
                return f"{c}: count={int(s.count())}, min={s.min()}, max={s.max()}, mean={round(float(s.mean()),3)}, median={round(float(s.median()),3)}, missing={int(s.isna().sum())}."
            vc=s.astype('string').value_counts().head(5)
            return f"{c} top values: " + ', '.join([f"{k} ({int(v)})" for k,v in vc.items()])
    return "I can help with dataset summary, missing values, duplicates, correlations, column stats, or specific data questions. Try: 'Give me a summary' or 'Which category has highest sales?'"


def _eda_chat(df, meta, message: str) -> str:
    context = {
        'name': meta.get('name'),
        'rows': len(df),
        'columns': df.columns.tolist()[:60],
        'dtypes': {c: str(df[c].dtype) for c in df.columns[:60]},
        'missing_top': missing_summary(df)[:8],
        'numeric': numeric_summary(df)[:8],
        'categorical': categorical_summary(df)[:8],
        'duplicate_rows': int(df.duplicated().sum()),
    }
    if not settings.GROQ_API_KEY:
        return _local_answer(df, message) + "\n\n(Set GROQ_API_KEY for richer AI answers.)"
    try:
        from langchain_groq import ChatGroq
        from langchain_core.messages import SystemMessage, HumanMessage
        llm = ChatGroq(api_key=settings.GROQ_API_KEY, model=settings.GROQ_MODEL, temperature=0.2)
        resp = llm.invoke([
            SystemMessage(content="You are a data analyst. Use only the provided dataset context. Be concrete, mention numbers when available, and do not invent facts."),
            HumanMessage(content=f"Context:\n{json.dumps(context, default=str)[:12000]}\n\nQuestion: {message}")
        ])
        return resp.content if isinstance(resp.content, str) else str(resp.content)
    except Exception as e:
        return _local_answer(df, message) + f"\n\n(LLM fallback: {e})"


@router.post('/chat')
def chat(req: ChatRequest):
    try:
        df = load_df(req.dataset_id); meta = get_meta(req.dataset_id)
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {'answer': _eda_chat(df, meta, req.message)}


@router.post('/query')
def query(req: ChatRequest):
    """Unified chat endpoint: answers general questions and data questions (via SQL agent when useful)."""
    try:
        df = load_df(req.dataset_id); meta = get_meta(req.dataset_id)
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))

    q = (req.message or '').lower()
    # Heuristic: prefer EDA answer for descriptive/meta questions
    eda_keywords = [
        'summary', 'summarize', 'overview', 'describe', 'what is this dataset', 'explain this dataset',
        'what columns', 'which columns', 'column names', 'how many rows', 'how many columns',
        'missing values', 'missing data', 'duplicates', 'duplicate rows', 'data quality',
        'data types', 'dtypes', 'outliers', 'correlation', 'correlations'
    ]
    use_eda = any(k in q for k in eda_keywords)

    # Try SQL agent for analytical/data questions when GROQ is configured
    if not use_eda and settings.GROQ_API_KEY:
        try:
            resolve_db_path(req.dataset_id)  # ensure queryable
            from app.services.agent.graph import run_agent
            state = run_agent(req.message, db_id=req.dataset_id)
            if state.get('status') == 'success':
                insights = state.get('insights') or []
                row_count = int(state.get('row_count') or 0)
                cols = state.get('result_columns') or []
                # Build a friendly answer
                parts = []
                if insights:
                    parts.append(insights[0])
                    if len(insights) > 1:
                        parts.append("More insights: " + " | ".join(insights[1:3]))
                else:
                    parts.append(f"Query executed successfully. Returned {row_count} row(s).")
                parts.append(f"Rows: {row_count}. Columns: {', '.join(cols[:8])}{'...' if len(cols)>8 else ''}.")
                return {
                    'mode': 'sql',
                    'answer': "\n".join(parts),
                    'sql': state.get('sql', ''),
                    'result': {
                        'columns': cols,
                        'rows': state.get('result_rows') or [],
                        'row_count': row_count,
                    },
                    'chart_spec': state.get('chart_spec') or {},
                    'insights': insights,
                    'trace': state.get('trace') or [],
                }
            # if agent failed, fall back to EDA chat below
        except Exception:
            pass

    # EDA / fallback answer
    return {'mode': 'eda', 'answer': _eda_chat(df, meta, req.message)}
