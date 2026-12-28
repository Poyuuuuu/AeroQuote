// Offline JSON import and historical-case retrieval integrated into the workspace.
function retrievalMetrics(){
 const best=state.retrieval?.results?.[0];
 return [['↗','Top Match',best?.part_name||'尚無符合案例','相似加工案件'],
 ['◎','相似度分數',best?Number(best.similarity??best.ranking_score/100).toFixed(3):'—','加權比對分數，不是價格準確率'],
 ['＄','歷史參考單價',best?String(best.historical_unit_price):'—',best?(best.currency||'幣別、數量與稅別待確認'):'尚無參考價格'],
 ['▤','本次估價狀態','待填成本參數','歷史價格不會自動套用新報價']];
}
function retrievalPanel(){
 const r=state.retrieval;
 return `<article class="panel" style="margin-bottom:20px"><div class="panel-title"><h2>歷史案件比對</h2><span class="tag">案例資料庫</span></div><p>匯入已保存的讀圖 JSON，比對人工確認案件與開發草稿。歷史單價不會自動套用報價。</p><button class="secondary" id="importDrawingJson">匯入讀圖資料</button>${state.drawingPayload?`<label class="form-label" for="retrievalFeatures">加工特徵（可人工修正）</label><input id="retrievalFeatures" value="${esc(state.retrievalFeatures)}"><label><input type="checkbox" id="includeDraftCases" ${state.includeDraftCases!==false?'checked':''}> 包含待核定案例</label><button class="primary" id="retrieveDrawing">依目前材質、表面處理與特徵重新檢索</button><p class="formula">來源：${esc(state.drawingPayload.source_file)} · ${esc(r?.notice||'尚未檢索')}</p><div class="info-box"><strong>來源待確認項目</strong>${state.drawingPayload.drawing.待確認項目.map(esc).join('<br>')||'仍需對照原圖確認'}</div><details><summary>查看與校正完整讀圖 JSON</summary><details><summary>進階：檢查與編輯完整讀圖資料</summary><textarea id="fullDrawingJson" style="width:100%;min-height:260px">${esc(JSON.stringify(state.drawingPayload,null,2))}</textarea><button class="secondary" id="applyFullDrawing">套用完整 JSON 校正</button></details><p><button class="primary" data-go="3">前往報價明細與 AI 解釋 →</button></p>`:''}${r?`<p>已排除來源案件：${esc(r.excluded_case_ids.join(', ')||'無同名來源')}</p>${r.price_distribution?`<p>歷史價分布：最低 ${r.price_distribution.minimum} / 中位 ${r.price_distribution.median} / 最高 ${r.price_distribution.maximum} TWD（數量與稅別可能不同）</p>`:''}${r.results.length?r.results.map(c=>`<div class="info-box"><strong>${esc(c.part_name)} · 歷史單價 ${esc(c.historical_unit_price)}（${esc(c.currency||'幣別待確認')}）</strong><p>相似度 ${Number(c.similarity??c.ranking_score/100).toFixed(3)}，不是價格準確率</p><p>${c.reasons.map(esc).join('；')}</p><p>${c.differences.map(esc).join('；')}</p><p>價格來源：${esc(c.price_source_text||c.price_source)}</p><p>${c.development_only?'待核定案例':'人工確認案件'}；數量 ${esc(c.order_quantity??'未知')}，稅別 ${esc(c.tax_included===null?'未知':c.tax_included?'含稅':'未稅')}。</p><details><summary>所有待確認項目</summary>${c.needs_confirmation.map(esc).join('<br>')}</details></div>`).join(''):'<div class="empty">排除來源案件後，沒有符合門檻的案例。</div>'}`:''}</article>`;
}

