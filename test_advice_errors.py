import io
import json
import unittest
import urllib.error
from unittest.mock import patch
from llm_tooluse import generate_advice


class AdviceRequestTests(unittest.TestCase):
    def test_zero_argument_tools_and_redacted_provider_error(self):
        key='AIza-test-private-value'
        def reject(request, **kwargs):
            body=json.loads(request.data)
            for declaration in body['tools'][0]['functionDeclarations']:
                self.assertNotIn('parameters',declaration)
            self.assertEqual(body['toolConfig']['functionCallingConfig']['mode'],'ANY')
            message={'error':{'message':'Invalid schema; key='+key}}
            raise urllib.error.HTTPError(request.full_url,400,'Bad request',{},io.BytesIO(json.dumps(message).encode()))
        with patch('llm_tooluse.request_json',side_effect=reject):
            with self.assertRaises(RuntimeError) as caught:
                generate_advice({'source_file':'test','drawing':{'待確認項目':[]}}, {},api_key=key,model='test-model')
        self.assertIn('Invalid schema',str(caught.exception))
        self.assertIn('test-model',str(caught.exception))
        self.assertNotIn(key,str(caught.exception))
