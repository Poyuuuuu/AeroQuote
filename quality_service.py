"""Requirements confirmation, order evidence and evaluation data for the local UI."""
from contextlib import contextmanager
from datetime import date, datetime, timezone
import csv
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import uuid

from knowledge_base import numeric
from rules import quote_baseline


COST_KEYS = ('material', 'machining', 'setup', 'surface', 'other')
QUESTIONS = {
    'name': ('零件名稱', '請確認這次要報價的零件名稱。', 'text'),
    'material': ('材質', '請提供材質與牌號，例如 AL6061-T6。', 'text'),
    'quantity': ('數量', '這次需要報價幾件？請輸入正整數。', 'positive_integer'),
    'weight_kg': ('每件毛胚重量 kg', '每件毛胚重量是多少公斤？請依實際用料確認。', 'positive'),
    'hours_per_piece': ('每件加工工時', '每件實際預估加工工時是多少小時？', 'positive'),
    'material_rate': ('材料費率／kg', '請確認每公斤材料費率。', 'number'),
    'hour_rate': ('加工時薪', '請確認每小時加工費率。', 'number'),
    'setup_cost': ('整批設置費', '整批設置費是多少？無此費用可填 0。', 'number'),
    'surface_cost_per_piece': ('每件表面處理費', '每件表面處理費是多少？無此費用可填 0。', 'number'),
    'other_cost_per_piece': ('每件其他費用', '每件還有哪些其他費用？請輸入金額，無則填 0。', 'number'),
    'markup_percent': ('成本加價率 %', '請確認成本加價率，例如 15。', 'number'),
    'tax_percent': ('營業稅率 %', '請確認營業稅率，例如 5。', 'number'),
}
ORDER_COLUMNS = ['order_no', 'order_date', 'part_name', 'material', 'specification', 'quantity',
                 'unit_price', 'currency', 'tax_included', 'tax_percent', 'reviewer',
                 'source_reference', 'estimated_inputs', 'actual_costs', 'actual_hours_per_piece']


def now():
    return datetime.now(timezone.utc).isoformat()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def fingerprint(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def text(value, label, limit=4000, required=True):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f'{label}需填寫文字，長度上限 {limit}')
    return value.strip()


@contextmanager
def database(path):
    db = sqlite3.connect(path, timeout=15)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA busy_timeout=15000')
        db.execute('CREATE TABLE IF NOT EXISTS evidence (kind TEXT, id TEXT, payload TEXT NOT NULL, '
                   'PRIMARY KEY(kind,id))')
        with db:
            yield db
    finally:
        db.close()


def get_record(db, kind, ident):
    row = db.execute('SELECT payload FROM evidence WHERE kind=? AND id=?', (kind, ident)).fetchone()
    if not row:
        raise ValueError('找不到紀錄，請重新載入')
    return json.loads(row['payload'])


def put_record(db, kind, record):
    db.execute('INSERT INTO evidence VALUES (?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload',
               (kind, record['id'], encoded(record)))


def records(db, kind):
    return [json.loads(row['payload']) for row in db.execute(
        'SELECT payload FROM evidence WHERE kind=? ORDER BY rowid DESC', (kind,))]


def pending_questions(session):
    result = []
    for key, (label, question, _) in QUESTIONS.items():
        if key not in session['answers']:
            result.append(dict(key=key, label=label, question=question))
    for index, item in enumerate(session['pending']):
        key = f'pending_{index}'
        if key not in session['answers']:
            result.append(dict(key=key, label='圖面待確認', question=item))
    return result


def session_view(session):
    return dict(session, questions=pending_questions(session), fields=[
        dict(key=key, label=value[0], type=value[2]) for key, value in QUESTIONS.items()])


def validate_answer(key, value, session):
    if key.startswith('pending_'):
        if key not in {f'pending_{i}' for i in range(len(session['pending']))}:
            raise ValueError('問題編號無效')
        return text(value, '圖面確認內容')
    if key not in QUESTIONS:
        raise ValueError('未知的需求欄位')
    kind = QUESTIONS[key][2]
    if kind == 'text':
        return text(value, QUESTIONS[key][0], 500)
    number = numeric(value, QUESTIONS[key][0], kind.startswith('positive'))
    if kind == 'positive_integer' and number != int(number):
        raise ValueError('數量需為正整數')
    if (key == 'tax_percent' and number > 100) or (key == 'markup_percent' and number > 1000):
        raise ValueError('百分比超出範圍')
    return number


