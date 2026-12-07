from fastapi import APIRouter, HTTPException
from app.services.tools.schema_tool import get_schema
from app.services.dataset_store import resolve_db_path

router = APIRouter()

@router.get('/schema')
def schema(db_id: str = 'sales_demo'):
    try:
        db_path = resolve_db_path(db_id)
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))
    try:
        return {'db_id': db_id, 'tables': get_schema(db_path).get('tables', [])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
