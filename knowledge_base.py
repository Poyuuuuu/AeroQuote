"""One CSV case store shared by Streamlit, Flask and tool-use retrieval."""
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime

ROOT=Path(__file__).resolve().parent
DEFAULT_PATH=ROOT/'data/knowledge_base.csv'
COLUMNS=['case_id','status','part_name','material','surface','unit_price','currency','quantity','quote_date','tax_included','reviewer','note','source_file','payload_json']
_thread_lock=threading.RLock()


@contextmanager
def locked(path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with _thread_lock:
        lock=path.with_suffix('.lock')
        with lock.open('a+b') as handle:
            handle.seek(0,2)
            if handle.tell()==0: handle.write(b'0');handle.flush()
            deadline=time.monotonic()+10
            while True:
                try:
                    handle.seek(0)
                    if os.name=='nt':
                        import msvcrt
                        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
                    else:
                        import fcntl
                        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic()>deadline: raise RuntimeError('知識庫正被其他程式寫入，請稍後再試')
                    time.sleep(.05)
            try: yield
            finally:
                handle.seek(0)
                if os.name=='nt': msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
                else: fcntl.flock(handle,fcntl.LOCK_UN)


def _read(path):
    if not Path(path).exists(): return []
    with Path(path).open(encoding='utf-8-sig',newline='') as stream:
        return [json.loads(row['payload_json']) for row in csv.DictReader(stream)]


def _write(path,cases):
    path=Path(path)
    fd,temp=tempfile.mkstemp(prefix='kb-',suffix='.csv',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=COLUMNS);writer.writeheader()
            for c in cases:
                row={k:c.get(k,'') for k in COLUMNS if k!='payload_json'}
                row['payload_json']=json.dumps(c,ensure_ascii=False,allow_nan=False)
                writer.writerow(row)
            stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
    finally:
        if os.path.exists(temp): os.unlink(temp)


def initialize(path=DEFAULT_PATH):
    with locked(path):
        if Path(path).exists(): return
        source=ROOT/'data/cases_corrected.json'
        seeds=[]
        if source.exists():
            for c in json.loads(source.read_text(encoding='utf-8'))['cases']:
                d=c.get('corrected_drawing_draft')
                if not d: continue
                seeds.append(dict(case_id=c['case_id'],status='draft',part_name=c['part_name'],material=d['材質']['內容'],
                    surface=d['表面處理']['內容'],unit_price=c['historical_unit_price'],currency='TWD',quantity=None,
                    quote_date=None,tax_included=None,reviewer=None,note='合成範例草稿，價格僅供操作展示',
                    source_file=Path(c['drawing_file']).name,drawing_payload=dict(source_file=Path(c['drawing_file']).name,drawing=d,requires_review=True),
                    confirmed_fields={},price_source=c['price_source_text'],currency_source='合成範例',
                    correction_notes=[],created_at=None))
        _write(path,seeds)


def list_cases(path=DEFAULT_PATH):
    initialize(path)
    with locked(path): return _read(path)


def numeric(value,name,positive=False):
    if isinstance(value,bool): raise ValueError(f'{name} 不是有效數字')
    try: value=float(value)
    except (TypeError,ValueError): raise ValueError(f'{name} 需為數字')
    if not math.isfinite(value) or value<0 or (positive and value<=0): raise ValueError(f'{name} 超出範圍')
    return value


def save_test_draft(payload,fields,inputs,baseline,note='',*,save_id=None,path=DEFAULT_PATH):
    from ai_integration import validated_payload
    from rules import quote_baseline
    validated_payload(payload)
    computed=quote_baseline(inputs)
    if computed.get('unit_price') is None: raise ValueError('請先完成成本計算')
    if baseline.get('unit_price')!=computed['unit_price']: raise ValueError('成本輸入與計價結果不一致，請重新計算')
    save_id=save_id or uuid.uuid4().hex
    if not isinstance(save_id,str) or not save_id or len(save_id)>80: raise ValueError('儲存 ID 無效')
    record=dict(case_id='TEST-'+save_id,status='test_draft',part_name=fields.get('name',''),material=fields.get('material',''),
        surface=fields.get('surface',''),unit_price=computed['unit_price'],currency='TWD',quantity=computed['quantity'],
        quote_date=None,tax_included=False,reviewer=None,note='流程測試，全部成本為假設值，非正式報價。 '+str(note)[:4000],
        source_file=payload['source_file'],drawing_payload=payload,confirmed_fields=fields,
        price_source='假設成本測試，非歷史成交價',cost_inputs=inputs,quote_result=baseline,
        created_at=datetime.now().astimezone().isoformat())
    fingerprint=hashlib.sha256(json.dumps({k:v for k,v in record.items() if k!='created_at'},sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
    record['fingerprint']=fingerprint
    initialize(path)
    with locked(path):
        cases=_read(path)
        existing=next((c for c in cases if c['case_id']==record['case_id']),None)
        if existing:
            if existing.get('fingerprint')!=fingerprint: raise ValueError('內容已變更，請重新計算後保存新版草稿')
            return existing
        cases.append(record);_write(path,cases)
    return record


def confirm_case(payload,fields,unit_price,quantity,reviewer,note='',*,tax_included=False,
                 confirmation=False,save_id=None,path=DEFAULT_PATH,cost_inputs=None,ai_feedback=None):
    from ai_integration import validated_payload
    validated_payload(payload)
    if confirmation is not True: raise ValueError('需勾選人工確認後才能寫回知識庫')
    if not isinstance(reviewer,str) or not reviewer.strip(): raise ValueError('請填寫確認人員')
    if not isinstance(fields,dict) or not str(fields.get('name','')).strip() or not str(fields.get('material','')).strip():
        raise ValueError('品名與材質不可空白')
    quantity=numeric(quantity,'報價數量',True)
    if quantity!=int(quantity): raise ValueError('數量必須為整數')
    price=numeric(unit_price,'最終單價',True)
    if not isinstance(tax_included,bool): raise ValueError('含稅條件需為布林值')
    if save_id is None: save_id=uuid.uuid4().hex
    if not isinstance(save_id,str) or not save_id or len(save_id)>80: raise ValueError('儲存 ID 無效')
    record=dict(case_id='Q-'+save_id,status='confirmed',part_name=fields['name'],material=fields['material'],
                surface=fields.get('surface',''),unit_price=price,currency='TWD',quantity=int(quantity),
                quote_date=datetime.now().astimezone().isoformat(),tax_included=tax_included,
                reviewer=reviewer.strip(),note=str(note)[:4000],source_file=payload['source_file'],
                drawing_payload=payload,confirmed_fields=fields,price_source='人工確認報價',
                created_at=datetime.now().astimezone().isoformat(),correction_notes=payload.get('correction_notes',[]))
    if cost_inputs is not None:
        from rules import quote_baseline
        baseline = quote_baseline(cost_inputs)
        if baseline['unit_price'] is None or baseline['quantity'] != int(quantity):
            raise ValueError('成本參數不完整或數量不一致，請重新計算')
        record.update(cost_inputs=cost_inputs,quote_result=baseline)
    if ai_feedback is not None:
        record['ai_feedback'] = ai_feedback
    if payload.get('requirement_confirmation'):
        record['requirement_confirmation'] = payload['requirement_confirmation']
    # Idempotency protects repeat button submissions; changed data needs a new ID.
    fingerprint=hashlib.sha256(json.dumps({k:record[k] for k in record if k not in ('created_at','quote_date')},sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
    record['fingerprint']=fingerprint
    initialize(path)
    with locked(path):
        cases=_read(path)
        existing=next((c for c in cases if c['case_id']==record['case_id']),None)
        if existing:
            if existing.get('fingerprint')!=fingerprint: raise ValueError('同一儲存 ID 的內容不同，請建立新版本')
            return existing
        cases.append(record);_write(path,cases)
    return record
