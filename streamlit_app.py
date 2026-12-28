"""PPT-aligned interface: render → extract/review → RAG → quote → CSV feedback."""
import copy
import hashlib
import io
import json
from pathlib import Path
import uuid
import streamlit as st
from ai_integration import validated_payload
from client import read_drawing
from render import render_document
from rag import drawing_query,retrieve_cases
from rules import quote_baseline
from knowledge_base import DEFAULT_PATH,list_cases,confirm_case,save_test_draft
from llm_tooluse import generate_advice

ROOT=Path(__file__).resolve().parent
st.set_page_config(page_title='CNC AI 報價助手',layout='wide')
st.title('CNC 圖面分析與 AI 報價助手')
st.caption('Streamlit · Vision LLM · RAG · CSV 知識庫。新報價仍需人工確認。')
for key,value in {'payload':None,'preview':None,'uploaded_path':None,'geometry':{},'retrieval':None,'baseline':None,'advice':None,'overrides':{},'inputs':None,'revision':0,'save_id':uuid.uuid4().hex}.items():
    if key not in st.session_state: st.session_state[key]=value
S=st.session_state


def accept_payload(payload):
    validated_payload(payload)
    S.payload=copy.deepcopy(payload);S.revision+=1
    S.retrieval=None;S.baseline=None;S.advice=None;S.inputs=None
    S.overrides=drawing_query(payload);S.save_id=uuid.uuid4().hex


def display_error(exc):
    st.error(str(exc))


with st.sidebar:
    st.header('分析設定')
    dpi=st.slider('渲染 DPI',72,300,150)
    line_width=st.slider('線寬倍率',.1,3.,.5,.1)
    font=st.text_input('中文字型','Microsoft JhengHei')
    model=st.text_input('Gemini Vision 模型','gemini-3.8-flash')
    st.caption('金鑰從後端 GEMINI_API_KEY 讀取，不在頁面輸入。')
    threshold=st.slider('RAG 相似度門檻',0.,1.,.3,.01)
    drafts=st.checkbox('包含三筆修正版草稿（開發測試）',True)
    st.caption('關閉後只查詢正式人工確認案件。')
    st.divider()
    st.write('知識庫：CSV，本機持久儲存')
    rows=list_cases()
    st.write(f"正式案件 {sum(c['status']=='confirmed' for c in rows)} / 草稿 {sum(c['status']=='draft' for c in rows)}")
    if DEFAULT_PATH.exists():
        # Export formula-safe cells; primary CSV stores exact original evidence.
        import csv
        source=io.StringIO(DEFAULT_PATH.read_text(encoding='utf-8-sig'));export=io.StringIO()
        writer=csv.writer(export)
        for row in csv.reader(source): writer.writerow(["'"+v if v.startswith(('=','+','-','@')) else v for v in row])
        st.download_button('下載知識庫 CSV',data='\ufeff'+export.getvalue(),file_name='knowledge_base.csv',mime='text/csv')

tabs=st.tabs(['1 上傳與分析','2 抽取與校正','3 案例檢索','4 報價與確認'])
with tabs[0]:
    uploaded=st.file_uploader('上傳 DXF / PDF / PNG / JPG',type=['dxf','pdf','png','jpg','jpeg'])
    if st.button('載入並渲染圖面',disabled=uploaded is None):
        try:
            if uploaded.size>25*1024*1024: raise ValueError('檔案上限 25 MB')
            folder=ROOT/'uploads';folder.mkdir(exist_ok=True)
            token=uuid.uuid4().hex;path=folder/(token+Path(uploaded.name).suffix.lower());path.write_bytes(uploaded.getvalue())
            preview=folder/(token+'.preview.png')
            with st.spinner('渲染與幾何分析…'): geometry=render_document(path,preview,dpi=dpi,line_width=line_width,font=font)
            S.uploaded_path=str(path);S.preview=str(preview);S.geometry=geometry;S.source_name=uploaded.name
            S.payload=None;S.retrieval=None;S.baseline=None;S.advice=None;S.inputs=None;S.revision+=1
            st.success('圖面已載入；尚未呼叫 AI。')
        except Exception as exc: display_error(exc)
    if S.preview:
        st.image(S.preview,caption=S.get('source_name','圖面預覽'))
        for warning in S.geometry.get('warnings',[]): st.warning(warning)
        if S.geometry.get('complexity') is not None:
            st.metric('DXF 複雜度（0–10）',S.geometry['complexity'])
            st.json(S.geometry)
    if st.button('Vision LLM 抽取欄位',disabled=S.uploaded_path is None):
        try:
            source=Path(S.uploaded_path)
            media=Path(S.preview) if source.suffix.lower()=='.dxf' else source
            with st.spinner('AI 讀圖（相同輸入優先讀快取）…'):
                payload=read_drawing(media,source_name=S.source_name,model=model,geometry=S.geometry)
            accept_payload(payload)
            st.success('讀圖完成；'+('使用快取，API 用量 0。' if payload['cache_hit'] else '已呼叫 Vision API，請校正欄位。'))
        except Exception as exc: display_error(exc)
    st.divider()
    saved=st.file_uploader('或匯入已保存的讀圖 JSON（API 用量 0）',type=['json'])
    if st.button('匯入 JSON',disabled=saved is None):
        try:
            accept_payload(json.loads(saved.getvalue().decode('utf-8-sig')))
            S.preview=None;S.uploaded_path=None;S.geometry=S.payload.get('geometry',{})
            st.success('JSON 已匯入，請進入校正頁。')
        except Exception as exc: display_error(exc)