function ragQuotePanel(){
 const quote=state.ragQuote;
 return `<hr class="divider"><h3>報價計算與核定</h3><button class="primary" id="calculateRagQuote">計算成本與報價</button><button class="secondary" id="generateAiAdvice">產生 AI 報價回饋</button>${quote?`<p>規則建議未稅單價：TWD ${esc(quote.unit_price)} · 含稅總價 ${esc(quote.total)}</p><details><summary>計價明細</summary><table><thead><tr><th>成本項目</th><th>每件金額（TWD）</th></tr></thead><tbody>${Object.entries(quote.costs||{}).map(([key,value])=>`<tr><td>${esc(({material:'材料',machining:'加工',setup:'設定費攤提',surface:'表面處理',other:'其他費用'})[key]||key)}</td><td>${Number(value).toLocaleString('zh-TW',{maximumFractionDigits:2})}</td></tr>`).join('')}</tbody></table></details><span id="baselineDetailsEnd" hidden></span><label>最終未稅單價<input id="ragFinalPrice" type="number" min="0.01" value="${esc(quote.unit_price)}"></label><label>確認人員<input id="ragReviewer"></label><label>調整原因／採用假設<textarea id="ragSaveNote"></textarea></label><div class="rag-confirmation"><label class="rag-approval" for="ragApproval"><input id="ragApproval" type="checkbox"><span>我已核對規格、數量與成本，接受記錄中的待確認事項與假設</span></label><div class="rag-confirm-actions"><button class="green" id="confirmRagQuote">確認並儲存報價</button></div></div>`:''}${state.aiAdvice?`<div class="info-box"><strong>AI 建議（待人工確認）</strong>${esc(state.aiAdvice.explanation)}<p>引用：${state.aiAdvice.reference_case_ids.map(esc).join(', ')||'沒有可用案件'}</p><p>待確認事項：${state.drawingPayload.drawing.待確認項目.map(esc).join('；')}</p></div>`:''}`;
}
function ragOverrides(){return {name:state.fields.name,material:state.fields.material,surface:state.fields.surface,features:state.retrievalFeatures};}
function ragInputs(){const f=state.fields;for(const el of $$('[data-integrated-cost]'))if(Number(el.value)!==Number(f[el.dataset.integratedCost]??0))throw Error('成本欄位已變更，請先按套用參數並計算規則建議價');if(!(f.weight>0&&f.hours>0))throw Error('請先在報價明細填寫毛胚重量與每件工時');return {quantity:f.qty,weight_kg:f.weight,material_rate:f.materialRate,hours_per_piece:f.hours,hour_rate:f.hourRate,setup_cost:f.setup,surface_cost_per_piece:f.surfaceCost||0,other_cost_per_piece:f.otherCost||0,markup_percent:f.markup,tax_percent:f.tax};}
function ragRequest(){return {drawingPayload:state.drawingPayload,overrides:ragOverrides(),threshold:state.threshold,includeDrafts:state.includeDraftCases!==false};}
function bindAiBridge(){
 if($('#browseSharedCases'))$('#browseSharedCases').onclick=()=>safe(browseSharedCases);
 if($('#integratedCostForm'))$('#integratedCostForm').onsubmit=e=>{e.preventDefault();safe(async()=>{const values={...state.fields};$$('[data-integrated-cost]').forEach(el=>values[el.dataset.integratedCost]=Number(el.value));const old=state.fields;state.fields=values;try{const result=await api('/api/rag-quote',{...ragRequest(),inputs:ragInputs()});state.ragQuote=result.baseline;state.retrieval=result.retrieval;state.aiAdvice=null;state.ragSaveId=crypto.randomUUID();render();}catch(err){state.fields=old;throw err;}});};
 if($('#saveTestDraft'))$('#saveTestDraft').onclick=()=>safe(async()=>{const record=await api('/api/knowledge/test-draft',{...ragRequest(),inputs:ragInputs(),saveId:state.ragSaveId});notice('已保存測試草稿：'+record.case_id+'，不納入檢索或歷史價格。');});
 if($('#downloadDrawingJson'))$('#downloadDrawingJson').onclick=()=>downloadPayload();
 const button=$('#importDrawingJson');if(button)button.onclick=()=>$('#drawingJsonInput').click();
 const retrieveButton=$('#retrieveDrawing');if(retrieveButton)retrieveButton.onclick=()=>safe(async()=>{
   state.retrievalFeatures=$('#retrievalFeatures').value;state.includeDraftCases=$('#includeDraftCases').checked;
   state.retrieval=await api('/api/retrieve-drawing',ragRequest());state.ragQuote=null;state.aiAdvice=null;
   render();toast('案例比對完成');
 });
 if($('#applyFullDrawing'))$('#applyFullDrawing').onclick=()=>safe(async()=>{const payload=JSON.parse($('#fullDrawingJson').value);const form=new FormData();form.append('file',new Blob([JSON.stringify(payload)],{type:'application/json'}),'drawing.json');const response=await fetch('/api/drawing-json',{method:'POST',body:form});const data=await response.json();if(!response.ok)throw Error(data.error);state.drawingPayload=data.drawingPayload;Object.assign(state.fields,data.fields);state.retrieval=data.retrieval;state.retrievalFeatures=data.retrieval.query.features;state.ragQuote=null;state.aiAdvice=null;await recalc();notice('完整欄位校正已套用；報價需重新計算。');});
 if($('#calculateRagQuote'))$('#calculateRagQuote').onclick=()=>safe(async()=>{
   if(state.busy){toast('目前正在處理請求，請稍候');return;}
   const button=$('#calculateRagQuote');
   state.busy=true;button.disabled=true;button.textContent='正在計算材料、工時與報價…';
   try{
     const request={...ragRequest(),inputs:ragInputs()};
     const signature=JSON.stringify(request);
     const result=await api('/api/rag-quote',request);
     if(signature!==JSON.stringify({...ragRequest(),inputs:ragInputs()}))throw Error('成本或圖面已變更，請重新計算');
     const unchanged=JSON.stringify(state.ragQuote)===JSON.stringify(result.baseline)&&JSON.stringify(state.retrieval)===JSON.stringify(result.retrieval);
     state.ragQuote=result.baseline;state.retrieval=result.retrieval;
     if(!unchanged){state.aiAdvice=null;state.ragSaveId=crypto.randomUUID();}
     render();
     const details=$('#baselineDetailsEnd')?.previousElementSibling;
     if(details?.tagName==='DETAILS'){details.open=true;details.scrollIntoView({behavior:'smooth',block:'center'});}
     const message='計算完成：單件成本 TWD '+result.baseline.cost_per_piece+'，未稅單價 TWD '+result.baseline.unit_price+'，含稅總額 TWD '+result.baseline.total+'。'+(unchanged?'參數未變更，結果與上次相同。':'')+'未使用 AI 額度。';
     notice(message);toast(message);
   }finally{state.busy=false;button.disabled=false;button.textContent='計算成本與報價';}
 });
 if ($('#generateAiAdvice')) $('#generateAiAdvice').onclick = () => safe(async () => {
   if (state.busy) return;
   state.busy = true;
   const button = $('#generateAiAdvice');
   button.disabled = true;
   try {
     const status = await api('/api/quality/status');
     if (!state.settings.apiKey && !status.gemini_configured) {
       openSettings();
       throw Error('請先填寫 Gemini API Key，再產生 AI 回饋');
     }
     const request = {...ragRequest(), inputs:ragInputs(), model:state.settings.model, apiKey:state.settings.apiKey, demo:state.demo};
     const signature = JSON.stringify({drawingPayload:request.drawingPayload,overrides:request.overrides,inputs:request.inputs});
     button.textContent = 'AI 正在查案例與整理回饋…';
     notice('正在產生 AI 報價回饋…');
     const advice = await api('/api/ai-advice', request);
     const current = JSON.stringify({drawingPayload:state.drawingPayload,overrides:ragOverrides(),inputs:ragInputs()});
     if (signature !== current) throw Error('圖面或成本已變更，請依新資料重新產生 AI 回饋');
     state.aiAdvice = advice;
     state.ragQuote = advice.baseline;
     state.retrieval = advice.retrieval;
     state.ragSaveId = crypto.randomUUID();
     render();
     notice('AI 回饋已完成，可核對引用與待確認事項。評估樣本已自動保存。');
   } finally {
     state.busy = false;
     if ($('#generateAiAdvice')) {
       $('#generateAiAdvice').disabled = false;
       $('#generateAiAdvice').textContent = '產生 AI 報價回饋';
     }
   }
 });
 if($('#confirmRagQuote'))$('#confirmRagQuote').onclick=()=>safe(async()=>{const record=await api('/api/knowledge/confirm',{...ragRequest(),unitPrice:Number($('#ragFinalPrice').value),quantity:state.fields.qty,reviewer:$('#ragReviewer').value,note:$('#ragSaveNote').value,confirmation:$('#ragApproval').checked,saveId:state.ragSaveId,inputs:ragInputs(),adviceSampleId:state.aiAdvice?.evaluation_sample_id});notice('已寫回共用 CSV 知識庫：'+record.case_id);toast('正式案件已保存，後續可檢索');});
}
async function importDrawingJson(file){
 if(state.busy)return;
 state.busy=true;
 try{
  const form=new FormData();form.append('file',file);
  const response=await fetch('/api/drawing-json',{method:'POST',body:form});const data=await response.json();
  if(!response.ok)throw Error(data.error);
  // Clear prior geometry/cost estimates: imported evidence is not a cost estimate.
  state.fields={...state.fields,...data.fields,qty:1,length:0,width:0,thickness:0,holes:0,taps:0,boreCount:0,weight:0,hours:0,deburr:0,setup:0,surfaceArea:0,unitOverride:'',complexity:data.drawingPayload.geometry?.complexity??null,surfaceCost:0,otherCost:0,image:'',filename:data.drawingPayload.source_file,demo:false};
  state.drawingPayload=data.drawingPayload;state.retrieval=data.retrieval;state.ragQuote=null;state.aiAdvice=null;
  state.retrievalFeatures=data.retrieval.query.features;state.extracted={...state.fields};
  state.filename=data.drawingPayload.source_file;state.image='';state.demo=false;
  state.source=data.source;state.geometry=data.drawingPayload.geometry?.components?data.drawingPayload.geometry:null;state.corrections=[];state.confirmed=false;state.note='';
  state.tab=2;await recalc();
  notice('已匯入 JSON 並完成本機檢索。尚未載入原圖預覽；數量暫設 1，尺寸、孔數、重量與工時需人工填寫，才可估價。');
 }finally{state.busy=false;$('#drawingJsonInput').value='';}
}
document.addEventListener('DOMContentLoaded',()=>{
 $('#importJsonBtn').onclick=()=>$('#drawingJsonInput').click();
 $('#drawingJsonInput').onchange=e=>{if(e.target.files[0])safe(()=>importDrawingJson(e.target.files[0]));};
});

