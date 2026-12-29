"""Bridge evidence-bearing drawing JSON to the existing quotation workspace."""
import json
from pathlib import Path
from ai_backend import SCHEMA, validate, extract_drawing
from case_search import search_cases, tags, drawing_text, normalize

ROOT = Path(__file__).resolve().parent
CASES = ROOT / 'data/cases_corrected.json'


def validated_payload(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get('source_file'), str):
        raise ValueError('JSON 需要 source_file 與 drawing 欄位')
    validate(payload.get('drawing'), SCHEMA)
    return payload


def form_fields(payload):
    d = validated_payload(payload)['drawing']
    def content(key):
        return d[key].get('內容') or ''
    def notes(key):
        return '；'.join(dict.fromkeys(str(r.get('圖面原文') or '') for r in d[key]
                                    if r.get('依據類型') == '標註' and r.get('圖面原文')))
    # Do not infer machining inputs, stock weight, order quantity or dimensions.
    return dict(name=content('零件名稱'), material=content('材質'), surface=content('表面處理'),
                tapSpec=notes('孔與螺紋'), chamfer=notes('倒角'),
                dimensions=notes('外形尺寸')+'；'+notes('局部特徵尺寸'), tolerance=notes('一般公差'))


def retrieve(payload, overrides=None):
    from rag import retrieve_cases
    result = retrieve_cases(payload, overrides, threshold=0., include_drafts=True)
    for item in result['results']:
        item['ranking_score'] = round(item['similarity']*100)
        item['review_status'] = item['status']
        item['price_source_text'] = item.get('price_source') or '人工確認報價'
    result['query']['features'] = result['query'].get('features', '')
    return result


def read_uploaded_pdf(image_url, filename, model=None, api_key=None):
    # Only UUID-generated upload previews are accepted. Never accept client paths.
    import re
    match = re.fullmatch(r'/uploads/([a-f0-9]{32})(?:\.preview)?\.png', str(image_url))
    if not match:
        raise ValueError('請先上傳 PDF 圖面')
    path = ROOT / 'uploads' / (match.group(1)+'.pdf')
    if not path.is_file():
        path = ROOT / 'uploads' / Path(image_url).name
    from client import read_drawing
    dxf_path=ROOT / 'uploads' / (match.group(1)+'.dxf')
    geometry=None
    if dxf_path.is_file():
        import ezdxf
        from complexity import analyze_dxf
        geometry=analyze_dxf(ezdxf.readfile(dxf_path))
    options = {'api_key': api_key} if api_key else {}
    result = read_drawing(path, source_name=filename, model=model,geometry=geometry,**options)
    result['source_file'] = Path(str(filename).replace('\\','/')).name
    return result
