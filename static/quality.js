'use strict';
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const money = value => value == null ? '待補' : Number(value).toLocaleString('zh-TW', {maximumFractionDigits: 2});
let currentSession = null;
let orderData = {orders: [], series: [], comparisons: []};
let sampleData = [];
let evaluationTimer = null;
const costLabels = {material:'材料', machining:'加工', setup:'設置費攤提', surface:'表面處理', other:'其他'};
const titles = {
  requirements: ['需求追問與確認', '一次確認一個缺少的規格或成本欄位，保留每次問答與最後確認人員。'],
  orders: ['歷史訂單與報價趨勢', '匯入正式訂單，按相同規格與數量比較未稅單價。'],
  costs: ['預估與實際成本核對', '逐項比較材料、加工與其他成本，檢查工時及估價差異。'],
  evaluation: ['生成式 AI 回饋評估', '核對 AI 回覆與引用依據，再以 RAGAs 評估三項品質指標。']
};

async function api(url, body) {
  const options = body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)};
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || '處理失敗，請稍後重試');
  return data;
}
function message(value, error = false) {
  $('#message').textContent = value;
  $('#message').classList.toggle('error', error);
}
async function safe(action, button) {
  if (button?.disabled) return;
  if (button) button.disabled = true;
  try { await action(); } catch (error) { message(error.message, true); }
  finally { if (button) button.disabled = false; }
}
function table(headers, rows) {
  return `<table class="data-table"><thead><tr>${headers.map(value => `<th>${esc(value)}</th>`).join('')}</tr></thead><tbody>${rows.map(row => `<tr>${row.map(value => `<td>${esc(value)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}
function showView(view) {
  if (!titles[view]) view = 'requirements';
  for (const section of document.querySelectorAll('.view')) section.hidden = section.id !== view;
  for (const button of document.querySelectorAll('[data-view]')) {
    button.classList.toggle('active', button.dataset.view === view);
    button.setAttribute('aria-pressed', button.dataset.view === view);
  }
  $('#title').textContent = titles[view][0];
  $('#subtitle').textContent = titles[view][1];
  const url = new URL(location);
  url.searchParams.set('view', view);
  history.replaceState(null, '', url);
  if (view === 'orders' || view === 'costs') safe(loadOrders);
  if (view === 'evaluation') safe(loadEvaluation);
}

async function loadSessionList() {
  const sessions = await api('/api/quality/sessions');
  $('#sessions').innerHTML = '<option value="">選擇需求紀錄</option>' + sessions.map(row => `<option value="${esc(row.id)}">${esc(row.name)} · ${row.confirmed_by ? '已確認' : '進行中'}</option>`).join('');
  if (currentSession) $('#sessions').value = currentSession.id;
}
async function loadSession(ident) {
  if (!ident) return;
  currentSession = await api('/api/quality/sessions/' + encodeURIComponent(ident));
  const url = new URL(location);
  url.searchParams.set('session', ident);
  history.replaceState(null, '', url);
  renderSession();
  await loadSessionList();
}
function renderSession() {
  const session = currentSession;
  const next = session.questions[0];
  const available = [...session.fields.map(field => [field.key, field.label]), ...session.pending.map((item, index) => ['pending_' + index, item])];
  $('#sessionContent').innerHTML = `<article class="panel"><h2>${esc(session.answers.name || '新需求')}</h2><p>${esc(session.source_file || '手動建立')} · ${session.confirmed_by ? '已確認，確認人員 ' + esc(session.confirmed_by) : '待確認 ' + session.questions.length + ' 項'}</p>
    <div class="conversation">${session.transcript.map(row => `<p class="${row.role === 'user' ? 'user' : ''}"><small>${row.role === 'user' ? '你的回答' : '系統追問'}</small>${esc(row.text)}</p>`).join('')}</div>
    <form id="answerForm"><label>作答或修改已填欄位<select id="answerField">${available.map(([key, label]) => `<option value="${esc(key)}">${esc(label)}${key in session.answers ? '（已填）' : ''}</option>`).join('')}</select></label><p class="question" id="nextQuestion"></p><label>確認內容<input id="answerValue" required autocomplete="off"></label><button class="primary" type="submit">保存回答並繼續</button></form>
    <details><summary>檢查所有已填內容</summary>${table(['欄位', '內容'], available.filter(([key]) => key in session.answers).map(([key,label]) => [label,session.answers[key]]))}</details>
    ${!next ? `<form id="confirmSession"><label>確認人員<input id="sessionReviewer" value="${esc(session.confirmed_by || '')}" required></label><button class="green" type="submit">核對完成，確認本次需求</button></form><p>回到原報價工作台按「套用已確認需求」，即可帶回成本欄位。</p>` : ''}
    <button class="secondary" id="downloadSession">下載問答與確認紀錄</button></article>`;
  $('#answerField').value = next?.key || 'name';
  function updateQuestion() {
    const key = $('#answerField').value;
    const field = session.fields.find(item => item.key === key);
    $('#nextQuestion').textContent = session.questions.find(item => item.key === key)?.question || (field ? '請核對並輸入' + field.label : session.pending[Number(key.split('_')[1])]);
    const input = $('#answerValue');
    input.type = field && field.type !== 'text' ? 'number' : 'text';
    input.step = field?.type === 'positive_integer' ? '1' : 'any';
    input.min = field?.type?.startsWith('positive') ? (field.type === 'positive_integer' ? '1' : '0.000001') : '0';
    input.value = session.answers[key] ?? '';
  }
  updateQuestion();
  $('#answerField').onchange = updateQuestion;
  $('#answerForm').onsubmit = event => {
    event.preventDefault();
    safe(async () => {
      currentSession = await api('/api/quality/sessions/' + session.id, {revision:session.revision, key:$('#answerField').value, value:$('#answerValue').value});
      renderSession();
    }, event.submitter);
  };
  if ($('#confirmSession')) $('#confirmSession').onsubmit = event => {
    event.preventDefault();
    safe(async () => {
      currentSession = await api('/api/quality/sessions/' + session.id, {revision:session.revision, action:'confirm', reviewer:$('#sessionReviewer').value});
      renderSession();
      await loadSessionList();
      message('需求已確認，可回工作台套用。');
    }, event.submitter);
  };
  $('#downloadSession').onclick = () => download('requirements-' + session.id + '.json', session);
  const conversation = $('.conversation');
  conversation.scrollTop = conversation.scrollHeight;
}
function download(filename, content) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(content, null, 2)], {type:'application/json'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const orderFields = [
  ['order_no','訂單編號','text'], ['order_date','訂單日期','date'], ['part_name','零件名稱','text'],
  ['material','材質','text'], ['specification','規格／版本','text'], ['quantity','件數','number'],
  ['unit_price','成交單價','number'], ['currency','幣別，例如 TWD','text'], ['tax_percent','稅率 %','number'],
  ['reviewer','資料確認人員','text'], ['source_reference','來源單號／文件','text']
];
const estimateFields = [
  ['weight_kg','預估每件毛胚重量 kg'], ['material_rate','預估材料費率／kg'], ['hours_per_piece','預估每件工時'],
  ['hour_rate','預估加工時薪'], ['setup_cost','預估整批設置費'], ['surface_cost_per_piece','預估每件表面費'],
  ['other_cost_per_piece','預估每件其他費'], ['markup_percent','成本加價率 %']
];
function prepareOrderForm() {
  $('#orderFields').innerHTML = orderFields.map(([key,label,type]) => `<label>${esc(label)}<input name="${key}" type="${type}" ${type === 'number' ? 'min="0" step="any"' : ''} required></label>`).join('') + '<label>單價稅別<select name="tax_included"><option value="false">未稅</option><option value="true">含稅</option></select></label>';
  $('#costFields').innerHTML = estimateFields.map(([key,label]) => `<label>${label}<input name="est_${key}" type="number" min="0" step="any"></label>`).join('') + Object.entries(costLabels).map(([key,label]) => `<label>實際每件${label}費<input name="actual_${key}" type="number" min="0" step="any"></label>`).join('') + '<label>實際每件工時<input name="actual_hours_per_piece" type="number" min="0" step="any"></label>';
  $('#orderForm').onsubmit = event => {
    event.preventDefault();
    safe(async () => {
      const form = new FormData(event.currentTarget);
      const order = Object.fromEntries(orderFields.map(([key]) => [key, form.get(key)]));
      order.tax_included = form.get('tax_included');
      if ($('#includeCosts').checked) {
        order.estimated_inputs = Object.fromEntries(estimateFields.map(([key]) => [key, form.get('est_' + key) || null]));
        order.estimated_inputs.quantity = order.quantity;
        order.estimated_inputs.tax_percent = order.tax_percent;
        order.actual_costs = Object.fromEntries(Object.keys(costLabels).map(key => [key, form.get('actual_' + key) || null]));
        order.actual_hours_per_piece = form.get('actual_hours_per_piece');
      }
      const file = new File([JSON.stringify([order])], 'order.json', {type:'application/json'});
      await uploadOrders(file);
      $('#orderMode').value = 'false';
      await loadOrders();
    }, event.submitter);
  };
}
async function uploadOrders(file) {
  const form = new FormData();
  form.append('file', file);
  const response = await fetch('/api/quality/orders/import', {method:'POST', body:form});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  message('已匯入 ' + result.imported + ' 筆訂單。相同訂單編號會更新原紀錄。');
}
async function loadOrders() {
  orderData = await api('/api/quality/orders?demo=' + $('#orderMode').value);
  const previous = $('#series').value;
  $('#series').innerHTML = orderData.series.map((row,index) => `<option value="${index}">${esc(row.name)}</option>`).join('');
  if (orderData.series[previous]) $('#series').value = previous;
  $('#orderSummary').textContent = ($('#orderMode').value === 'true' ? '合成示範' : '正式匯入') + ' · ' + orderData.orders.length + ' 筆訂單';
  $('#ordersTable').innerHTML = table(['日期','訂單','品名／規格','材質','數量','原始單價','稅別','未稅單價','來源'], orderData.orders.map(row => [row.order_date,row.order_no,row.part_name+' / '+row.specification,row.material,row.quantity,row.currency+' '+money(row.unit_price),row.tax_included?'含稅':'未稅',money(row.net_unit_price),row.source_reference]));
  $('#costComparisons').innerHTML = orderData.comparisons.length ? orderData.comparisons.map(row => `<article><h3>${esc(row.order_no)} · ${esc(row.currency)}／件</h3><p>預估 ${money(row.estimated)}，實際 ${money(row.actual)}，差異 ${money(row.difference)}，絕對誤差 ${row.error_percent == null ? '實際成本為零，無法計算百分比' : row.error_percent + '%'}。</p><p>每件工時：預估 ${money(row.estimated_hours)} 小時，實際 ${money(row.actual_hours)} 小時。</p>${table(['成本項目','預估／件','實際／件','實際減預估'],row.components.map(item => [costLabels[item.key],money(item.estimated),money(item.actual),money(item.difference)]))}</article>`).join('<hr class="divider">') : '<div class="empty">目前沒有完整的預估與實際成本。可先到歷史訂單頁載入合成示範，或新增附有成本的正式訂單。</div>';
  drawChart();
}
function drawChart() {
  const row = orderData.series[Number($('#series').value)];
  const canvas = $('#trendChart');
  canvas.hidden = !row;
  $('#chartEmpty').hidden = !!row;
  $('#chartEmpty').textContent = '尚無完整訂單，可匯入資料或切換合成示範。';
  if (!row || $('#orders').hidden) return;
  const width = Math.max(canvas.clientWidth, 400);
  const height = 300;
  canvas.width = width * devicePixelRatio;
  canvas.height = height * devicePixelRatio;
  const ctx = canvas.getContext('2d');
  ctx.scale(devicePixelRatio, devicePixelRatio);
  ctx.clearRect(0,0,width,height);
  const padding = {left:85,right:35,top:30,bottom:50};
  const points = row.points;
  const prices = points.map(item => item.price);
  const lower = Math.min(...prices) * .9;
  const upper = Math.max(...prices) * 1.1 || 1;
  const dates = points.map(item => Date.parse(item.date + 'T00:00:00Z'));
  const minDate = Math.min(...dates), maxDate = Math.max(...dates);
  const x = index => minDate === maxDate ? (width + padding.left - padding.right)/2 : padding.left + (dates[index]-minDate)/(maxDate-minDate)*(width-padding.left-padding.right);
  const y = value => height-padding.bottom-(value-lower)/(upper-lower)*(height-padding.top-padding.bottom);
  ctx.font = '12px "Microsoft JhengHei", sans-serif';
  for(let i=0;i<=4;i++) {
    const value = lower + (upper-lower)*i/4;
    ctx.strokeStyle = '#bac8d8';ctx.beginPath();ctx.moveTo(padding.left,y(value));ctx.lineTo(width-padding.right,y(value));ctx.stroke();
    ctx.fillStyle = '#172b43';ctx.textAlign='right';ctx.fillText(money(value),padding.left-10,y(value)+4);
  }
  ctx.strokeStyle='#2159a7';ctx.lineWidth=2;ctx.beginPath();points.forEach((item,index) => index ? ctx.lineTo(x(index),y(item.price)) : ctx.moveTo(x(index),y(item.price)));ctx.stroke();
  points.forEach((item,index) => {
    ctx.fillStyle='#2159a7';ctx.beginPath();ctx.arc(x(index),y(item.price),4,0,Math.PI*2);ctx.fill();
    ctx.fillStyle='#172b43';ctx.textAlign='center';
    if (points.length <= 8 || index === 0 || index === points.length-1) ctx.fillText(item.date,x(index),height-20);
  });
  ctx.textAlign='left';ctx.fillStyle='#172b43';ctx.fillText('未稅單價',padding.left,15);
}

async function loadEvaluation() {
  const [status, samples] = await Promise.all([api('/api/quality/status'), api('/api/quality/samples')]);
  sampleData = samples;
  $('#evalStatus').textContent = `待整理／確認樣本 ${samples.filter(row => !row.reviewed).length} 筆，正式已確認 ${status.reviewed_samples} 筆。${status.ragas_installed ? '評估環境已就緒。' : '評估環境尚未安裝，請執行 install_evaluation.ps1。'}${status.gemini_configured ? '後端 Gemini 金鑰已設定。' : '執行評估時請填寫 Gemini API Key。'}`;
  $('#samples').innerHTML = '<option value="">選擇樣本</option>' + samples.map(row => `<option value="${esc(row.id)}">${row.is_demo ? '合成示範' : row.reviewed ? '已確認' : '待確認'} · ${esc(row.user_input.slice(0,45))}</option>`).join('');
  $('#runs').innerHTML = '<option value="">選擇評估報告</option>' + status.evaluations.map(row => `<option value="${esc(row.id)}">${esc(row.created_at)} · ${esc(row.status)}${row.is_demo ? ' · 合成示範' : ''}</option>`).join('');
}
function fillSample(sample = {}) {
  for (const [id,key] of [['sampleId','id'],['sampleQuestion','user_input'],['sampleResponse','response'],['sampleReference','reference'],['sampleSource','source_reference'],['sampleReviewer','reviewer']]) $('#'+id).value = sample[key] || '';
  $('#sampleContexts').value = (sample.retrieved_contexts || []).join('\n\n');
  $('#sampleReviewed').checked = !!sample.reviewed;
  for (const id of ['sampleQuestion','sampleResponse','sampleContexts','sampleSource']) $('#'+id).readOnly = !!sample.auto_captured;
}
async function showRun(ident, poll = false) {
  if (!ident) return;
  clearTimeout(evaluationTimer);
  const run = await api('/api/quality/evaluations/' + encodeURIComponent(ident));
  $('#evaluationResult').innerHTML = `<p>${run.is_demo ? '合成示範評估' : '人工確認資料集評估'} · ${esc(run.status)} · ${run.results.length} / ${run.dataset.length} 筆</p>` + (run.summary ? `<div class="result-grid">${Object.entries(run.summary).map(([key,value]) => `<div>${esc(key)}<strong>${value.toFixed(3)}</strong>${value >= .8 ? '達本次門檻' : '待改善'}</div>`).join('')}</div><p>${run.passed ? '本次三項平均皆達 0.8。' : '本次尚有指標低於 0.8。'}${run.is_demo ? '資料集為合成示範，正式成效需另以實際案件評估。' : ''}</p>` : '') + (run.error ? `<p class="pre-wrap">${esc(run.error)}</p>` : '') + '<button id="downloadRun" class="secondary">下載完整評估報告</button>';
  $('#downloadRun').onclick = () => download('ragas-' + ident + '.json',run);
  if (poll && ['running','queued'].includes(run.status)) evaluationTimer = setTimeout(() => safe(() => showRun(ident,true)),3000);
  else if (poll) await loadEvaluation();
}

document.querySelectorAll('[data-view]').forEach(button => button.onclick = () => showView(button.dataset.view));
$('#newSession').onclick = () => safe(async () => { const session = await api('/api/quality/sessions', {});await loadSession(session.id); }, $('#newSession'));
$('#loadSession').onclick = () => safe(() => loadSession($('#sessions').value), $('#loadSession'));
$('#orderMode').onchange = () => safe(loadOrders);
$('#series').onchange = drawChart;
window.addEventListener('resize', drawChart);
$('#importOrders').onclick = () => $('#ordersFile').click();
$('#ordersFile').onchange = () => safe(async () => {if ($('#ordersFile').files[0]) {await uploadOrders($('#ordersFile').files[0]);await loadOrders();}$('#ordersFile').value='';});
for(const id of ['demo','evalDemo']) $('#'+id).onclick = () => safe(async () => {message((await api('/api/quality/demo',{})).message);$('#orderMode').value='true';await Promise.all([loadOrders(),loadEvaluation()]);},$('#'+id));
$('#loadSample').onclick = () => fillSample(sampleData.find(row => row.id === $('#samples').value));
$('#newSample').onclick = () => fillSample();
$('#sampleForm').onsubmit = event => {
  event.preventDefault();
  safe(async () => {
    await api('/api/quality/samples',{id:$('#sampleId').value || undefined,user_input:$('#sampleQuestion').value,response:$('#sampleResponse').value,retrieved_contexts:$('#sampleContexts').value.split(/\n\s*\n/).map(value=>value.trim()).filter(Boolean),reference:$('#sampleReference').value,source_reference:$('#sampleSource').value,reviewer:$('#sampleReviewer').value,reviewed:$('#sampleReviewed').checked});
    message('評估樣本已保存。');await loadEvaluation();
  },event.submitter);
};
$('#evalMode').onchange = () => {$('#exportSamples').href='/api/quality/samples/export?demo='+$('#evalMode').value;};
$('#evalForm').onsubmit = event => {
  event.preventDefault();
  safe(async () => {
    const result = await api('/api/quality/evaluate',{demo:$('#evalMode').value==='true',apiKey:$('#evalKey').value,model:$('#evalModel').value,embedding_model:$('#embeddingModel').value});
    message('評估已開始，可在此頁查看進度。');await showRun(result.id,true);
  },event.submitter);
};
$('#loadRun').onclick = () => safe(() => showRun($('#runs').value,true),$('#loadRun'));
prepareOrderForm();
fillSample();
safe(async () => {await loadSessionList();const params=new URLSearchParams(location.search);showView(params.get('view')||'requirements');if(params.get('session')) await loadSession(params.get('session'));});
