import io, os, uuid, json, re, sqlite3
from pathlib import Path
import pandas as pd
from app.core.config import settings

def _uploads_dir() -> Path:
    p = Path(settings.resolve_path(settings.DATA_DIR))
    p.mkdir(parents=True, exist_ok=True)
    return p

def _safe_id(dataset_id: str) -> bool:
    return bool(re.fullmatch(r'[A-Za-z0-9_\-]{1,64}', dataset_id or ''))

def _meta_path(dataset_id: str) -> Path:
    return _uploads_dir() / f"{dataset_id}.meta.json"

def _pkl_path(dataset_id: str) -> Path:
    return _uploads_dir() / f"{dataset_id}.pkl"

def _sqlite_path(dataset_id: str) -> Path:
    return _uploads_dir() / f"{dataset_id}.sqlite"

def list_datasets() -> list[dict]:
    out = []
    # include demo if exists
    demo = Path(settings.resolve_path(settings.DB_PATH))
    if demo.exists():
        out.append({'dataset_id':'sales_demo','name':'Sales Demo (built-in)','rows':None,'columns':None,'kind':'demo','created_at':None})
    for mp in _uploads_dir().glob('*.meta.json'):
        try:
            out.append(json.loads(mp.read_text(encoding='utf-8')))
        except Exception:
            pass
    # sort uploads by created_at desc
    demo_items = [x for x in out if x.get('kind')=='demo']
    others = [x for x in out if x.get('kind')!='demo']
    others.sort(key=lambda x: x.get('created_at',''), reverse=True)
    return demo_items + others

def get_meta(dataset_id: str) -> dict:
    if dataset_id == 'sales_demo':
        p = Path(settings.resolve_path(settings.DB_PATH))
        if not p.exists(): raise FileNotFoundError('Demo database not found')
        # compute basic meta
        import sqlite3
        conn = sqlite3.connect(str(p))
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
        rows = 0
        cols = 0
        for t in tables:
            rows += conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            cols += len(conn.execute(f'PRAGMA table_info("{t}")').fetchall())
        conn.close()
        return {'dataset_id':'sales_demo','name':'Sales Demo (built-in)','rows':rows,'columns':cols,'kind':'demo'}
    if not _safe_id(dataset_id): raise ValueError('Invalid dataset_id')
    mp = _meta_path(dataset_id)
    if not mp.exists(): raise FileNotFoundError('Dataset not found')
    return json.loads(mp.read_text(encoding='utf-8'))

def save_meta(meta: dict) -> None:
    _meta_path(meta['dataset_id']).write_text(json.dumps(meta, ensure_ascii=False, indent=2, default=str), encoding='utf-8')

def load_df(dataset_id: str) -> pd.DataFrame:
    if dataset_id == 'sales_demo':
        # load first/main table? better load orders joined? For EDA, load a denormalized view.
        p = Path(settings.resolve_path(settings.DB_PATH))
        if not p.exists(): raise FileNotFoundError('Demo database not found')
        conn = sqlite3.connect(str(p))
        # create a friendly denormalized view for EDA
        q = '''
        SELECT o.order_id, o.order_date, o.status, o.channel,
               c.name as customer_name, c.segment, c.region,
               p.name as product_name, p.category,
               oi.quantity, oi.unit_price, oi.discount,
               ROUND(oi.quantity * oi.unit_price * (1-oi.discount), 2) as line_total,
               CASE WHEN r.return_id IS NOT NULL THEN 1 ELSE 0 END as was_returned
        FROM order_items oi
        JOIN orders o ON o.order_id = oi.order_id
        JOIN customers c ON c.customer_id = o.customer_id
        JOIN products p ON p.product_id = oi.product_id
        LEFT JOIN returns r ON r.order_id = o.order_id
        '''
        df = pd.read_sql_query(q, conn)
        conn.close()
        return df
    if not _safe_id(dataset_id): raise ValueError('Invalid dataset_id')
    p = _pkl_path(dataset_id)
    if not p.exists(): raise FileNotFoundError('Dataset not found')
    return pd.read_pickle(p)

def resolve_db_path(dataset_id: str) -> str:
    if dataset_id == 'sales_demo':
        p = Path(settings.resolve_path(settings.DB_PATH))
        if not p.exists(): raise FileNotFoundError('Demo database not found')
        return str(p.resolve())
    if not _safe_id(dataset_id): raise ValueError('Invalid dataset_id')
    p = _sqlite_path(dataset_id)
    if not p.exists():
        # try to build sqlite from pickle
        pkl = _pkl_path(dataset_id)
        if pkl.exists():
            df = pd.read_pickle(pkl)
            _write_sqlite_from_df(dataset_id, {'data': df}, p)
        else:
            raise FileNotFoundError('Dataset not found')
    return str(p.resolve())

