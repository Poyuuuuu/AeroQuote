"""Local TF-IDF retrieval + structured similarity + price distribution."""
import math
import re
import statistics
from collections import Counter
from pathlib import Path
from case_search import tags,drawing_text,normalize
from knowledge_base import list_cases,DEFAULT_PATH,numeric


def drawing_query(payload,overrides=None):
    from ai_integration import validated_payload
    d=validated_payload(payload)['drawing']
    query=dict(name=d['零件名稱'].get('內容') or '',material=d['材質'].get('內容') or '',
               surface=d['表面處理'].get('內容') or '',features=' '.join(sorted(tags(drawing_text(d)))),
               dimensions={},holes=None,complexity=payload.get('geometry',{}).get('complexity'))
    canonical={'外徑':'diameter','外形寬度':'width','外形高度':'height','外形厚度':'thickness','總厚度':'thickness','厚度':'thickness','總長度':'length'}
    for record in d['外形尺寸']:
        key=canonical.get(record['項目'])
        if key and record['依據類型']=='標註' and record['數值'] is not None and record['單位']=='mm':
            query['dimensions'][key]=record['數值']
    groups={}
    for record in d['孔與螺紋']:
        if '數量' in record['項目'] and record['依據類型']=='標註' and record['數值'] is not None:
            group=re.search(r'孔組\d+',record['項目'])
            if group: groups[group.group()]=record['數值']
    if groups: query['holes']=sum(groups.values())
    for key,value in (overrides or {}).items():
        if key in query: query[key]=value
    if not all(isinstance(query[k],str) for k in ('name','material','surface','features')): raise ValueError('檢索文字欄位無效')
    if not isinstance(query['dimensions'],dict): raise ValueError('尺寸需為物件')
    for key,value in query['dimensions'].items(): numeric(value,'尺寸',True)
    for key in ('holes','complexity'):
        if query[key] is not None: numeric(query[key],key)
    if query['holes'] is not None and float(query['holes'])!=int(float(query['holes'])): raise ValueError('孔數必須為整數')
    if query['complexity'] is not None and float(query['complexity'])>10: raise ValueError('複雜度需為0–10')
    return query


def tokens(text):
    text=normalize(text)
    words=re.findall(r'[a-z0-9.]+',text)
    chinese=''.join(re.findall(r'[\u4e00-\u9fff]',text))
    return Counter(words+[chinese[i:i+2] for i in range(max(0,len(chinese)-1))])


def tfidf_similarity(query,documents):
    bags=[tokens(query)]+[tokens(d) for d in documents]
    df=Counter(term for bag in bags for term in bag)
    vectors=[{term:(1+math.log(count))*(math.log((len(bags)+1)/(df[term]+1))+1) for term,count in bag.items()} for bag in bags]
    q=vectors[0];norm=math.sqrt(sum(v*v for v in q.values()))
    scores=[]
    for vector in vectors[1:]:
        denominator=norm*math.sqrt(sum(v*v for v in vector.values()))
        scores.append(sum(v*vector.get(k,0) for k,v in q.items())/denominator if denominator else 0.)
    return scores


def retrieve_cases(payload,overrides=None,threshold=.3,include_drafts=False,top_k=5,path=DEFAULT_PATH):
    threshold=numeric(threshold,'相似度門檻')
    if threshold>1 or not isinstance(top_k,int) or not 1<=top_k<=20: raise ValueError('門檻需為0–1，Top K 需為1–20')
    q=drawing_query(payload,overrides)
    if not q['material'] and not q['features']: raise ValueError('材質或加工特徵至少一項需有資料')
    candidates=[];excluded=[]
    source=normalize(Path(payload['source_file'].replace('\\','/')).name)
    for c in list_cases(path):
        if normalize(Path(c['source_file'].replace('\\','/')).name)==source: excluded.append(c['case_id']);continue
        if c['status']=='test_draft': continue
        if c['status']!='confirmed' and not include_drafts: continue
        if q['material'] and normalize(q['material'])!=normalize(c['material']): continue
        candidate=drawing_query(c['drawing_payload'],c.get('confirmed_fields'))
        candidates.append((c,candidate))
    texts=[' '.join([d['material'],d['surface'],d['features']]) for c,d in candidates]
    cosine=tfidf_similarity(' '.join([q['material'],q['surface'],q['features']]),texts)
    result=[]
    query_features=tags(q['features'])
    for (c,d),semantic in zip(candidates,cosine):
        components={};available={};reasons=[];differences=[]
        if q['material']: components['material']=1.;available['material']=.20;reasons.append('材質一致')
        if query_features:
            candidate_features=tags(d['features']);intersection=query_features&candidate_features
            components['features']=len(intersection)/len(query_features|candidate_features) if candidate_features else 0.
            available['features']=.20;reasons.append('匹配特徵：'+('、'.join(sorted(intersection)) or '無'))
            differences.extend('缺少特徵證據：'+t for t in sorted(query_features-candidate_features))
        components['text']=semantic;available['text']=.10
        if q['surface']:
            components['surface']=float(normalize(q['surface'])==normalize(d['surface']));available['surface']=.05
            if not components['surface']: differences.append('表面處理不同或未提供')
        if q['dimensions']:
            common=set(q['dimensions'])&set(d['dimensions']);available['dimensions']=.25
            components['dimensions']=sum(min(float(q['dimensions'][k]),float(d['dimensions'][k]))/max(float(q['dimensions'][k]),float(d['dimensions'][k])) for k in common)/len(q['dimensions'])
            differences.extend('案件尺寸未提供：'+k for k in set(q['dimensions'])-common)
            for key in common: reasons.append(f"尺寸 {key}：新件 {q['dimensions'][key]} / 案件 {d['dimensions'][key]} mm")
        for field,weight in [('holes',.10),('complexity',.10)]:
            if q[field] is not None:
                available[field]=weight
                if d[field] is None: components[field]=0.;differences.append(field+' 未提供')
                else: components[field]=1-min(1,abs(float(q[field])-float(d[field]))/max(1,abs(float(q[field])),abs(float(d[field]))))
        score=sum(components[k]*v for k,v in available.items())/sum(available.values())
        if score<threshold: continue
        result.append(dict(case_id=c['case_id'],part_name=c['part_name'],similarity=round(score,4),
            components=components,weights=available,reasons=reasons,differences=differences,
            historical_unit_price=c['unit_price'],currency=c['currency'],order_quantity=c['quantity'],
            tax_included=c['tax_included'],quote_date=c['quote_date'],status=c['status'],
            price_source=c.get('price_source'),development_only=c['status']!='confirmed',
            needs_confirmation=c['drawing_payload']['drawing']['待確認項目']))
    result.sort(key=lambda r:(-r['similarity'],r['case_id']))
    result=result[:top_k]
    prices=[r['historical_unit_price'] for r in result if r['currency']=='TWD']
    return dict(query=q,results=result[:top_k],excluded_case_ids=excluded,api_calls=0,
        retrieval_method='本機 TF-IDF 與尺寸/孔數/複雜度/材質加權檢索',threshold=threshold,
        price_distribution=dict(count=len(prices),minimum=min(prices),median=statistics.median(prices),maximum=max(prices)) if prices else None,
        notice='相似度是比對分數，不是價格準確率。歷史價格數量與稅別可能不同，不能直接套用。',
        query_needs_confirmation=payload['drawing']['待確認項目'])
