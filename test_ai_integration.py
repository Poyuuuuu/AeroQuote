import io
import json
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch
from app import app
from ai_integration import form_fields, read_uploaded_pdf

ROOT = Path(__file__).resolve().parent


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.payload = json.loads((ROOT/'data/corrected/示範固定板.json').read_text(encoding='utf-8'))

    def test_offline_import_and_exclusion(self):
        with patch('socket.socket',side_effect=AssertionError('No network')):
            response=self.client.post('/api/drawing-json',data={'file':(io.BytesIO(json.dumps(self.payload).encode()),'drawing.json')})
        self.assertEqual(response.status_code,200)
        data=response.get_json()
        self.assertEqual(data['fields']['material'],'AL6061-T6')
        self.assertEqual(data['retrieval']['api_calls'],0)
        self.assertIn('DEMO-001',data['retrieval']['excluded_case_ids'])
        self.assertNotIn('DEMO-001',[c['case_id'] for c in data['retrieval']['results']])
        self.assertNotIn('qty',data['fields'])
        self.assertNotIn('length',data['fields'])
        self.assertNotIn('holes',data['fields'])

    def test_unified_quote_and_test_draft(self):
        from knowledge_base import save_test_draft,list_cases
        inputs=dict(quantity=1,weight_kg=.8,material_rate=160,hours_per_piece=2,hour_rate=700,setup_cost=2000,surface_cost_per_piece=100,other_cost_per_piece=30,markup_percent=15,tax_percent=5)
        body=dict(drawingPayload=self.payload,inputs=inputs,includeDrafts=True,saveId='unified-test')
        result=self.client.post('/api/rag-quote',json=body).get_json()
        self.assertEqual(result['baseline']['unit_price'],4206.7)
        self.assertEqual(result['baseline']['total'],4417.04)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'cases.csv'
            with patch('knowledge_base.save_test_draft',side_effect=lambda *args,**kwargs: save_test_draft(*args,**{**kwargs,'path':path})):
                response=self.client.post('/api/knowledge/test-draft',json=body)
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.get_json()['status'],'test_draft')
                self.client.post('/api/knowledge/test-draft',json=body)
            self.assertEqual(sum(c['status']=='test_draft' for c in list_cases(path)),1)

    def test_manual_material_used_for_search(self):
        response=self.client.post('/api/retrieve-drawing',json={'drawingPayload':self.payload,'overrides':{'material':'SUS303','surface':'','features':'沉孔'}})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.get_json()['results'],[])

    def test_invalid_import(self):
        for content in (b'not json',b'[]',b'{"drawing":{}}'):
            response=self.client.post('/api/drawing-json',data={'file':(io.BytesIO(content),'drawing.json')})
            self.assertEqual(response.status_code,400)

    def test_untrusted_upload_path_rejected(self):
        with self.assertRaises(ValueError):
            read_uploaded_pdf('/uploads/../../secret.pdf','secret.pdf')

    def test_gemini_endpoint_adapter(self):
        with patch('ai_integration.read_uploaded_pdf',return_value=self.payload) as mock:
            response=self.client.post('/api/extract',json={'provider':'gemini','image':'/uploads/test.png','filename':'示範固定板.PDF'})
        self.assertEqual(response.status_code,200)
        self.assertIn('drawingPayload',response.get_json())
        self.assertEqual(mock.call_count,1)

    def test_gemini_error_is_visible(self):
        with patch('ai_integration.read_uploaded_pdf',side_effect=RuntimeError('Gemini HTTP 429：quota')):
            response=self.client.post('/api/extract',json={'provider':'gemini'})
        self.assertEqual(response.status_code,502)
        self.assertIn('429',response.get_json()['error'])

    def test_origin_guard_still_applies(self):
        response=self.client.post('/api/retrieve-drawing',json={'drawingPayload':self.payload},headers={'Origin':'https://foreign.example'})
        self.assertEqual(response.status_code,403)


if __name__=='__main__': unittest.main()