def _sanitize_identifier(name: str, fallback: str) -> str:
    name = (name or '').strip().lower()
    name = re.sub(r'[^a-z0-9_]+', '_', name)
    name = re.sub(r'_+', '_', name).strip('_')
    if not name: name = fallback
    if name[0].isdigit(): name = f't_{name}'
    return name[:50]

def _read_csv(content: bytes) -> pd.DataFrame:
    for enc in ('utf-8','utf-8-sig','latin1','cp1252'):
        try:
            text = content.decode(enc); break
        except Exception: continue
    else:
        text = content.decode('utf-8', errors='ignore')
    try:
        return pd.read_csv(io.StringIO(text), sep=None, engine='python')
    except Exception:
        return pd.read_csv(io.StringIO(text))

def _read_excel(content: bytes, filename: str) -> dict[str, pd.DataFrame]:
    bio = io.BytesIO(content)
    sheets = pd.read_excel(bio, sheet_name=None, engine='openpyxl')
    out = {}
    used = set()
    for sheet_name, df in sheets.items():
        base = _sanitize_identifier(str(sheet_name), 'sheet')
        t = base; i=2
        while t in used: t = f"{base}_{i}"[:50]; i+=1
        used.add(t)
        df = df.dropna(how='all').dropna(axis=1, how='all')
        out[t] = df
    return out if out else {'sheet1': pd.DataFrame()}

def _clean_df(df: pd.DataFrame) -> pd.DataFrame:
    # clean columns
    cols = []; seen=set()
    for i,c in enumerate(df.columns, start=1):
        col = str(c).strip() or f'column_{i}'
        col = re.sub(r'\s+', '_', col)
        base = col; n=2
        while col in seen: col = f"{base}_{n}"; n+=1
        seen.add(col); cols.append(col)
    df = df.copy(); df.columns = cols
    # parse date-like object columns
    for c in df.columns:
        if df[c].dtype == 'object':
            sample = df[c].dropna().astype(str).head(20)
            if len(sample) > 0:
                date_like = sample.str.match(r'^\d{4}[-/]\d{1,2}[-/]\d{1,2}').mean()
                if date_like > 0.8:
                    parsed = pd.to_datetime(df[c], errors='coerce')
                    if parsed.notna().mean() > 0.8:
                        df[c] = parsed
    return df

def _write_sqlite_from_df(dataset_id: str, tables: dict[str, pd.DataFrame], path: Path) -> None:
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(str(path))
    try:
        for tname, df in tables.items():
            df2 = df.copy()
            # make columns sqlite-safe
            cols=[]; seen=set()
            for i,c in enumerate(df2.columns, start=1):
                col=_sanitize_identifier(str(c), f'col_{i}')
                base=col; n=2
                while col in seen: col=f"{base}_{n}"[:50]; n+=1
                seen.add(col); cols.append(col)
            df2.columns = cols
            # convert datetime to string for sqlite
            for c in df2.columns:
                if pd.api.types.is_datetime64_any_dtype(df2[c]):
                    df2[c] = df2[c].astype(str)
            df2.to_sql(tname, conn, index=False, if_exists='replace')
        conn.commit()
    finally:
        conn.close()

def create_dataset(filename: str, content: bytes) -> dict:
    if not content: raise ValueError('Empty file')
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(content) > max_bytes: raise ValueError(f'File too large. Max {settings.MAX_UPLOAD_MB}MB')
    name = filename or 'dataset'
    lower = name.lower()
    tables: dict[str, pd.DataFrame] = {}
    if lower.endswith('.csv'):
        df = _clean_df(_read_csv(content))
        tables[_sanitize_identifier(Path(name).stem, 'data')] = df
    elif lower.endswith('.xlsx') or lower.endswith('.xls'):
        raw = _read_excel(content, name)
        for k,v in raw.items():
            tables[k] = _clean_df(v)
    else:
        raise ValueError('Unsupported file type. Upload CSV, XLSX, or XLS.')
    if not tables: raise ValueError('No usable data found.')
    # main df for EDA = first table (or merge? keep simple)
    main_name = list(tables.keys())[0]
    main_df = tables[main_name]

    dataset_id = 'ds_' + uuid.uuid4().hex[:10]
    main_df.to_pickle(_pkl_path(dataset_id))
    _write_sqlite_from_df(dataset_id, tables, _sqlite_path(dataset_id))
    meta = {
        'dataset_id': dataset_id,
        'name': name,
        'rows': int(len(main_df)),
        'columns': int(len(main_df.columns)),
        'tables': [{'name': t, 'rows': int(len(df)), 'columns': df.columns.tolist()} for t,df in tables.items()],
        'kind': 'upload',
        'created_at': pd.Timestamp.utcnow().isoformat(),
    }
    save_meta(meta)
    return meta
