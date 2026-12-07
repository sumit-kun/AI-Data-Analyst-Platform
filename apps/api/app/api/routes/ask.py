from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from datetime import datetime, timezone
from uuid import uuid4
from app.services.agent.graph import run_agent
from app.services.dataset_store import resolve_db_path
from app.services.db.report_store import ReportStore
from app.core.config import settings

router = APIRouter()

class AskRequest(BaseModel):
    question: str
    db_id: str = 'sales_demo'  # dataset_id

def _store():
    return ReportStore(settings.resolve_path(settings.REPORT_DB_PATH))

@router.post('/ask')
def ask(req: AskRequest):
    try:
        resolve_db_path(req.db_id)
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))
    try:
        state = run_agent(req.question, db_id=req.db_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f'Agent execution failed: {e}')

    report = {
        'report_id': str(uuid4()),
        'question': req.question,
        'sql': state.get('sql','') or '',
        'result': {
            'columns': state.get('result_columns',[]) or [],
            'rows': state.get('result_rows',[]) or [],
            'row_count': int(state.get('row_count',0) or 0),
            'truncated': bool(state.get('truncated', False)),
            'execution_ms': int(state.get('execution_ms',0) or 0),
        },
        'chart_spec': state.get('chart_spec',{}) or {},
        'insights': state.get('insights',[]) or [],
        'trace': state.get('trace',[]) or [],
        'status': state.get('status','success') or 'success',
        'error': state.get('error'),
        'created_at': datetime.now(timezone.utc).isoformat(),
        'db_id': req.db_id,
    }
    try:
        _store().save_report(report)
    except Exception:
        pass
    return report
