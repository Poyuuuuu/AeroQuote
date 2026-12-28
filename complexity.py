"""Five-component planar DXF complexity; configuration and limitations are explicit."""
import math
from collections import Counter, defaultdict

WEIGHTS = dict(Topo=.30, Turns=.20, Curv=.20, Fractal=.15, Struct=.15)
SATURATION = dict(Topo=10., Turns=10., Curv=1., Fractal=1., Struct=150.)


def sat(value, k):
    if not math.isfinite(value) or value < 0 or not math.isfinite(k) or k <= 0:
        raise ValueError('正規化參數必須為有限非負指標及正的 k')
    return value/(value+k)


def fractal_dimension(paths):
    points=[p for path in paths for p in path]
    if len(points)<2: return 0., []
    xs,ys=zip(*points); span=max(max(xs)-min(xs),max(ys)-min(ys))
    if span<=0: return 0., []
    counts=[];x0=min(xs);y0=min(ys)
    for grid in (8,16,32,64,128):
        boxes=set()
        for path in paths:
            for a,b in zip(path,path[1:]):
                length=math.dist(a,b)/span
                steps=min(2048,max(1,math.ceil(length*grid*2)))
                for i in range(steps+1):
                    t=i/steps
                    x=(a[0]+(b[0]-a[0])*t-x0)/span
                    y=(a[1]+(b[1]-a[1])*t-y0)/span
                    boxes.add((min(grid-1,int(x*grid)),min(grid-1,int(y*grid))))
        counts.append((grid,len(boxes)))
    valid=[(math.log(g),math.log(n)) for g,n in counts if n]
    mx=sum(x for x,y in valid)/len(valid);my=sum(y for x,y in valid)/len(valid)
    slope=sum((x-mx)*(y-my) for x,y in valid)/sum((x-mx)**2 for x,y in valid)
    return max(0.,min(2.,slope)),counts


