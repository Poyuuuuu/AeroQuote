'use strict';
(async()=>{
 const response=await fetch('/api/quality/samples');if(!response.ok)throw Error('無法載入回饋紀錄');
 const rows=(await response.json()).filter(row=>row.auto_captured);
 const select=document.querySelector('#records');
 for(const row of rows){const option=document.createElement('option');option.value=row.id;option.textContent=row.source_reference+' · '+new Date(row.created_at).toLocaleString('zh-TW');select.append(option);}
 function show(){
 const row=rows.find(item=>item.id===select.value);
 document.querySelector('#question').textContent=row?.user_input||'';
 document.querySelector('#saved-question').hidden=!row?.user_input;
 if(!row){document.querySelector('#response').textContent='尚無已保存回饋';return;}
 document.querySelector('#response').textContent=row.response;
 document.querySelector('#references').textContent='引用：'+(row.reference_case_ids||[]).join('、');
 document.querySelector('#tools').textContent='工具：'+(row.tool_trace||[]).map(item=>item.tool).join(' → ');
 let context={};for(const item of row.retrieved_contexts||[]){try{const value=JSON.parse(item);if(value.baseline)context=value;}catch{}}
 document.querySelector('#pending').textContent=(context.pending||[]).join('；');
 }select.onchange=show;show();
})().catch(error=>document.querySelector('#response').textContent=error.message);
