"""Vision client with persisted cache: unchanged input/model does not repeat requests."""
import hashlib
import json
import os
import uuid
from pathlib import Path
from ai_backend import extract_drawing,SCHEMA,validate,PROMPT

ROOT=Path(__file__).resolve().parent


def read_drawing(path,source_name=None,model=None,geometry=None,force=False,api_key=None):
    path=Path(path);model=model or os.environ.get('GEMINI_MODEL','gemini-3.8-flash')
    digest=hashlib.sha256(path.read_bytes()+model.encode()+PROMPT.encode()+json.dumps(SCHEMA,sort_keys=True).encode()).hexdigest()
    folder=ROOT/'data/vision_cache';folder.mkdir(parents=True,exist_ok=True)
    target=folder/(digest+'.json')
    cached=target.exists() and not force
    if cached:
        payload=json.loads(target.read_text(encoding='utf-8'));validate(payload['drawing'],SCHEMA)
    else:
        options = {'api_key': api_key} if api_key else {}
        payload=extract_drawing(path,model=model,max_attempts=1,**options)
        temporary=folder/(digest+'.'+uuid.uuid4().hex+'.tmp')
        temporary.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
        temporary.replace(target)
    payload['source_file']=source_name or path.name
    payload['geometry']=geometry or {}
    payload['cache_hit']=cached
    payload['api_calls_this_action']=0 if cached else 1
    return payload
