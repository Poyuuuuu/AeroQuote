import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import app
from quality_service import QUESTIONS, database, get_record, normalize_order, order_analysis, fingerprint
from rules import quote_baseline


INPUTS = dict(quantity=10, weight_kg=.5, material_rate=160, hours_per_piece=1, hour_rate=700,
              setup_cost=1000, surface_cost_per_piece=50, other_cost_per_piece=20,
              markup_percent=15, tax_percent=5)


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.previous_db = app.config['QUALITY_DB']
        app.config['QUALITY_DB'] = Path(self.folder.name) / 'quality.sqlite3'
        self.client = app.test_client()
        self.payload = json.loads((Path(__file__).parent / 'data/corrected/示範支撐板.json').read_text(encoding='utf-8'))

    def tearDown(self):
        app.config['QUALITY_DB'] = self.previous_db
        self.folder.cleanup()

    def order(self, **changes):
        return dict(dict(order_no='A1', order_date='2026-01-15', part_name='固定板', material='AL6061-T6',
                         specification='R1', quantity=10, unit_price=1050, tax_included=True, tax_percent=5,
                         currency='TWD', reviewer='測試確認人員', source_reference='測試用來源',
                         estimated_inputs=INPUTS, actual_costs=dict(material=80, machining=700, setup=100,
                                                                  surface=50, other=20)), **changes)

    def upload(self, rows):
        return self.client.post('/api/quality/orders/import', data={
            'file': (io.BytesIO(json.dumps(rows).encode()), 'orders.json')})

    def test_demo_is_separate_and_idempotent(self):
        for _ in range(2):
            self.assertEqual(self.client.post('/api/quality/demo', json={}).status_code, 200)
        self.assertEqual(self.client.get('/api/quality/orders').get_json()['orders'], [])
        demo = self.client.get('/api/quality/orders?demo=true').get_json()
        self.assertEqual(len(demo['orders']), 3)
        self.assertEqual(len(demo['series']), 1)
        self.assertEqual(len(demo['comparisons']), 3)
        self.assertEqual(self.client.get('/api/quality/samples/export').data, b'')

    def test_order_import_atomicity_updates_and_tax(self):
        self.assertEqual(self.upload([self.order(), self.order(order_no='B', quantity=1.5)]).status_code, 400)
        self.assertEqual(self.client.get('/api/quality/orders').get_json()['orders'], [])
        self.assertEqual(self.upload([self.order()]).status_code, 200)
        self.assertEqual(self.upload([self.order(unit_price=1155)]).status_code, 200)
        result = self.client.get('/api/quality/orders').get_json()
        self.assertEqual(len(result['orders']), 1)
        self.assertAlmostEqual(result['orders'][0]['net_unit_price'], 1100)
        self.assertEqual(result['comparisons'][0]['difference'], 0)

    def test_incomparable_orders_are_separate_series(self):
        rows = [normalize_order(self.order(estimated_inputs={})),
                normalize_order(self.order(order_no='B', quantity=1, estimated_inputs={})),
                normalize_order(self.order(order_no='C', specification='R2', estimated_inputs={}))]
        self.assertEqual(len(order_analysis(rows)['series']), 3)
        with self.assertRaises(ValueError):
            normalize_order(self.order(tax_included='unknown'))

    def test_requirements_revision_confirmation_and_source_binding(self):
        session = self.client.post('/api/quality/sessions', json={'drawingPayload':self.payload}).get_json()
        self.assertEqual(session['questions'][0]['key'], 'name')
        path = '/api/quality/sessions/' + session['id']
        self.assertEqual(self.client.post(path, json={'revision':0,'action':'confirm','reviewer':'T'}).status_code, 400)
        answers = dict(INPUTS, name='外管', material='AL6061-T6')
        for key in [*QUESTIONS, *[f'pending_{i}' for i in range(len(session['pending']))]]:
            session = self.client.post(path, json={'revision':session['revision'], 'key':key,
                'value':answers[key] if key in answers else '測試回答，已依來源核對'}).get_json()
        self.assertFalse(session['questions'])
        self.assertEqual(self.client.post(path,json={'revision':0,'key':'name','value':'舊頁面'}).status_code,409)
        session = self.client.post(path, json={'revision':session['revision'],'action':'confirm','reviewer':'T'}).get_json()
        self.assertEqual(session['confirmed_by'],'T')
        self.assertEqual(self.client.post(path+'/apply',json={'drawingPayload':self.payload}).status_code,200)
        self.assertEqual(self.client.post(path+'/apply',json={'drawingPayload':{}}).status_code,400)
        session = self.client.post(path,json={'revision':session['revision'],'key':'quantity','value':20}).get_json()
        self.assertIsNone(session['confirmed_by'])

    def test_sample_review_validation_and_demo_preservation(self):
        sample = dict(user_input='問題',response='回覆',retrieved_contexts=['依據'],source_reference='來源',reviewed=True)
        self.assertEqual(self.client.post('/api/quality/samples',json=sample).status_code,400)
        sample.update(reference='答案',reviewer='人員')
        row = self.client.post('/api/quality/samples',json=sample).get_json()
        self.assertIn(row['id'],self.client.get('/api/quality/samples/export').data.decode())
        self.client.post('/api/quality/demo',json={})
        demo = next(row for row in self.client.get('/api/quality/samples').get_json() if row['is_demo'])
        demo['reviewer'] = '另一確認人員'
        self.assertTrue(self.client.post('/api/quality/samples',json=demo).get_json()['is_demo'])

    def test_api_key_reaches_gemini_and_is_not_returned(self):
        result = dict(explanation='依計價工具成本950元，未稅單價1092.5元。',reference_case_ids=[],
                      baseline=quote_baseline(INPUTS),retrieval={'results':[]},tool_trace=[],api_calls=2,model='test')
        with patch('llm_tooluse.generate_advice',return_value=result) as generate, \
             patch('quality_service.capture_advice',return_value='S1') as capture:
            response=self.client.post('/api/ai-advice',json={'drawingPayload':self.payload,'inputs':INPUTS,
                                                           'apiKey':'testing-key','demo':True})
        self.assertEqual(response.status_code,200)
        self.assertEqual(generate.call_args.kwargs['api_key'],'testing-key')
        self.assertEqual(response.get_json()['evaluation_sample_id'],'S1')
        self.assertNotIn('testing-key',response.data.decode())
        self.assertTrue(capture.call_args.kwargs['is_demo'])

    def test_missing_key_and_empty_request_have_clear_errors(self):
        with patch.dict('os.environ',{'GEMINI_API_KEY':''}):
            response=self.client.post('/api/ai-advice',json={'drawingPayload':self.payload,'inputs':INPUTS})
            self.assertEqual(response.status_code,400)
            self.assertIn('API Key',response.get_json()['error'])
        self.assertEqual(self.client.post('/api/quality/sessions',json=[]).status_code,400)

    def test_real_tool_loop_uses_request_key_and_produces_quote(self):
        calls = {'candidates':[{'finishReason':'STOP','content':{'role':'model','parts':[
            {'functionCall':{'name':'retrieve_cases','args':{}}},
            {'functionCall':{'name':'calculate_quote','args':{}}}]}}]}
        answer = {'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps({
            'explanation':'單件成本950元，未稅單價1092.5元，含稅總額11471.25元。',
            'reference_case_ids':[]})}]}}]}
        with patch.dict('os.environ',{'GEMINI_API_KEY':''}), \
             patch('llm_tooluse.request_json',side_effect=[calls,answer]) as transport, \
             patch('quality_service.capture_advice',return_value='S2'):
            response=self.client.post('/api/ai-advice',json={'drawingPayload':self.payload,'inputs':INPUTS,
                'apiKey':'testing-request-key','model':'gemini-3.1-flash-lite','includeDrafts':True})
        self.assertEqual(response.status_code,200)
        result=response.get_json()
        self.assertEqual(result['api_calls'],2)
        self.assertEqual(result['baseline']['total'],11471.25)
        self.assertEqual([row['tool'] for row in result['tool_trace']],['retrieve_cases','calculate_quote'])
        self.assertIn('testing-request-key',transport.call_args_list[0].args[0].headers.values())


if __name__ == '__main__':
    unittest.main()