with tabs[1]:
    if not S.payload: st.info('請先上傳並抽取，或匯入 JSON。')
    else:
        st.caption('完整欄位可修改，原始標註請保留。套用修正不代表完成最終報價確認。')
        edited=st.text_area('完整讀圖 JSON',json.dumps(S.payload,ensure_ascii=False,indent=2),height=420,key=f'editor-{S.revision}')
        if st.button('驗證並套用校正'):
            try:
                new=json.loads(edited);new['original_payload']=S.payload.get('original_payload',{'drawing':S.payload['drawing'],'source_file':S.payload['source_file']})
                new['correction_notes']=list(new.get('correction_notes',[]))+['使用者於 Streamlit 校正頁套用修正']
                accept_payload(new);st.success('修正已套用，先前檢索與報價已清除。');st.rerun()
            except Exception as exc: display_error(exc)
        for item in S.payload['drawing']['待確認項目']: st.warning(item)
        st.download_button('下載目前讀圖 JSON',json.dumps(S.payload,ensure_ascii=False,indent=2),file_name='reviewed_drawing.json',mime='application/json')

with tabs[2]:
    if S.payload:
        q=drawing_query(S.payload,S.overrides)
        with st.form('query'):
            a,b=st.columns(2)
            name=a.text_input('品名',q['name']);material=b.text_input('材質',q['material'])
            surface=a.text_input('表面處理',q['surface']);features=b.text_input('加工特徵',q['features'])
            dimensions=st.text_input('外形尺寸 JSON（mm；不把孔中心距當總長）',json.dumps(q['dimensions']),key=f'dims-{S.revision}')
            holes=st.text_input('實體孔總數（未知留空）','' if q['holes'] is None else str(q['holes']),key=f'holes-{S.revision}')
            complexity=st.text_input('複雜度（未知留空）','' if q['complexity'] is None else str(q['complexity']),key=f'complex-{S.revision}')
            submit=st.form_submit_button('查詢相似案件（API 用量 0）')
        if submit:
            try:
                overrides=dict(name=name,material=material,surface=surface,features=features,dimensions=json.loads(dimensions),holes=float(holes) if holes.strip() else None,complexity=float(complexity) if complexity.strip() else None)
                result=retrieve_cases(S.payload,overrides,threshold,drafts)
                S.overrides=overrides;S.retrieval=result;S.baseline=None;S.advice=None
                st.success('檢索完成。')
            except Exception as exc: display_error(exc)
        if S.retrieval:
            st.caption(S.retrieval['notice']);st.write('已排除：',S.retrieval['excluded_case_ids'])
            if not S.retrieval['results']: st.info('沒有符合門檻的案件；可降低門檻或補充正式案件。')
            for item in S.retrieval['results']:
                with st.expander(f"{item['part_name']} · 相似度 {item['similarity']:.3f} · 歷史單價 {item['historical_unit_price']} {item['currency']}"):
                    st.json(item)
            distribution=S.retrieval['price_distribution']
            if distribution:
                st.write('歷史價格分布（可能有不同數量或稅別）',distribution)
                st.bar_chart({'案件':[r['part_name']+' '+r['case_id'] for r in S.retrieval['results']],
                              '單價':[r['historical_unit_price'] for r in S.retrieval['results']]},x='案件',y='單價')
    else: st.info('請先載入讀圖 JSON。')