function geometryAnalysisPanel(){
 if(!state.geometry)return '';
 return `<div class="info-box"><strong>DXF 複雜度 ${esc(state.geometry.complexity)} / 10</strong>${(state.geometry.warnings||[]).map(esc).join('<br>')}<details><summary>五項幾何指標與分析依據</summary><pre>${esc(JSON.stringify(state.geometry,null,2))}</pre></details></div>`;
}
function drawingReviewPanel(){
 if(!state.drawingPayload)return '';
 return `<article class="panel"><h2>圖面待確認事項</h2><div class="info-box">${state.drawingPayload.drawing.待確認項目.map(esc).join('<br>')}</div><details><summary>進階：檢查與編輯完整讀圖資料</summary><textarea id="fullDrawingJson" style="width:100%;min-height:260px">${esc(JSON.stringify(state.drawingPayload,null,2))}</textarea><button class="green" id="applyFullDrawing">驗證並套用完整校正</button><button class="secondary" id="downloadDrawingJson">下載讀圖資料</button></details></article>`;
}
function integratedQuotePage(){
 const fields=[['qty','報價數量',1],['weight','每件毛胚重量 kg',.01],['materialRate','材料費率 TWD/kg',1],['hours','每件加工小時',.01],['hourRate','加工時薪 TWD',1],['setup','整批設定費 TWD',1],['surfaceCost','每件表面處理費 TWD',.01],['otherCost','每件其他費用 TWD',.01],['markup','成本加價率 %',.1],['tax','營業稅 %',.1]];
 return `<article class="panel"><h2>填寫成本並計算報價</h2><button class="secondary" id="browseSharedCases">查看已儲存案件</button><p>依本次重量、工時與費率計價。計算完成後到「AI 回饋與核定」取得說明及保存案件。</p><form id="integratedCostForm"><div class="edit-grid">${fields.map(([k,label,step])=>`<label class="form-label">${label}<input data-integrated-cost="${k}" type="number" min="${k==='qty'?1:0}" step="${step}" value="${esc(state.fields[k]??0)}" required></label>`).join('')}</div><button class="primary" type="submit">套用參數並計算規則建議價</button></form>${state.ragQuote?`<div class="info-box"><strong>單件成本 TWD ${esc(state.ragQuote.cost_per_piece)}</strong><p>未稅單價 ${esc(state.ragQuote.unit_price)}，含稅總額 ${esc(state.ragQuote.total)}</p></div>`:""}<button class="green" data-go="4">下一步：AI 回饋與核定</button></article>`;
}
function downloadPayload(){
 const url=URL.createObjectURL(new Blob([JSON.stringify(state.drawingPayload,null,2)],{type:'application/json'}));
 const link=document.createElement('a');link.href=url;link.download='reviewed_drawing.json';link.click();URL.revokeObjectURL(url);
}

