"""Run the three requested Ragas metrics against a frozen, reviewed dataset."""
import asyncio
import importlib.metadata
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import uuid

from quality_service import database, records, get_record, put_record, now, fingerprint


METRICS = ('faithfulness', 'answer_relevance', 'context_relevance')


def evaluation_python(root):
    candidate = Path(root) / '.venv-eval/Scripts/python.exe'
    return str(candidate) if candidate.is_file() else sys.executable


def start_evaluation_job(app, root, body):
    from flask import jsonify
    key = body.get('apiKey') or os.environ.get('GEMINI_API_KEY')
    if not isinstance(key, str) or not key.strip():
        raise ValueError('請先在 AI 設定填寫 Gemini API Key，或設定後端 GEMINI_API_KEY')
    model = body.get('model') or os.environ.get('GEMINI_MODEL', 'gemini-3.1-flash-lite')
    embedding = body.get('embedding_model', 'gemini-embedding-001')
    if not all(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', value) for value in (model, embedding)):
        raise ValueError('模型名稱格式錯誤')
    executable = evaluation_python(root)
    evaluation_environment = dict(os.environ)
    evaluation_environment.pop('PYTHONPATH', None)
    dependency_check = subprocess.run([executable, '-c', 'import ragas, google.genai'], env=evaluation_environment, capture_output=True,
                                      timeout=30, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    if dependency_check.returncode:
        return jsonify(error='尚未安裝評估套件。請執行 AeroQuote/install_evaluation.ps1 後重試。'), 503
    demo = body.get('demo') is True
    with database(app.config['QUALITY_DB']) as db:
        db.execute('BEGIN IMMEDIATE')
        running = [row for row in records(db, 'evaluation') if row['status'] in ('queued', 'running')]
        if running:
            return jsonify(error='已有評估執行中，請先查看執行結果。', job_id=running[0]['id']), 409
        samples = [row for row in records(db, 'sample') if row['reviewed'] and row['is_demo'] == demo]
        if not samples:
            raise ValueError('尚無已確認的評估樣本，請先填寫標準答案並確認樣本')
        if len(samples) > 100:
            raise ValueError('單次評估上限100筆，請先分批整理資料集')
        job = dict(id=uuid.uuid4().hex, status='queued', created_at=now(), model=model,
                   embedding_model=embedding, dataset=samples, dataset_sha256=fingerprint(samples),
                   is_demo=demo, threshold=.8, results=[], summary=None,
                   metric_definitions=dict(faithfulness='Ragas Faithfulness',
                       answer_relevance='Ragas AnswerRelevancy（問題與回覆的嵌入相似度）',
                       context_relevance='Ragas ContextRelevance（兩次相關性評分的平均）'))
        put_record(db, 'evaluation', job)
    db_path = str(app.config['QUALITY_DB'])

    def run():
        environment = dict(evaluation_environment, GEMINI_API_KEY=key, RAGAS_DO_NOT_TRACK='true')
        try:
            process = subprocess.run([executable, str(Path(root) / 'evaluation_service.py'),
                                      '--run', job['id'], '--db', db_path], env=environment,
                                     capture_output=True, timeout=1800,
                                     creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            if process.returncode:
                raise RuntimeError('評估程序失敗，請核對評估套件、模型名稱、API 額度與網路連線。')
        except Exception as error:
            with database(db_path) as db:
                current = get_record(db, 'evaluation', job['id'])
                current.update(status='failed', completed_at=now(), error=str(error).replace(key, '[隱藏]')[:1000])
                put_record(db, 'evaluation', current)

    threading.Thread(target=run, daemon=True).start()
    return jsonify(id=job['id'], status='queued', count=len(samples), is_demo=demo), 202


async def run_job(db_path, ident):
    from google import genai
    from ragas.llms import llm_factory
    from ragas.embeddings import GoogleEmbeddings
    from ragas.metrics.collections import Faithfulness, AnswerRelevancy, ContextRelevance

    with database(db_path) as db:
        job = get_record(db, 'evaluation', ident)
        job.update(status='running', ragas_version=importlib.metadata.version('ragas'), started_at=now())
        put_record(db, 'evaluation', job)
    key = os.environ['GEMINI_API_KEY']
    client = genai.Client(api_key=key)
    try:
        llm = llm_factory(job['model'], provider='google', client=client)
        embeddings = GoogleEmbeddings(client=client, model=job['embedding_model'])
        scorers = dict(faithfulness=Faithfulness(llm=llm),
                       answer_relevance=AnswerRelevancy(llm=llm, embeddings=embeddings),
                       context_relevance=ContextRelevance(llm=llm))
        for sample in job['dataset']:
            scores = {}
            for name, scorer in scorers.items():
                args = dict(user_input=sample['user_input'])
                if name != 'context_relevance':
                    args['response'] = sample['response']
                if name != 'answer_relevance':
                    args['retrieved_contexts'] = sample['retrieved_contexts']
                result = await asyncio.wait_for(scorer.ascore(**args), timeout=180)
                value = float(result.value)
                if not math.isfinite(value):
                    raise ValueError(f'{name} 回傳非有限分數')
                scores[name] = value
            job['results'].append(dict(sample_id=sample['id'], scores=scores))
            with database(db_path) as db:
                put_record(db, 'evaluation', job)
        means = {name: sum(row['scores'][name] for row in job['results']) / len(job['results']) for name in METRICS}
        job.update(status='completed', summary=means, completed_at=now(),
                   passed=all(value >= job['threshold'] for value in means.values()),
                   acceptance_scope='合成示範' if job['is_demo'] else '本次人工確認資料集')
    except Exception as error:
        job.update(status='failed', completed_at=now(),
                   error=(type(error).__name__ + '：' + str(error)).replace(key, '[隱藏]')[:1000])
    finally:
        client.close()
        with database(db_path) as db:
            put_record(db, 'evaluation', job)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', required=True)
    parser.add_argument('--db', required=True)
    args = parser.parse_args()
    asyncio.run(run_job(args.db, args.run))
