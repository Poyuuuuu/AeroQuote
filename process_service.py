"""Local machining service: supplied programs, measured results and revision history."""
from contextlib import contextmanager
import json
import math
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from flask import request, jsonify, send_file


def extract_program(code):
    clean = re.sub(r'\([^)]*\)|;[^\n]*', '', code, flags=re.S)
    result = {}
    for letter, key in [('S', 'speed'), ('F', 'feed')]:
        values = [float(v) for v in re.findall(r'(?<![A-Za-z_])' + letter + r'\s*=?\s*(\d+(?:\.\d*)?)(?![\d.])', clean, re.I)]
        values = sorted(set(v for v in values if math.isfinite(v)))
        result[key] = max(values) if values else None
        result[key + 'Values'] = values
    result['tools'] = sorted(set(re.findall(r'\b(?:T|TOOL\s+CALL)\s*(\d+)', clean, re.I)))
    result['note'] = '擷取字面常數最大值；變數運算、FMAX 及控制器單位模式需人工核對。'
    return result


def validate(body):
    if not isinstance(body, dict):
        raise ValueError('案件格式錯誤')
    out = {}
    for key in ('name', 'vendor', 'material', 'machine', 'controller', 'notes', 'beforeCode', 'afterCode'):
        value = body.get(key, '')
        if not isinstance(value, str) or len(value) > (500000 if key.endswith('Code') else 10000):
            raise ValueError('文字欄位格式或長度錯誤')
        out[key] = value.strip()
    if not out['name'] or not out['vendor']:
        raise ValueError('請填寫案件名稱及廠商名稱')
    if out['controller'] not in ('FANUC', 'HEIDENHAIN', 'Siemens'):
        raise ValueError('請選擇控制器')
    for prefix in ('before', 'after'):
        for suffix in ('Time', 'Speed', 'Feed', 'Tools', 'Cost'):
            key = prefix + suffix
            raw = body.get(key)
            if raw in (None, ''):
                out[key] = None
                continue
            if isinstance(raw, bool):
                raise ValueError('數值格式錯誤')
            value = float(raw)
            if not math.isfinite(value) or value < 0 or value > 1e12:
                raise ValueError('數值必須為有限的非負數')
            if suffix == 'Tools' and not value.is_integer():
                raise ValueError('刀具數量必須是整數')
            out[key] = value
    tool_types = body.get('toolTypes', [])
    if not isinstance(tool_types, list) or any(t not in ('平銑刀', '球刀', '鑽頭', '攻牙刀', '搪刀', '其他') for t in tool_types):
        raise ValueError('刀具種類錯誤')
    out['toolTypes'] = tool_types
    files = body.get('files', {})
    if not isinstance(files, dict) or any(k not in ('before3d', 'drawing2d', 'after3d', 'beforeProgram', 'afterProgram') or not isinstance(v, str) for k, v in files.items()):
        raise ValueError('附件格式錯誤')
    out['files'] = files
    return out


def register_process_service(app, root):
    app.config.setdefault('PROCESS_DB', str(root / 'data' / 'process.sqlite3'))
    app.config.setdefault('PROCESS_UPLOADS', str(root / 'uploads' / 'process'))

    @contextmanager
    def connect():
        db = sqlite3.connect(app.config['PROCESS_DB'])
        db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, created TEXT, payload TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS files (id TEXT PRIMARY KEY, name TEXT, path TEXT)')
        try:
            with db:
                yield db
        finally:
            db.close()

    @app.get('/process')
    def process_page():
        return app.send_static_file('process.html')

    @app.post('/api/process/extract')
    def process_extract():
        body = request.get_json()
        code = body.get('code', '') if isinstance(body, dict) else None
        if not isinstance(code, str) or len(code) > 500000:
            raise ValueError('程式碼需為文字，且不超過 500,000 字元')
        return jsonify(extract_program(code))

    @app.post('/api/process/files')
    def process_upload():
        file = request.files.get('file')
        if not file or not file.filename:
            raise ValueError('請選擇檔案')
        name = file.filename.replace('\\', '/').split('/')[-1]
        suffix = Path(name).suffix.lower()
        if suffix not in ('.stl', '.step', '.stp', '.igs', '.iges', '.obj', '.pdf', '.png', '.jpg', '.jpeg', '.dxf', '.nc', '.txt', '.tap', '.mpf', '.spf', '.h', '.eia'):
            raise ValueError('不支援此檔案格式')
        data = file.read()
        if not data:
            raise ValueError('檔案不可為空')
        token = uuid.uuid4().hex
        folder = Path(app.config['PROCESS_UPLOADS'])
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (token + suffix)
        path.write_bytes(data)
        with connect() as db:
            db.execute('INSERT INTO files VALUES (?,?,?)', (token, name, str(path)))
        return jsonify(id=token, name=name)

    @app.get('/api/process/files/<token>')
    def process_download(token):
        with connect() as db:
            row = db.execute('SELECT * FROM files WHERE id=?', (token,)).fetchone()
        if not row:
            return jsonify(error='找不到附件'), 404
        return send_file(row['path'], as_attachment=True, download_name=row['name'])

    def hydrate(row, db):
        item = json.loads(row['payload'])
        item.update(id=row['id'], created=row['created'])
        item['attachments'] = {}
        for key, token in item['files'].items():
            file = db.execute('SELECT name FROM files WHERE id=?', (token,)).fetchone()
            if file:
                item['attachments'][key] = {'id': token, 'name': file['name']}
        return item

    @app.get('/api/process/cases')
    def process_list():
        with connect() as db:
            rows = db.execute('SELECT * FROM records ORDER BY created DESC, id DESC').fetchall()
            return jsonify([{'id': r['id'], 'created': r['created'], **{k: json.loads(r['payload'])[k] for k in ('name', 'vendor', 'material')}} for r in rows])

    @app.get('/api/process/cases/<token>')
    def process_get(token):
        with connect() as db:
            row = db.execute('SELECT * FROM records WHERE id=?', (token,)).fetchone()
            if not row:
                return jsonify(error='找不到案件'), 404
            return jsonify(hydrate(row, db))

    @app.post('/api/process/cases')
    def process_save():
        data = validate(request.get_json())
        with connect() as db:
            for token in data['files'].values():
                if not db.execute('SELECT 1 FROM files WHERE id=?', (token,)).fetchone():
                    raise ValueError('附件不存在，請重新上傳')
            token, now = uuid.uuid4().hex, datetime.now(timezone.utc).isoformat()
            db.execute('INSERT INTO records VALUES (?,?,?)', (token, now, json.dumps(data, ensure_ascii=False)))
            return jsonify(hydrate(db.execute('SELECT * FROM records WHERE id=?', (token,)).fetchone(), db)), 201
