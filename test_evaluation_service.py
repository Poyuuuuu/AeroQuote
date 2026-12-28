"""Coordinator tests with deterministic scorers; these are not Ragas quality scores."""
import asyncio
import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from evaluation_service import run_job
from quality_service import database, put_record, get_record, fingerprint


@unittest.skipUnless(importlib.util.find_spec('ragas'), '需使用獨立評估環境執行')
class EvaluationRunnerTests(unittest.TestCase):
    def prepare(self, path):
        dataset = [dict(id='S1',user_input='問題',response='回覆',retrieved_contexts=['依據'])]
        job = dict(id='J1',status='queued',model='offline-test',embedding_model='offline-test',
                   dataset=dataset,dataset_sha256=fingerprint(dataset),results=[],summary=None,is_demo=True,threshold=.8)
        with database(path) as db:
            put_record(db,'evaluation',job)

    def run_stubbed(self, path, scorer):
        with patch.dict('os.environ', {'GEMINI_API_KEY':'offline-testing-key'}), \
             patch('google.genai.Client', return_value=SimpleNamespace(close=lambda:None)), \
             patch('ragas.llms.llm_factory',return_value=object()), \
             patch('ragas.embeddings.GoogleEmbeddings',return_value=object()), \
             patch('ragas.metrics.collections.Faithfulness',return_value=scorer), \
             patch('ragas.metrics.collections.AnswerRelevancy',return_value=scorer), \
             patch('ragas.metrics.collections.ContextRelevance',return_value=scorer):
            asyncio.run(run_job(path,'J1'))
        with database(path) as db:
            return get_record(db,'evaluation','J1')

    def test_summary_uses_complete_metric_results(self):
        class Scorer:
            async def ascore(self,**kwargs):
                return SimpleNamespace(value=.81)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'eval.sqlite3'
            self.prepare(path)
            result=self.run_stubbed(path,Scorer())
            self.assertEqual(result['status'],'completed')
            self.assertTrue(result['passed'])
            self.assertEqual(set(result['summary']),{'faithfulness','answer_relevance','context_relevance'})
            self.assertEqual(result['acceptance_scope'],'合成示範')

    def test_failure_does_not_produce_passed_summary(self):
        class Scorer:
            async def ascore(self,**kwargs):
                raise ValueError('offline-testing-key denied')
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'eval.sqlite3'
            self.prepare(path)
            result=self.run_stubbed(path,Scorer())
            self.assertEqual(result['status'],'failed')
            self.assertIsNone(result['summary'])
            self.assertNotIn('offline-testing-key',result['error'])


if __name__ == '__main__':
    unittest.main()
