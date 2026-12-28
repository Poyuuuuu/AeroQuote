import io
import math
from pathlib import Path
import tempfile
import unittest
import ezdxf
from model_service import convert

class ModelingTests(unittest.TestCase):
    def test_hole_scale_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);doc=ezdxf.new();m=doc.modelspace()
            m.add_lwpolyline([(0,0),(20,0),(20,10),(0,10)],close=True,dxfattribs={'layer':'PART'})
            m.add_circle((10,5),2,dxfattribs={'layer':'PART'})
            m.add_lwpolyline([(40,0),(50,0),(50,10),(40,10)],close=True,dxfattribs={'layer':'OTHER'})
            doc.saveas(p/'test.dxf')
            r=convert(p/'test.dxf',p,3,2,'PART')
            self.assertEqual(r['dimensions'],[40,20,3])
            self.assertAlmostEqual(r['volume'],(200-math.pi*4)*4*3,delta=2)
            self.assertEqual(r['solids'],1)
            self.assertTrue(r['triangles'])
            from build123d import import_step
            self.assertAlmostEqual(import_step(str(p/'model.step')).volume,r['volume'],delta=.01)
            self.assertGreater((p/'model.stl').stat().st_size,84)

    def test_open_and_invalid_thickness(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);doc=ezdxf.new();doc.modelspace().add_lwpolyline([(0,0),(10,0),(10,10)])
            doc.saveas(p/'test.dxf')
            with self.assertRaisesRegex(ValueError,'開放'):convert(p/'test.dxf',p,3,1)
            with self.assertRaises(ValueError):convert(p/'test.dxf',p,float('nan'),1)

    def test_unicode_output_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / '中文路徑'
            folder.mkdir()
            doc = ezdxf.new()
            doc.modelspace().add_circle((0,0),5)
            doc.saveas(folder/'test.dxf')
            convert(folder/'test.dxf',folder,2,1)
            self.assertGreater((folder/'model.stl').stat().st_size,84)

    def test_success_api_download(self):
        from flask import Flask
        from model_service import register_model_service
        with tempfile.TemporaryDirectory() as tmp:
            app=Flask(__name__);register_model_service(app,Path(tmp));client=app.test_client()
            with open('static/assets/modeling-sample.dxf','rb') as source:
                response=client.post('/api/modeling/convert',data={'file':(source,'sample.dxf'),'thickness':'10','scale':'1','layer':'PART'})
            self.assertEqual(response.status_code,200)
            r=response.get_json();self.assertEqual(r['dimensions'],[80,50,10])
            self.assertEqual(r['contours'],5)
            for ext in ('step','stl'):
                with client.get(r[ext]) as download:
                    self.assertEqual(download.status_code,200)
                    self.assertGreater(len(download.data),84)

    def test_api(self):
        from app import app
        client=app.test_client()
        with client.get('/modeling') as response:
            self.assertEqual(response.status_code,200)
        r=client.post('/api/modeling/convert',data={'file':(io.BytesIO(b'bad'),'x.pdf'),'thickness':'3','scale':'1'})
        self.assertEqual(r.status_code,400)
        self.assertEqual(client.get('/api/modeling/files/nope.step').status_code,404)

if __name__=='__main__':unittest.main()