async function browseSharedCases(){
 const cases=await api('/api/knowledge');$('#savedCount').textContent=cases.length;
 $('#historyContent').innerHTML=cases.map(c=>`<div class="history-item"><div><strong>${esc(c.part_name)}</strong><small>${esc(c.status==='test_draft'?'測試草稿':c.status==='confirmed'?'人工確認':'歷史待核定案例')} · ${esc(c.case_id)}</small></div><div>${esc(c.unit_price)} TWD <button class="secondary" data-shared-load="${esc(c.case_id)}">載入</button></div></div>`).join('');
 $$('[data-shared-load]').forEach(button=>button.onclick=()=>safe(async()=>{
  const c=cases.find(item=>item.case_id===button.dataset.sharedLoad);
  const form=new FormData();form.append('file',new Blob([JSON.stringify(c.drawing_payload)],{type:'application/json'}),'drawing.json');
  const response=await fetch('/api/drawing-json',{method:'POST',body:form});const data=await response.json();if(!response.ok)throw Error(data.error);
  state.drawingPayload=data.drawingPayload;state.retrieval=data.retrieval;state.retrievalFeatures=data.retrieval.query.features;
  state.fields={...state.fields,...data.fields,qty:c.quantity||1,weight:0,hours:0,setup:0,surfaceCost:0,otherCost:0};
  const mapping={quantity:'qty',weight_kg:'weight',material_rate:'materialRate',hours_per_piece:'hours',hour_rate:'hourRate',setup_cost:'setup',surface_cost_per_piece:'surfaceCost',other_cost_per_piece:'otherCost',markup_percent:'markup',tax_percent:'tax'};
  for(const [key,value] of Object.entries(c.cost_inputs||{}))if(mapping[key])state.fields[mapping[key]]=value;
  state.image='';state.filename=c.source_file;state.demo=false;state.geometry=c.drawing_payload.geometry?.components?c.drawing_payload.geometry:null;
  state.aiAdvice=null;state.ragQuote=c.quote_result||null;state.ragSaveId=crypto.randomUUID();state.tab=3;state.confirmed=false;
  $('#historyDialog').close();render();notice('案件已載入；保存前請重新核對數量、費用及待確認項目。');
 }));
 $('#historyDialog').showModal();
}
