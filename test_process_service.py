import io
import tempfile
import unittest
from pathlib import Path
from app import app
from process_service import extract_program

class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        app.config.update(TESTING=True, PROCESS_DB=str(Path(self.tmp.name)/'test.db'), PROCESS_UPLOADS=str(Path(self.tmp.name)/'files'))
        self.client = app.test_client()
        self.body = dict(name='固定板', vendor='測試廠商', controller='FANUC', toolTypes=['平銑刀'], files={}, beforeTime=275, afterTime=187, afterCode='G90\nS1200 M3\nG1 F250')
    def tearDown(self):
        self.tmp.cleanup()
    def test_controller_extraction(self):
        for code in ['N12 T05 M6\nS1061 M3\nG1 X3 F250.', 'TOOL CALL 2 Z S6400\nL X0 FMAX\nL Y1 F2800', 'N20 X0 S6400 D1 M3\nG1 Y3 F2800.']:
            r=extract_program(code+'\n(S99999)\n; F99999\n')
            self.assertLess(r['speed'],99999)
            self.assertLess(r['feed'],99999)
        self.assertEqual(extract_program('S=1200 F=250')['speed'],1200)
        self.assertIsNone(extract_program('FMAX S#100')['speed'])
    def test_save_history_roundtrip_and_versions(self):
        one=self.client.post('/api/process/cases',json=self.body)
        self.assertEqual(one.status_code,201)
        two=self.client.post('/api/process/cases',json={**self.body,'afterTime':180})
        rows=self.client.get('/api/process/cases').json
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['id'],two.json['id'])
        restored=self.client.get('/api/process/cases/'+one.json['id']).json
        self.assertEqual(restored['afterTime'],187)
        self.assertEqual(restored['afterCode'],self.body['afterCode'])
    def test_upload_and_download(self):
        r=self.client.post('/api/process/files',data={'file':(io.BytesIO(b'G1 S1200 F250'),'part.nc')})
        self.assertEqual(r.status_code,200)
        self.body['files']={'beforeProgram':r.json['id']}
        case=self.client.post('/api/process/cases',json=self.body).json
        self.assertEqual(case['attachments']['beforeProgram']['name'],'part.nc')
        response=self.client.get('/api/process/files/'+r.json['id'])
        self.assertEqual(response.data,b'G1 S1200 F250')
        response.close()
        self.assertEqual(self.client.post('/api/process/files',data={'file':(io.BytesIO(b'x'),'bad.html')}).status_code,400)
    def test_invalid_input_and_missing_files(self):
        for patch in ({'beforeTime':-1},{'afterTime':'nan'},{'beforeTools':1.5},{'name':''},{'files':{'after3d':'missing'}}):
            self.assertEqual(self.client.post('/api/process/cases',json={**self.body,**patch}).status_code,400)
        self.assertEqual(self.client.get('/api/process/cases/no-such-id').status_code,404)
    def test_navigation_and_origin(self):
        self.assertIn(b'/process',self.client.get('/').data)
        self.assertEqual(self.client.get('/process').status_code,200)
        self.assertEqual(self.client.post('/api/process/cases',json=self.body,headers={'Origin':'https://elsewhere.test'}).status_code,403)

if __name__=='__main__': unittest.main()
