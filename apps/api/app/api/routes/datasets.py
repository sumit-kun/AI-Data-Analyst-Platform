from fastapi import APIRouter, UploadFile, File, HTTPException
import pandas as pd
from app.services.dataset_store import create_dataset, list_datasets, get_meta, load_df
from app.services.eda import profile_dataset, safe_value

router = APIRouter()

@router.post('/upload')
async def upload(file: UploadFile = File(...)):
    try:
        content = await file.read()
        return create_dataset(file.filename or 'dataset', content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f'Upload failed: {e}')

@router.get('/datasets')
def datasets():
    return {'datasets': list_datasets()}

@router.get('/datasets/{dataset_id}/profile')
def profile(dataset_id: str):
    try:
        meta = get_meta(dataset_id)
        df = load_df(dataset_id)
        return profile_dataset(df, dataset_id, meta.get('name', dataset_id), 0)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get('/datasets/{dataset_id}/preview')
def preview(dataset_id: str, limit: int = 50, offset: int = 0):
    try:
        df = load_df(dataset_id)
        limit = max(1, min(limit, 200)); offset = max(0, offset)
        part = df.iloc[offset:offset+limit]
        rows = part.where(pd.notnull(part), None).to_dict(orient='records')
        safe_rows = [{k: safe_value(v) for k,v in r.items()} for r in rows]
        return {'rows': safe_rows, 'total': int(len(df)), 'offset': offset, 'limit': limit, 'columns': df.columns.tolist()}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
