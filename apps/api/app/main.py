from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from app.api.routes import datasets, analyze, ask, schema, reports, chat

app = FastAPI(title="AI Data Analyst Platform", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

app.include_router(datasets.router, prefix="/api")
app.include_router(analyze.router, prefix="/api")
app.include_router(ask.router, prefix="/api")
app.include_router(schema.router, prefix="/api")
app.include_router(reports.router, prefix="/api")
app.include_router(chat.router, prefix="/api")

@app.get('/api/health')
def health():
    return {'status':'ok'}

_web = Path(__file__).resolve().parents[2] / 'web'
if _web.exists():
    app.mount('/', StaticFiles(directory=str(_web), html=True), name='web')