def normalize_order(body, is_demo=False):
    if not isinstance(body, dict):
        raise ValueError('訂單需為物件')
    record = {key: text(body.get(key), key, 1000) for key in
              ('order_no', 'order_date', 'part_name', 'material', 'specification', 'reviewer', 'source_reference')}
    try:
        record['order_date'] = date.fromisoformat(record['order_date']).isoformat()
    except ValueError:
        raise ValueError('訂單日期需為 YYYY-MM-DD') from None
    record['currency'] = text(body.get('currency'), '幣別', 8).upper()
    qty = numeric(body.get('quantity'), '數量', True)
    if qty != int(qty):
        raise ValueError('數量需為正整數')
    record['quantity'] = int(qty)
    record['unit_price'] = numeric(body.get('unit_price'), '單價', True)
    raw_tax = body.get('tax_included')
    if isinstance(raw_tax, str):
        raw_tax = {'true': True, 'false': False}.get(raw_tax.lower())
    if not isinstance(raw_tax, bool):
        raise ValueError('tax_included 需為 true 或 false')
    record['tax_included'] = raw_tax
    record['tax_percent'] = numeric(body.get('tax_percent'), '稅率')
    if record['tax_percent'] > 100:
        raise ValueError('稅率需為 0–100')
    record['net_unit_price'] = record['unit_price'] / (1 + record['tax_percent'] / 100) if raw_tax else record['unit_price']
    for key in ('estimated_inputs', 'actual_costs'):
        value = body.get(key) or {}
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                raise ValueError(f'{key} 需為 JSON 物件') from None
        if not isinstance(value, dict):
            raise ValueError(f'{key} 需為物件')
        record[key] = value
    if record['estimated_inputs']:
        result = quote_baseline(record['estimated_inputs'])
        if result['unit_price'] is None or result['quantity'] != record['quantity']:
            raise ValueError('預估成本參數須完整，數量須與訂單一致')
    if record['actual_costs']:
        if set(record['actual_costs']) != set(COST_KEYS):
            raise ValueError('實際成本需包含 material、machining、setup、surface、other 五項每件成本')
        record['actual_costs'] = {key: numeric(record['actual_costs'][key], key) for key in COST_KEYS}
    hours = body.get('actual_hours_per_piece')
    record['actual_hours_per_piece'] = None if hours in ('', None) else numeric(hours, '實際每件工時')
    record['is_demo'] = is_demo
    record['id'] = ('DEMO-' if is_demo else 'ORDER-') + record['order_no']
    record['updated_at'] = now()
    return record


def order_analysis(orders):
    series = {}
    comparisons = []
    for record in orders:
        group = tuple(str(record[key]) for key in ('part_name', 'material', 'specification', 'quantity', 'currency'))
        name = ' / '.join(group)
        series.setdefault(name, []).append(dict(order_no=record['order_no'], date=record['order_date'],
                                               price=round(record['net_unit_price'], 4)))
        if record['estimated_inputs'] and record['actual_costs']:
            baseline = quote_baseline(record['estimated_inputs'])
            expected = baseline['cost_per_piece']
            actual = sum(record['actual_costs'].values())
            components = [dict(key=key, estimated=baseline['costs'][key], actual=record['actual_costs'][key],
                               difference=record['actual_costs'][key] - baseline['costs'][key]) for key in COST_KEYS]
            hours = record['actual_hours_per_piece']
            comparisons.append(dict(id=record['id'], order_no=record['order_no'], estimated=expected,
                                    actual=actual, difference=round(actual - expected, 2),
                                    error_percent=round(abs(expected - actual) / actual * 100, 2) if actual else None,
                                    estimated_hours=record['estimated_inputs']['hours_per_piece'], actual_hours=hours,
                                    components=components, currency=record['currency']))
    return dict(series=[dict(name=name, points=sorted(points, key=lambda item: (item['date'], item['order_no'])))
                        for name, points in series.items()], comparisons=comparisons)


