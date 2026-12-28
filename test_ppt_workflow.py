import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ezdxf
from complexity import analyze_paths,analyze_dxf
from render import render_document
from knowledge_base import confirm_case,list_cases
from rag import retrieve_cases,drawing_query
from rules import quote_baseline
from llm_tooluse import generate_advice

ROOT=Path(__file__).resolve().parent
INPUTS=dict(quantity=10,weight_kg=.5,material_rate=160,hours_per_piece=1,hour_rate=700,setup_cost=1000,surface_cost_per_piece=50,other_cost_per_piece=20,markup_percent=15,tax_percent=5)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT)
        self.folder=Path(self.tmp.name);self.kb=self.folder/'kb.csv'
        self.payload=json.loads((ROOT/'data/corrected/示範固定板.json').read_text(encoding='utf-8'))

    def tearDown(self): self.tmp.cleanup()

    def test_five_component_geometry(self):
        square=[(0,0),(10,0),(10,10),(0,10),(0,0)]
        result=analyze_paths([square])
        self.assertEqual(result['closed_cycles'],1)
        self.assertEqual(result['connected_components'],1)
        self.assertEqual(set(result['components']),{'Topo','Turns','Curv','Fractal','Struct'})
        self.assertGreater(result['raw']['Turns'],0)
        self.assertGreaterEqual(result['fractal_dimension'],.8)
        self.assertLessEqual(result['complexity'],10)
        scaled=analyze_paths([[(x*100+1000,y*100-20) for x,y in square]])
        self.assertAlmostEqual(result['complexity'],scaled['complexity'],places=3)

    def test_dxf_render_and_complexity(self):
        doc=ezdxf.new();m=doc.modelspace();m.add_lwpolyline([(0,0),(50,0),(50,30),(0,30)],close=True);m.add_circle((25,15),5)
        source=self.folder/'test.dxf';preview=self.folder/'preview.png';doc.saveas(source)
        result=render_document(source,preview,dpi=100,line_width=.5)
        self.assertTrue(preview.is_file());self.assertGreater(preview.stat().st_size,100)
        self.assertGreaterEqual(result['closed_cycles'],2)

    def test_csv_feedback_is_immediately_searchable_and_idempotent(self):
        fields=drawing_query(self.payload)
        record=confirm_case(self.payload,fields,660,10,'測試確認者','測試',confirmation=True,save_id='unique',path=self.kb)
        self.assertEqual(record['status'],'confirmed')
        duplicate=confirm_case(self.payload,fields,660,10,'測試確認者','測試',confirmation=True,save_id='unique',path=self.kb)
        self.assertEqual(duplicate['case_id'],record['case_id'])
        self.assertEqual(sum(c['status']=='confirmed' for c in list_cases(self.kb)),1)
        new=copy.deepcopy(self.payload);new['source_file']='new.pdf'
        result=retrieve_cases(new,include_drafts=False,threshold=.8,path=self.kb)
        self.assertEqual(result['results'][0]['case_id'],record['case_id'])
        excluded=retrieve_cases(self.payload,include_drafts=False,path=self.kb)
        self.assertEqual(excluded['results'],[])
        with self.assertRaises(ValueError): confirm_case(self.payload,fields,700,10,'測試確認者','測試',confirmation=True,save_id='unique',path=self.kb)

    def test_confirmation_requires_person_and_approval(self):
        for kwargs in ({'reviewer':'','confirmation':True},{'reviewer':'test','confirmation':False}):
            with self.assertRaises(ValueError): confirm_case(self.payload,drawing_query(self.payload),660,1,path=self.kb,**kwargs)

    def test_missing_values_do_not_become_zero_similarity_matches(self):
        query=copy.deepcopy(self.payload);query['source_file']='new.pdf'
        match=retrieve_cases(query,include_drafts=True,path=self.kb)
        self.assertEqual(match['results'][0]['part_name'],'示範固定板')
        self.assertIn('dimensions',match['results'][0]['components'])
        self.assertIsNone(drawing_query(json.loads((ROOT/'data/corrected/示範長條.json').read_text(encoding='utf-8')))['holes'])

    def test_rule_quote_and_unknown_inputs(self):
        q=quote_baseline(INPUTS)
        self.assertEqual(q['cost_per_piece'],950)
        self.assertEqual(q['unit_price'],1092.5)
        self.assertEqual(q['total'],11471.25)
        self.assertEqual(quote_baseline({})['status'],'needs_input')
        for bad in (float('nan'),-1,True):
            with self.assertRaises(ValueError): quote_baseline({**INPUTS,'quantity':bad})

    def test_actual_tool_loop_with_mocked_model(self):
        calls=[]
        def model(body):
            calls.append(body)
            if len(calls)==1: return {'candidates':[{'finishReason':'STOP','content':{'role':'model','parts':[{'functionCall':{'name':'retrieve_cases','args':{},'id':'r1'},'thoughtSignature':'preserve'},{'functionCall':{'name':'calculate_quote','args':{},'id':'q1'}}]}}]}
            self.assertEqual(body['contents'][1]['parts'][0]['thoughtSignature'],'preserve')
            return {'candidates':[{'finishReason':'STOP','content':{'role':'model','parts':[{'text':json.dumps({'explanation':'依人工工時與成本計價，歷史價僅供比較','reference_case_ids':[]})}]}}]}
        result=generate_advice(self.payload,INPUTS,include_drafts=True,path=self.kb,transport=model)
        self.assertEqual(result['api_calls'],2)
        self.assertEqual(result['suggested_unit_price'],1092.5)
        self.assertEqual([x['tool'] for x in result['tool_trace']],['retrieve_cases','calculate_quote'])
        self.assertFalse(any(c['status']=='confirmed' for c in list_cases(self.kb)))

    def test_invalid_arguments_are_rejected_then_corrected(self):
        requests=[]
        def model(body):
            requests.append(body)
            if len(requests)==1:
                parts=[{'functionCall':{'name':'calculate_quote','args':{'hour_rate':1},'id':'bad'}}]
            elif len(requests)==2:
                response=body['contents'][-1]['parts'][0]['functionResponse']
                self.assertEqual(response['response']['error'],'INVALID_ARGUMENTS')
                self.assertEqual(response['id'],'bad')
                parts=[{'functionCall':{'name':name,'args':{}}} for name in ('retrieve_cases','calculate_quote')]
            else:
                parts=[{'text':json.dumps({'explanation':'依固定成本計算','reference_case_ids':[]})}]
            return {'candidates':[{'finishReason':'STOP','content':{'role':'model','parts':parts}}]}
        result=generate_advice(self.payload,INPUTS,path=self.kb,transport=model)
        self.assertEqual(result['suggested_unit_price'],1092.5)
        self.assertEqual(result['api_calls'],3)
        self.assertEqual(result['tool_trace'][0]['status'],'rejected_arguments')

    def test_invalid_arguments_stop_at_budget(self):
        def model(body):
            return {'candidates':[{'content':{'role':'model','parts':[{'functionCall':{'name':'calculate_quote','args':{'quantity':999}}}]}}]}
        with self.assertRaisesRegex(RuntimeError,'請求上限'):
            generate_advice(self.payload,INPUTS,path=self.kb,transport=model,max_rounds=2)

    def test_unknown_tool_cannot_write(self):
        def malicious(body): return {'candidates':[{'content':{'role':'model','parts':[{'functionCall':{'name':'save_case','args':{}}}]}}]}
        with self.assertRaises(ValueError): generate_advice(self.payload,INPUTS,path=self.kb,transport=malicious)

    def test_streamlit_form_flow(self):
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_file(str(ROOT/'streamlit_app.py'),default_timeout=30)
        app.session_state['payload']=self.payload
        app.session_state['overrides']=drawing_query(self.payload)
        def run():
            with patch('knowledge_base.list_cases',side_effect=lambda: list_cases(self.kb)), \
                 patch('rag.retrieve_cases',side_effect=lambda *args,**kwargs: retrieve_cases(*args,**{**kwargs,'path':self.kb})), \
                 patch('knowledge_base.confirm_case',side_effect=lambda *args,**kwargs: confirm_case(*args,**{**kwargs,'path':self.kb})):
                app.run()
        run()
        self.assertEqual(len(app.exception),0)
        button=next(b for b in app.button if b.label=='查詢相似案件（API 用量 0）')
        button.click();run()
        self.assertEqual(len(app.exception),0)
        for label,value in [('每件毛胚重量 kg',.5),('每件加工小時',1.)]:
            next(x for x in app.number_input if x.label==label).set_value(value)
        next(b for b in app.button if b.label=='計算規則建議價').click();run()
        self.assertEqual(len(app.exception),0)
        self.assertIsNotNone(app.session_state['baseline'])
        next(x for x in app.text_input if x.label=='確認人員').set_value('測試確認者')
        next(x for x in app.checkbox if x.label.startswith('我已核對')).check()
        next(b for b in app.button if b.label=='確認報價並寫回 CSV 知識庫').click();run()
        self.assertEqual(len(app.exception),0)
        self.assertEqual(sum(c['status']=='confirmed' for c in list_cases(self.kb)),1)


if __name__=='__main__': unittest.main()
