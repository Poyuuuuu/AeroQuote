'use strict';
const workflowCostMap = {quantity:'qty',weight_kg:'weight',material_rate:'materialRate',hours_per_piece:'hours',hour_rate:'hourRate',setup_cost:'setup',surface_cost_per_piece:'surfaceCost',other_cost_per_piece:'otherCost',markup_percent:'markup',tax_percent:'tax'};
state.requirementSessionId = sessionStorage.getItem('requirementSessionId');

function workflowGuide() {
  const steps = [
    ['上傳或匯入圖面','先載入 PDF、圖片、DXF，或已保存的讀圖 JSON。'],
    ['確認規格與需求','校正 AI 欄位，透過需求追問補齊缺少資訊。'],
    ['比較歷史案例','查看相似條件與差異，再到歷史訂單頁檢查趨勢。'],
    ['計算報價成本','填入重量、工時與費率，核對每項費用。'],
    ['AI 回饋與核定','產生有引用依據的說明，核定後回寫案例庫。']
  ];
  const [title, description] = steps[state.tab];
  return `<section class="workflow-guide"><div><strong>${esc(title)}</strong><p>${esc(description)}</p></div><div class="workflow-actions"><button class="secondary" id="startRequirements">開始需求追問</button>${state.requirementSessionId ? `<a class="secondary" target="_blank" rel="noopener" href="/quality?session=${esc(state.requirementSessionId)}">開啟需求紀錄</a><button class="green" id="applyRequirements">套用已確認需求</button>` : ''}<a class="secondary" href="/quality?view=orders">歷史訂單與趨勢</a></div></section>`;
}

function aiFeedbackPage() {
  if (!state.drawingPayload) return `<article class="panel"><h2>先載入讀圖資料</h2><p>AI 回饋需要圖面資訊與成本參數，才能查詢案例並說明報價。</p><div class="workflow-actions"><button class="primary" id="loadFeedbackExample">載入範例案件</button><button class="secondary" id="feedbackImport">匯入讀圖資料</button><button class="secondary" data-go="0">回到圖面匯入</button></div></article>`;
  return `<article class="panel"><h2>生成式 AI 回饋與人工核定</h2><div class="workflow-actions"><button class="secondary" data-go="3">檢查成本參數</button><button class="secondary" id="feedbackSettings">AI 與連線設定</button><a class="secondary" href="/static/feedback-history.html" target="_blank" rel="noopener">查看已保存 AI 回饋</a></div>${ragQuotePanel()}</article>`;
}

function bindWorkflow() {
  if ($('#loadFeedbackExample')) $('#loadFeedbackExample').onclick = () => safe(async () => {
    const example = await api('/api/quality/example-drawing');
    state.drawingPayload = example.drawingPayload;
    state.retrieval = await api('/api/retrieve-drawing', {drawingPayload:example.drawingPayload,threshold:state.threshold,includeDrafts:true});
    state.retrievalFeatures = state.retrieval.query.features;
    Object.assign(state.fields, example.fields, {qty:10,weight:.5,materialRate:160,hours:1,hourRate:700,setup:1000,surfaceCost:50,otherCost:20,markup:15,tax:5});
    state.demo = true;
    state.image = '';
    state.filename = example.drawingPayload.source_file;
    state.requirementSessionId = null;
    sessionStorage.removeItem('requirementSessionId');
    state.geometry = null;
    state.extracted = {...state.fields};
    state.ragSaveId = crypto.randomUUID();
    await recalc();
    render();
    notice('已載入範例案件。');
  });
  if ($('#feedbackImport')) $('#feedbackImport').onclick = () => $('#drawingJsonInput').click();
  if ($('#feedbackSettings')) $('#feedbackSettings').onclick = openSettings;
  if ($('#startRequirements')) $('#startRequirements').onclick = () => safe(async () => {
    const answers = {name:state.fields.name, material:state.fields.material};
    if (state.drawingPayload && !state.demo) for (const [key, field] of Object.entries(workflowCostMap)) {
      if (state.fields[field] !== undefined) answers[key] = state.fields[field];
    }
    const session = await api('/api/quality/sessions', {drawingPayload:state.drawingPayload, answers});
    state.requirementSessionId = session.id;
    sessionStorage.setItem('requirementSessionId',session.id);
    render();
    const link = document.createElement('a');
    link.href = '/quality?session=' + encodeURIComponent(session.id);
    link.target = '_blank';link.rel = 'noopener';link.click();
    notice('需求確認已建立。完成後回到本頁按「套用已確認需求」。');
  });
  if ($('#applyRequirements')) $('#applyRequirements').onclick = () => safe(async () => {
    const session = await api('/api/quality/sessions/' + state.requirementSessionId + '/apply', {drawingPayload:state.drawingPayload});
    const answers = session.answers;
    state.fields.name = answers.name;
    state.fields.material = answers.material;
    for (const [key,field] of Object.entries(workflowCostMap)) state.fields[field] = Number(answers[key]);
    if (state.drawingPayload) {
      state.drawingPayload.drawing.待確認項目 = [];
      state.drawingPayload.requirement_confirmation = {session_id:session.id,reviewer:session.confirmed_by,revision:session.revision,answers};
    }
    state.requirementSessionId = null;
    sessionStorage.removeItem('requirementSessionId');
    await recalc();
    notice('已套用核定需求與成本參數。圖面確認內容已保留於需求紀錄與讀圖 JSON。');
  });
}