def validate_sample(body):
    if not isinstance(body, dict):
        raise ValueError('評估樣本格式錯誤')
    result = {key: text(body.get(key), key, 50000) for key in ('user_input', 'response', 'source_reference')}
    contexts = body.get('retrieved_contexts')
    if not isinstance(contexts, list) or not 1 <= len(contexts) <= 20:
        raise ValueError('請提供 1–20 段檢索內容')
    result['retrieved_contexts'] = [text(item, '檢索內容', 50000) for item in contexts]
    result['reference'] = text(body.get('reference', ''), '標準答案', 50000, required=False)
    result['reviewer'] = text(body.get('reviewer', ''), '確認人員', 500, required=False)
    result['reviewed'] = body.get('reviewed') is True
    if result['reviewed'] and (not result['reviewer'] or not result['reference']):
        raise ValueError('確認樣本前請填寫標準答案及確認人員')
    return result


def capture_advice(root, payload, advice, inputs, is_demo=False):
    sample = dict(id=uuid.uuid4().hex, user_input='請根據案例與成本參數說明本次報價、引用依據及待確認事項。',
                  response=advice['explanation'], source_reference=payload['source_file'],
                  retrieved_contexts=[encoded(item) for item in advice['retrieval']['results']] +
                  [encoded(dict(baseline=advice['baseline'], pending=payload['drawing']['待確認項目'], inputs=inputs,
                                confirmed_requirements=payload.get('requirement_confirmation')))],
                  reference='', reviewer='', reviewed=False, is_demo=is_demo, auto_captured=True, created_at=now(),
                  tool_trace=advice['tool_trace'], model=advice.get('model'),
                  reference_case_ids=advice['reference_case_ids'],
                  drawing_hash=fingerprint(payload), inputs_hash=fingerprint(inputs))
    with database(Path(root) / 'data/quality.sqlite3') as db:
        put_record(db, 'sample', sample)
    return sample['id']


