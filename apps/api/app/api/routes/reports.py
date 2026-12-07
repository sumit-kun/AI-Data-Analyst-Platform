from fastapi import APIRouter, HTTPException
from app.services.db.report_store import ReportStore
from app.core.config import settings

router = APIRouter()

def _store():
    return ReportStore(settings.resolve_path(settings.REPORT_DB_PATH))

@router.get('/reports')
def list_reports():
    return _store().list_reports()

@router.get('/reports/{report_id}')
def get_report(report_id: str):
    r = _store().get_report(report_id)
    if not r: raise HTTPException(status_code=404, detail='Report not found')
    return r