def analyze_paths(paths, spline_paths=(), entity_count=None, weights=None, saturation=None):
    """Computes cycles/connectivity of noded planar linework, not manufacturing hole count."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    paths=[p for p in paths if len(p)>=2]
    weights=weights or WEIGHTS;ks=saturation or SATURATION
    if set(weights)!=set(WEIGHTS) or any(not math.isfinite(v) or v<0 for v in weights.values()) or abs(sum(weights.values())-1)>1e-8:
        raise ValueError('五項權重需為非負有限數且總和為 1')
    if set(ks)!=set(SATURATION): raise ValueError('需提供五項正規化參數')
    if not paths:
        return dict(complexity=0.,components={k:0. for k in WEIGHTS},raw={k:0. for k in WEIGHTS},entities=entity_count or 0,vertices=0,closed_cycles=0,connected_components=0,fractal_dimension=0.,weights=weights,saturation=ks,warnings=['無可分析的平面幾何'])
    coords=[p for path in paths for p in path]
    xs,ys=zip(*coords);span=max(max(xs)-min(xs),max(ys)-min(ys),1e-12)
    # Normalize before noding to make endpoint quantization scale independent.
    normalized=[[( (x-min(xs))/span,(y-min(ys))/span) for x,y in p] for p in paths]
    geometry=unary_union([LineString(p) for p in normalized])
    parts=list(geometry.geoms) if hasattr(geometry,'geoms') else [geometry]
    graph=defaultdict(set);edges=set()
    for part in parts:
        if not hasattr(part,'coords'): continue
        pts=[(round(x,8),round(y,8)) for x,y in part.coords]
        for a,b in zip(pts,pts[1:]):
            if a==b: continue
            edges.add(tuple(sorted((a,b))));graph[a].add(b);graph[b].add(a)
    seen=set();components=0
    for node in graph:
        if node in seen: continue
        components+=1;stack=[node];seen.add(node)
        while stack:
            for n in graph[stack.pop()]:
                if n not in seen: seen.add(n);stack.append(n)
    cycles=max(0,len(edges)-len(graph)+components)
    angles=[]
    for center,neighbors in graph.items():
        if len(neighbors)!=2: continue
        a,b=list(neighbors);u=(a[0]-center[0],a[1]-center[1]);v=(b[0]-center[0],b[1]-center[1])
        cosine=sum(x*y for x,y in zip(u,v))/(math.hypot(*u)*math.hypot(*v))
        angle=math.pi-math.acos(max(-1.,min(1.,cosine)))
        if angle>1e-4: angles.append(angle)
    bins=Counter(min(7,int(a/math.pi*8)) for a in angles)
    entropy=-sum((n/len(angles))*math.log(n/len(angles),8) for n in bins.values()) if angles else 0.
    curvature_variations=[]
    for path in spline_paths:
        curvature=[]
        for a,b,c in zip(path,path[1:],path[2:]):
            ab,bc,ac=math.dist(a,b),math.dist(b,c),math.dist(a,c)
            cross=abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))
            if ab*bc*ac>1e-18: curvature.append(2*cross/(ab*bc*ac)*span)
        curvature_variations.extend(abs(b-a) for a,b in zip(curvature,curvature[1:]))
    fd,counts=fractal_dimension(normalized)
    raw=dict(Topo=float(cycles+max(0,components-1)),Turns=sum(angles)/(2*math.pi)+entropy,
             Curv=sum(curvature_variations)/max(1,len(curvature_variations)),Fractal=fd,
             Struct=float((entity_count if entity_count is not None else len(paths))+len(graph)))
    normalized_scores={k:sat(raw[k],ks[k]) for k in WEIGHTS}
    return dict(complexity=round(10*sum(weights[k]*normalized_scores[k] for k in WEIGHTS),4),
                components=normalized_scores,raw=raw,weights=weights,saturation=ks,
                entities=entity_count if entity_count is not None else len(paths),vertices=len(graph),
                closed_cycles=cycles,connected_components=components,fractal_dimension=round(fd,4),box_counts=counts,
                warnings=['平面線網封閉迴圈不是已確認加工孔數；圖框、尺寸線與多視圖也可能增加分數。',
                          'PPT 的 Struct 權重未完整顯示，暫採 0.15；k 與各指標計算细節為本實作可調參數。'])


def analyze_dxf(document, flattening_distance=.1):
    from ezdxf.path import make_path
    if flattening_distance<=0: raise ValueError('曲線離散精度必須大於零')
    paths=[];splines=[];skipped=Counter();count=0;vertices=0;nonplanar=0
    supported={'LINE','CIRCLE','ARC','ELLIPSE','LWPOLYLINE','POLYLINE','SPLINE'}
    entities=[]
    for entity in document.modelspace():
        if entity.dxftype()=='INSERT':
            entities.extend(entity.virtual_entities())
        else: entities.append(entity)
        if len(entities)>20000: raise ValueError('幾何實體超過 20,000，請簡化 DXF')
    for entity in entities:
        kind=entity.dxftype()
        if kind not in supported: skipped[kind]+=1;continue
        try:
            points=list(make_path(entity).flattening(flattening_distance))
        except (ValueError,TypeError,AttributeError,NotImplementedError):
            skipped[kind]+=1;continue
        if points and max(p.z for p in points)-min(p.z for p in points)>1e-6: nonplanar+=1
        path=[(p.x,p.y) for p in points]
        if len(path)<2: continue
        vertices+=len(path)
        if vertices>100000: raise ValueError('離散頂點超過 100,000，請降低離散精度或簡化 DXF')
        count+=1;paths.append(path)
        if kind=='SPLINE': splines.append(path)
    result=analyze_paths(paths,splines,count)
    result['skipped_entities']=dict(skipped)
    result['dxf_units']=document.units
    if nonplanar: result['warnings'].append('存在非平面實體；目前按 XY 投影分析，需確認適用性。')
    if skipped: result['warnings'].append('文字、尺寸、HATCH 與未支援實體未計入幾何指標。')
    return result