with tabs[3]:
    if S.payload:
        st.caption('以下是人工估算輸入，不由 AI 猜測；欄位預設 0 不是已確認成本。')
        with st.form('cost-inputs'):
            columns=st.columns(3)
            quantity=columns[0].number_input('報價數量',min_value=1,value=1,step=1,key=f'cost-quantity-{S.revision}')
            weight=columns[1].number_input('每件毛胚重量 kg',min_value=0.,value=0.,key=f'cost-weight-{S.revision}')
            rate=columns[2].number_input('材料費率 TWD/kg',min_value=0.,value=160.,key=f'cost-rate-{S.revision}')
            hours=columns[0].number_input('每件加工小時',min_value=0.,value=0.,key=f'cost-hours-{S.revision}')
            hour_rate=columns[1].number_input('加工時薪 TWD',min_value=0.,value=700.,key=f'cost-hour_rate-{S.revision}')
            setup=columns[2].number_input('整批設定費 TWD',min_value=0.,value=0.,key=f'cost-setup-{S.revision}')
            surface_cost=columns[0].number_input('每件表面處理費 TWD',min_value=0.,value=0.,key=f'cost-surface_cost-{S.revision}')
            other=columns[1].number_input('每件其他費用 TWD',min_value=0.,value=0.,key=f'cost-other-{S.revision}')
            markup=columns[2].number_input('成本加價率 %',min_value=0.,max_value=1000.,value=15.,key=f'cost-markup-{S.revision}')
            tax=columns[0].number_input('營業稅 %',min_value=0.,max_value=100.,value=5.,key=f'cost-tax-{S.revision}')
            compute=st.form_submit_button('計算規則建議價')
        if compute:
            try:
                if weight<=0 or hours<=0: raise ValueError('請先填寫毛胚重量與每件工時')
                inputs=dict(quantity=quantity,weight_kg=weight,material_rate=rate,hours_per_piece=hours,hour_rate=hour_rate,setup_cost=setup,surface_cost_per_piece=surface_cost,other_cost_per_piece=other,markup_percent=markup,tax_percent=tax)
                S.baseline=quote_baseline(inputs,S.retrieval);S.inputs=inputs;S.advice=None;S.save_id=uuid.uuid4().hex
            except Exception as exc: display_error(exc)
        if S.baseline:
            st.metric('規則建議未稅單價',f"TWD {S.baseline['unit_price']:,.2f}");st.json(S.baseline)
            if st.button('保存為測試草稿（不作正式案件）'):
                try:
                    record=save_test_draft(S.payload,drawing_query(S.payload,S.overrides),S.inputs,S.baseline,save_id=S.save_id)
                    st.success(f"已保存測試草稿 {record['case_id']}；不納入相似案件與價格分布。")
                except Exception as exc: display_error(exc)
            with st.expander('已保存的測試草稿'):
                for draft in [c for c in list_cases() if c['status']=='test_draft']:
                    st.write(draft['case_id'],draft['part_name'],draft['note'])
                    st.json({'成本輸入':draft['cost_inputs'],'計價結果':draft['quote_result']})
            st.warning('AI 工具鏈最多 4 次模型請求；只有按下面按鈕才使用 Gemini 額度。')
            if st.button('AI 查案例＋計價＋解釋（使用 API）'):
                try:
                    with st.spinner('AI 工具鏈處理…'):
                        S.advice=generate_advice(S.payload,S.inputs,overrides=S.overrides,threshold=threshold,include_drafts=drafts,model=model)
                    st.success('工具鏈完成，未儲存案件。')
                except Exception as exc: display_error(exc)
            if S.advice: st.json(S.advice)
            with st.form('confirm-quote'):
                final=st.number_input('最終未稅單價（可人工調整）',min_value=.01,value=max(.01,S.baseline['unit_price']),key='final-'+S.save_id)
                reviewer=st.text_input('確認人員');note=st.text_area('調整原因／未確認項目的採用假設')
                approval=st.checkbox('我已核對規格、報價數量及費用，接受記錄中的待確認事項與假設')
                confirm=st.form_submit_button('確認報價並寫回 CSV 知識庫')
            if confirm:
                try:
                    query=drawing_query(S.payload,S.overrides)
                    record=confirm_case(S.payload,query,final,S.inputs['quantity'],reviewer,note,confirmation=approval,save_id=S.save_id)
                    st.success(f"已保存 {record['case_id']}，後續正式檢索立即可用。")
                    st.write('未稅總價',round(final*S.inputs['quantity'],2))
                except Exception as exc: display_error(exc)
    else: st.info('請先載入圖面資料。')
