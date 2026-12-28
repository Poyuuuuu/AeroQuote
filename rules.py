"""Auditable cost baseline with RAG reference context; no inferred machining time."""
from knowledge_base import numeric


def quote_baseline(inputs,retrieval=None):
    required=['quantity','weight_kg','material_rate','hours_per_piece','hour_rate','setup_cost','surface_cost_per_piece','other_cost_per_piece','markup_percent','tax_percent']
    missing=[key for key in required if inputs.get(key) is None]
    if missing: return dict(status='needs_input',missing=missing,unit_price=None,total=None)
    values={k:numeric(inputs[k],k) for k in required}
    qty=values['quantity']
    if qty<1 or qty!=int(qty): raise ValueError('數量需為正整數')
    if values['markup_percent']>1000 or values['tax_percent']>100: raise ValueError('加價率或稅率超出範圍')
    costs=dict(material=values['weight_kg']*values['material_rate'],machining=values['hours_per_piece']*values['hour_rate'],
        setup=values['setup_cost']/qty,surface=values['surface_cost_per_piece'],other=values['other_cost_per_piece'])
    cost=sum(costs.values());unit=round(cost*(1+values['markup_percent']/100),2)
    subtotal=round(unit*qty,2);tax=round(subtotal*values['tax_percent']/100,2)
    references=(retrieval or {}).get('results',[])
    return dict(status='draft',costs=costs,cost_per_piece=round(cost,2),unit_price=unit,quantity=int(qty),
        subtotal=subtotal,tax=tax,total=round(subtotal+tax,2),currency='TWD',
        references=[dict(case_id=r['case_id'],historical_unit_price=r['historical_unit_price'],similarity=r['similarity']) for r in references],
        explanation='材料＋每件加工＋批次設定攤提＋表面＋其他費用，再依成本加價率計算；歷史價供差異檢查，未替代成本。',
        warnings=['加工工時、毛胚重量與費率需人工確認；其他費用若含孔加工，不要與工時重複計價。'])