def register_quality_service(app, root):
    from flask import jsonify, request, Response
    path = Path(root) / 'data/quality.sqlite3'
    with database(path):
        pass
    app.config['QUALITY_DB'] = path

    def connect():
        return database(app.config['QUALITY_DB'])

    @app.get('/quality')
    def quality_page():
        return app.send_static_file('quality.html')

    @app.get('/api/quality/example-drawing')
    def example_drawing():
        from ai_integration import validated_payload, form_fields
        payload = validated_payload(json.loads((Path(root) / 'data/corrected/示範支撐板.json').read_text(encoding='utf-8')))
        payload['workflow_demo'] = True
        return jsonify(drawingPayload=payload, fields=form_fields(payload))

    @app.get('/api/quality/status')
    def quality_status():
        import importlib.util
        import os
        with connect() as db:
            orders = records(db, 'order')
            samples = records(db, 'sample')
            runs = records(db, 'evaluation')
        return jsonify(orders=sum(not row['is_demo'] for row in orders),
                       demo_orders=sum(row['is_demo'] for row in orders), samples=len(samples),
                       reviewed_samples=sum(row['reviewed'] and not row['is_demo'] for row in samples),
                       gemini_configured=bool(os.environ.get('GEMINI_API_KEY')),
                       ragas_installed=importlib.util.find_spec('ragas') is not None or
                           (Path(root) / '.venv-eval/Lib/site-packages/ragas/__init__.py').is_file(),
                       evaluations=runs[:20])

    @app.post('/api/quality/sessions')
    def create_session():
        body = request.get_json()
        payload = body.get('drawingPayload')
        pending = []
        if payload:
            from ai_integration import validated_payload
            validated_payload(payload)
            pending = list(dict.fromkeys(payload['drawing']['待確認項目']))
        answers = {}
        session = dict(id=uuid.uuid4().hex, revision=0, answers=answers, pending=pending,
                       source_file=payload['source_file'] if payload else '',
                       source_hash=fingerprint(payload) if payload else None,
                       transcript=[], confirmed_by=None, created_at=now())
        supplied = body.get('answers', {})
        if not isinstance(supplied, dict):
            raise ValueError('需求欄位需為物件')
        for key, value in supplied.items():
            if value not in (None, ''):
                try:
                    answers[key] = validate_answer(key, value, session)
                except ValueError:
                    # Zero weight/time are unknown placeholders in older cases.
                    if key not in ('weight_kg', 'hours_per_piece') or value != 0:
                        raise
        question = pending_questions(session)
        session['transcript'].append(dict(role='assistant', text=question[0]['question'] if question else '需求已補齊，請核對後確認。', at=now()))
        with connect() as db:
            put_record(db, 'session', session)
        return jsonify(session_view(session))

    @app.get('/api/quality/sessions')
    def session_list():
        with connect() as db:
            return jsonify([dict(id=row['id'], name=row['answers'].get('name', '未命名需求'),
                                 confirmed_by=row['confirmed_by'], created_at=row['created_at']) for row in records(db, 'session')])

    @app.route('/api/quality/sessions/<ident>', methods=['GET', 'POST'])
    def session_detail(ident):
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            session = get_record(db, 'session', ident)
            if request.method == 'GET':
                return jsonify(session_view(session))
            body = request.get_json()
            if body.get('revision') != session['revision']:
                return jsonify(error='紀錄已更新，請重新載入再作答。'), 409
            if len(session['transcript']) > 1000:
                raise ValueError('本次確認紀錄已達上限，請建立新需求')
            action = body.get('action', 'answer')
            if action == 'confirm':
                if pending_questions(session):
                    raise ValueError('尚有未回答項目，請先完成追問')
                quote_baseline(session['answers'])
                session['confirmed_by'] = text(body.get('reviewer'), '確認人員', 500)
                session['transcript'].append(dict(role='user', text='核對並確認需求：' + session['confirmed_by'], at=now()))
            elif action == 'answer':
                key = body.get('key', '')
                answer = validate_answer(key, body.get('value'), session)
                session['answers'][key] = answer
                session['confirmed_by'] = None
                question_label = QUESTIONS[key][0] if key in QUESTIONS else session['pending'][int(key.split('_')[1])]
                session['transcript'].append(dict(role='user', text=f'{question_label}：{answer}', at=now()))
                pending = pending_questions(session)
                session['transcript'].append(dict(role='assistant', text=pending[0]['question'] if pending else '需求已補齊，請核對後確認。', at=now()))
            else:
                raise ValueError('未知操作')
            session['revision'] += 1
            put_record(db, 'session', session)
            return jsonify(session_view(session))

    @app.post('/api/quality/sessions/<ident>/apply')
    def apply_session(ident):
        payload = request.get_json().get('drawingPayload')
        with connect() as db:
            session = get_record(db, 'session', ident)
        if not session['confirmed_by'] or pending_questions(session):
            raise ValueError('請先完成需求確認')
        if session['source_hash'] != (fingerprint(payload) if payload else None):
            raise ValueError('需求紀錄屬於其他圖面，請建立本圖面的確認流程')
        return jsonify(session_view(session))

    @app.get('/api/quality/orders/template')
    def order_template():
        stream = io.StringIO()
        csv.writer(stream).writerow(ORDER_COLUMNS)
        return Response('\ufeff' + stream.getvalue(), mimetype='text/csv', headers={
            'Content-Disposition': 'attachment; filename=orders-template.csv'})

    @app.post('/api/quality/orders/import')
    def import_orders():
        file = request.files.get('file')
        if not file:
            raise ValueError('請選擇 CSV 或 JSON 檔案')
        raw = file.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError('訂單匯入上限 4 MB')
        try:
            content = raw.decode('utf-8-sig')
            data = json.loads(content) if file.filename.lower().endswith('.json') else list(csv.DictReader(io.StringIO(content)))
        except (UnicodeError, ValueError):
            raise ValueError('請使用 UTF-8 CSV 或 JSON 陣列') from None
        if not isinstance(data, list) or not 1 <= len(data) <= 1000:
            raise ValueError('每次需匯入 1–1000 筆訂單')
        normalized = []
        for index, item in enumerate(data, 1):
            try:
                normalized.append(normalize_order(item))
            except ValueError as error:
                raise ValueError(f'第 {index} 筆：{error}') from None
        if len({row['id'] for row in normalized}) != len(normalized):
            raise ValueError('同一檔案的訂單編號不可重複')
        with connect() as db:
            for row in normalized:
                put_record(db, 'order', row)
        return jsonify(imported=len(normalized))

    @app.get('/api/quality/orders')
    def list_orders():
        with connect() as db:
            orders = records(db, 'order')
        demo = request.args.get('demo') == 'true'
        orders = [row for row in orders if row['is_demo'] == demo]
        return jsonify(orders=orders, **order_analysis(orders))

    @app.get('/api/quality/orders/export')
    def export_orders():
        with connect() as db:
            orders = records(db, 'order')
        return Response(encoded([row for row in orders if not row['is_demo']]), mimetype='application/json',
                        headers={'Content-Disposition': 'attachment; filename=orders.json'})

    @app.post('/api/quality/demo')
    def create_demo():
        estimates = dict(quantity=10, weight_kg=.5, material_rate=160, hours_per_piece=1, hour_rate=700,
                         setup_cost=1000, surface_cost_per_piece=50, other_cost_per_piece=20,
                         markup_percent=15, tax_percent=5)
        with connect() as db:
            for index, price in enumerate((1092.5, 1130, 1080), 1):
                row = normalize_order(dict(order_no=f'SAMPLE-{index}', order_date=f'2026-0{index}-15',
                    part_name='示範固定板', material='AL6061-T6', specification='範例規格 A', quantity=10,
                    currency='TWD', unit_price=price, tax_included=False, tax_percent=5,
                    reviewer='示範資料', source_reference='系統合成示範，非正式訂單', estimated_inputs=estimates,
                    actual_costs=dict(material=82, machining=710 + index * 5, setup=100, surface=50, other=20),
                    actual_hours_per_piece=1.02 + index * .01), True)
                put_record(db, 'order', row)
            sample = validate_sample(dict(user_input='數量10件、每件成本950元、加價15%、稅5%，總價多少？',
                response='未稅單價1092.50元，10件未稅10925元，稅額546.25元，含稅總額11471.25元。',
                retrieved_contexts=['計價規則：未稅單價=每件成本×(1+成本加價率)，總價=未稅單價×數量×(1+稅率)。',
                                    '本次數量10件，每件成本950元，成本加價率15%，稅率5%。'],
                reference='未稅單價1092.50元，含稅總額11471.25元。', reviewer='合成示範', reviewed=True,
                source_reference='系統合成的規則計價範例'))
            sample.update(id='DEMO-EVAL-1', is_demo=True, created_at=now())
            put_record(db, 'sample', sample)
        return jsonify(message='已載入合成示範，可切換「示範資料」測試。')

    @app.route('/api/quality/samples', methods=['GET', 'POST'])
    def samples():
        with connect() as db:
            if request.method == 'GET':
                return jsonify(records(db, 'sample'))
            body = request.get_json()
            sample = validate_sample(body)
            ident = body.get('id')
            if ident:
                previous = get_record(db, 'sample', ident)
                if previous.get('auto_captured') and any(sample[key] != previous[key] for key in
                    ('user_input','response','retrieved_contexts','source_reference')):
                    raise ValueError('系統保存的原始回覆與檢索依據保留原貌，請只編輯標準答案與確認人員')
                sample = dict(previous, **sample)
            else:
                sample.update(id=uuid.uuid4().hex, is_demo=False, created_at=now())
            put_record(db, 'sample', sample)
            return jsonify(sample)

    @app.get('/api/quality/samples/export')
    def export_samples():
        demo = request.args.get('demo') == 'true'
        with connect() as db:
            samples = [row for row in records(db, 'sample') if row['reviewed'] and row['is_demo'] == demo]
        return Response('\n'.join(encoded(row) for row in samples), mimetype='application/x-ndjson', headers={
            'Content-Disposition': 'attachment; filename=ragas-dataset.jsonl'})

    @app.post('/api/quality/evaluate')
    def start_evaluation():
        from evaluation_service import start_evaluation_job
        body = request.get_json()
        return start_evaluation_job(app, root, body)

    @app.get('/api/quality/evaluations/<ident>')
    def evaluation_result(ident):
        with connect() as db:
            return jsonify(get_record(db, 'evaluation', ident))
