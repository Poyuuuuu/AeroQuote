"""DXF closed profile extrusion with explicit units and layer selection."""
import math
from pathlib import Path
import tempfile
import shutil
import uuid
from flask import request, jsonify, send_from_directory


def convert(source, output, thickness, scale, layer=''):
    import ezdxf
    from ezdxf.path import make_path
    from shapely.geometry import Polygon
    from build123d import Wire, Face, Compound, extrude, export_step, export_stl
    if not math.isfinite(thickness) or not .01 <= thickness <= 10000:
        raise ValueError('厚度須介於 0.01–10000 mm')
    if not math.isfinite(scale) or not .001 <= scale <= 1000:
        raise ValueError('比例須介於 0.001–1000')
    doc = ezdxf.readfile(source)
    if len(doc.modelspace()) > 20000:
        raise ValueError("圖面物件過多，請只保留零件輪廓")
    polygons = []
    ignored = 0
    for entity in doc.modelspace():
        if layer and entity.dxf.layer != layer:
            continue
        if entity.dxftype() not in ('LWPOLYLINE', 'POLYLINE', 'CIRCLE', 'ELLIPSE', 'SPLINE'):
            ignored += 1
            continue
        try:
            path = make_path(entity)
        except Exception as exc:
            raise ValueError('輪廓無法解析，請轉成封閉多段線') from exc
        if not path.is_closed:
            raise ValueError('選取圖層包含開放輪廓，請先在 CAD 封閉多段線')
        points = []
        for p in path.flattening(distance=.02 / scale):
            if abs(p.z) > 1e-6:
                raise ValueError('僅支援 XY 平面（Z=0）的輪廓')
            points.append((p.x * scale, p.y * scale))
            if len(points) > 20000:
                raise ValueError('輪廓過於複雜，請簡化後再上傳')
        poly = Polygon(points)
        if not poly.is_valid or poly.area <= 1e-6:
            raise ValueError('輪廓自交或面積為零，請先修復 DXF')
        polygons.append(poly)
        if len(polygons) > 100:
            raise ValueError('最多支援 100 個封閉輪廓，請指定零件圖層')
    if not polygons:
        raise ValueError('找不到封閉輪廓；請使用 CIRCLE 或封閉多段線，並確認圖層名稱')
    for i, a in enumerate(polygons):
        for b in polygons[i+1:]:
            if a.intersects(b) and not (a.contains(b) or b.contains(a)):
                raise ValueError('輪廓重複、相交或相切，請先修復 DXF')
    depths = [sum(q.contains(p) for q in polygons if q is not p) for p in polygons]
    solids = []
    wire = lambda p: Wire.make_polygon([(x,y,0) for x,y in list(p.exterior.coords)[:-1]], close=True)
    for i, p in enumerate(polygons):
        if depths[i] % 2:
            continue
        holes = [wire(q) for j,q in enumerate(polygons) if depths[j] == depths[i]+1 and p.contains(q)]
        solids.extend(extrude(Face(wire(p), holes), amount=thickness, dir=(0,0,1)).solids())
    model = Compound(solids)
    if not model.is_valid or model.volume <= 0:
        raise ValueError('無法建立有效實體，請檢查輪廓')
    output = Path(output)
    export_step(model, str(output / 'model.step'))
    # OpenCascade's STL writer can fail silently for Windows Unicode paths.
    with tempfile.TemporaryDirectory(prefix='aeroquote-stl-') as staging:
        temporary_stl = Path(staging) / 'model.stl'
        if not export_stl(model, str(temporary_stl)) or not temporary_stl.is_file():
            raise ValueError('STL 匯出失敗，請確認暫存資料夾可寫入')
        shutil.copyfile(temporary_stl, output / 'model.stl')
    vertices, triangles = model.tessellate(.1)
    if len(triangles) > 150000:
        raise ValueError('模型過於複雜，請簡化輪廓')
    box = model.bounding_box().size
    return dict(volume=round(model.volume,3), dimensions=[round(v,3) for v in (box.X,box.Y,box.Z)],
                solids=len(solids), contours=len(polygons), ignored=ignored,
                vertices=[list(v) for v in vertices], triangles=triangles)


def register_model_service(app, root):
    folder = root / 'uploads' / 'models'
    folder.mkdir(parents=True, exist_ok=True)

    @app.get('/modeling')
    def modeling_page():
        return app.send_static_file('modeling.html')

    @app.post('/api/modeling/convert')
    def modeling_convert():
        file = request.files.get('file')
        if not file or Path(file.filename or '').suffix.lower() != '.dxf':
            raise ValueError('請上傳 DXF 檔案')
        try:
            thickness = float(request.form.get('thickness',''))
            scale = float(request.form.get('scale',''))
        except ValueError:
            raise ValueError('請輸入有效厚度及比例')
        token = uuid.uuid4().hex
        try:
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                source = Path(tmp) / 'source.dxf'
                file.save(source)
                result = convert(source, tmp, thickness, scale, request.form.get('layer','').strip())
                # Publish only complete successful exports.
                for ext in ('step','stl'):
                    (Path(tmp) / ('model.'+ext)).replace(folder / (token+'.'+ext))
        except ImportError:
            return jsonify(error='尚未安裝 build123d，請執行 python -m pip install -r requirements.txt'),503
        except ValueError:
            raise
        except Exception as exc:
            app.logger.exception('DXF conversion failed')
            raise ValueError('DXF 解析或建模失敗，請確認檔案有效且輪廓封閉') from exc
        return jsonify(**result, step='/api/modeling/files/'+token+'.step', stl='/api/modeling/files/'+token+'.stl')

    @app.get('/api/modeling/files/<name>')
    def modeling_file(name):
        import re
        if not re.fullmatch(r'[0-9a-f]{32}\.(step|stl)',name):
            from flask import abort
            abort(404)
        return send_from_directory(folder,name,as_attachment=True)
