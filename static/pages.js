// Các tab: Nhập ván, Lịch sử, Thống kê, cùng đổi giao diện. Nạp sau app.js.
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const post=(u,b)=>fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});
// ---- phân tích chạy nền: nối lại, theo dõi, hủy ----
async function follow(on){
  const res=await fetch('/api/job/stream'),rd=res.body.getReader(),dec=new TextDecoder();let buf='';
  for(;;){const {done,value}=await rd.read();if(done)break;buf+=dec.decode(value,{stream:true});
    let k;while((k=buf.indexOf('\n\n'))>=0){const ev=JSON.parse(buf.slice(buf.indexOf('data: ')+6,k));buf=buf.slice(k+2);if(ev.type!=='ping')on(ev)}}}
function running(on,txt){$('#job').hidden=!on;$('#cancel').disabled=false;$('#run').disabled=on;$('#irun').disabled=on;if(txt!=null)$('#jtxt').textContent=txt}
let BTOT=0;
async function attach(kind,idx){
  running(true,'Đang phân tích (chạy nền, có thể đóng trang)...');
  try{await follow(ev=>kind==='single'?singleEv(ev):batchEv(ev,idx))}
  catch(e){(kind==='single'?$('#msg'):$('#imsg')).textContent='Mất kết nối với server: '+e.message}
  running(false);
}
function singleEv(ev){
  if(ev.type==='progress')$('#jtxt').textContent=`Đang phân tích ${ev.done}/${ev.total} thế cờ`;
  handle(ev);
}
function batchEv(ev,idx){
  const st=idx&&idx[ev.i]!==undefined?$(`#ig${idx[ev.i]} .st`):null;
  if(ev.type==='batch')BTOT=ev.total;
  else if(ev.type==='b_progress'){$('#jtxt').textContent=`Hàng loạt: ván ${ev.i+1}/${BTOT} · ${ev.done}/${ev.total} thế cờ`;if(st)st.textContent=`· đang phân tích ${ev.done}/${ev.total}`}
  else if(ev.type==='b_done'&&st){st.textContent=`· ✓ chính xác ${ev.summary.w.accuracy}% / ${ev.summary.b.accuracy}%`+(ev.cached?' (có sẵn) ':' ');
    const nx=st.nextElementSibling;if(nx&&nx.matches('a'))nx.remove();st.insertAdjacentHTML('afterend',`<a href="#" data-id="${ev.id}">mở</a>`)}
  else if(ev.type==='b_error'&&st)st.textContent='· lỗi: '+ev.msg;
  else if(ev.type==='batch_end')$('#imsg').textContent='Xong. Kết quả đã lưu vào Lịch sử và Thống kê.';
  else if(ev.type==='cancelled'){$('#imsg').textContent='Đã hủy. Các ván đã xong vẫn nằm trong Lịch sử.';
    (idx||[]).forEach(i=>{const t=$(`#ig${i} .st`);if(t&&/chờ|đang/.test(t.textContent))t.textContent='· đã hủy'})}
}
$('#cancel').onclick=async()=>{$('#cancel').disabled=true;$('#jtxt').textContent='Đang hủy...';try{await post('/api/cancel',{})}catch(e){}};

// ---- giao diện màu ----
const th=$('#theme');th.value=document.documentElement.dataset.theme;
th.onchange=()=>{document.documentElement.dataset.theme=th.value;try{localStorage.theme=th.value}catch(e){}};

// ---- bộ quân & màu bàn cờ ----
const LS=(k,v)=>{try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){return null}};
const BOARDS={green:['#eeeed2','#769656','rgba(246,246,105,.6)'],brown:['#f0d9b5','#b58863','rgba(255,214,90,.5)'],
  blue:['#dee3e6','#8ca2ad','rgba(255,214,90,.5)'],gray:['#e6e6e6','#8f8f8f','rgba(255,214,90,.5)']};
const pcs=document.head.appendChild(document.createElement('style'));
function applyPieces(n){const s=PIECES[n]||PIECES.cburnett;let c='';for(const k in s)c+=`.pc.${k}{background-image:url("${s[k]}")}`;pcs.textContent=c}
function applyBoard(n){const r=document.documentElement.style,b=BOARDS[n];['--lt','--dk','--hl'].forEach((v,i)=>b?r.setProperty(v,b[i]):r.removeProperty(v))}
{const p=PIECES[LS('pset')]?LS('pset'):'cburnett',b=BOARDS[LS('bset')]?LS('bset'):'';
 $('#pset').value=p;$('#bset').value=b;applyPieces(p);applyBoard(b);
 $('#pset').onchange=e=>{applyPieces(e.target.value);LS('pset',e.target.value)};
 $('#bset').onchange=e=>{applyBoard(e.target.value);LS('bset',e.target.value)}}

// ---- tab ----
function tab(n){
  document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('on',t.id==='t-'+n));
  document.querySelectorAll('#tabs button').forEach(b=>b.classList.toggle('on',b.dataset.tab===n));
  if(n==='history')loadHistory();if(n==='stats')loadStats();
}
$('#tabs').onclick=e=>{const b=e.target.closest('button');if(b)tab(b.dataset.tab)};
$('#pgn').addEventListener('input',()=>window.SRC=null);

async function openId(id){const r=await fetch('/api/game?id='+id);if(r.ok){openResult(await r.json());tab('analyze')}}

// ---- lịch sử ----
async function loadHistory(){
  const L=await (await fetch('/api/history')).json();
  $('#hlist').innerHTML=L.length?L.map(g=>`<div class="panel g"><div><div class="t">${esc(g.white)} – ${esc(g.black)}</div>
    <div class="m">${esc(g.result)} · ${esc(g.date)} · ${g.moves} nước · chính xác ${g.acc_w}% / ${g.acc_b}% · ${g.seconds}s, ${g.multipv} gợi ý · ${esc(g.source)}</div></div>
    <div class="a"><button data-open="${g.id}" data-tip="Mở lại kết quả, không phải chạy lại">Mở</button><button data-del="${g.id}" data-tip="Xóa ván này khỏi lịch sử">Xóa</button></div></div>`).join('')
    :'<p class="sub">Chưa có ván nào. Ván đã phân tích sẽ tự lưu ở đây.</p>';
}
$('#hlist').onclick=async e=>{const b=e.target.closest('button');if(!b)return;
  if(b.dataset.open)openId(b.dataset.open);
  else if(b.dataset.del&&confirm('Xóa ván này khỏi lịch sử?')){await post('/api/delete',{id:+b.dataset.del});loadHistory()}};

// ---- nhập ván + hàng loạt ----
let IMP=[];
$('#iget').onclick=async()=>{
  const q=$('#iq').value.trim();if(!q){$('#imsg').textContent='Hãy nhập tên tài khoản hoặc link ván.';return}
  $('#iget').disabled=true;$('#imsg').textContent='Đang tải...';$('#ilist').innerHTML='';$('#ibatch').hidden=true;
  try{
    const d=await (await post('/api/import',{source:$('#isrc').value,query:q,count:+$('#icnt').value||10})).json();
    if(d.error)$('#imsg').textContent=d.error;
    else{IMP=d.games;const nd=IMP.filter(g=>g.done).length;$('#imsg').textContent=`Tìm thấy ${IMP.length} ván`+(nd?`, trong đó ${nd} ván đã phân tích trước đó (được bỏ chọn sẵn).`:'.');$('#iall').checked=nd===0;$('#ibatch').hidden=false;
      $('#ilist').innerHTML=IMP.map((g,i)=>`<div class="panel g c" id="ig${i}"><input type="checkbox" class="ick" data-i="${i}" ${g.done?'':'checked'} aria-label="Chọn ván">
        <div><div class="t">${esc(g.white)} – ${esc(g.black)}</div><div class="m">${esc(g.result)} · ${esc(g.date)} · ${g.moves} nước <span class="st">${g.done?`· ✓ đã phân tích (${g.done.seconds}s, ${g.done.multipv} gợi ý) `:''}</span>${g.done?`<a href="#" data-id="${g.done.id}">mở</a>`:''}</div></div>
        <div class="a"><button data-view="${i}" data-tip="${g.done?'Mở kết quả đã lưu trong lịch sử':'Nạp ván vào tab Phân tích để chỉnh rồi chạy'}">Xem</button></div></div>`).join('')}
  }catch(e){$('#imsg').textContent='Lỗi: '+e.message}
  $('#iget').disabled=false;
};
$('#iall').onchange=e=>document.querySelectorAll('.ick').forEach(c=>c.checked=e.target.checked);
$('#ilist').onclick=e=>{
  const a=e.target.closest('a[data-id]');if(a){e.preventDefault();openId(a.dataset.id);return}
  const b=e.target.closest('button[data-view]');if(!b)return;
  const g=IMP[+b.dataset.view];if(g.done){openId(g.done.id);return}
  $('#pgn').value=g.pgn;window.SRC=$('#isrc').value;$('#in').open=true;$('#view').classList.remove('on');$('#bar').style.display='none';$('#msg').textContent='Đã nạp ván. Chỉnh thời gian và số nước gợi ý rồi bấm Phân tích.';tab('analyze')};
$('#irun').onclick=async()=>{
  const idx=[...document.querySelectorAll('.ick')].filter(c=>c.checked).map(c=>+c.dataset.i);if(!idx.length)return;
  $('#imsg').textContent='Đang phân tích hàng loạt ở nền. Bạn có thể đóng trang và quay lại sau.';
  idx.forEach(i=>$(`#ig${i} .st`).textContent='· chờ');
  try{
    const d=await (await post('/api/batch',{games:idx.map(i=>IMP[i].pgn),seconds:+$('#bsecs').value||3,multipv:1,source:$('#isrc').value})).json();
    if(d.error){$('#imsg').textContent=d.error;idx.forEach(i=>$(`#ig${i} .st`).textContent='');return}
    await attach('batch',idx);
  }catch(e){$('#imsg').textContent='Lỗi: '+e.message}
};

// ---- thống kê ----
async function loadStats(p){
  const r=await (await fetch('/api/stats'+(p?'?player='+encodeURIComponent(p):''))).json(),box=$('#stats');
  if(!r.player||!r.games){box.innerHTML='<p class="sub">Chưa đủ dữ liệu. Hãy phân tích vài ván (nhất là bằng "Nhập ván" và phân tích hàng loạt) rồi quay lại.</p>';return}
  const PH={open:['Khai cuộc','nước 1–12'],mid:['Trung cuộc','nước 13–35'],end:['Tàn cuộc','nước 36 trở đi']};
  const rate=x=>x.moves?(x.inacc+x.mistake+x.blunder)/x.moves*100:0;
  const worst=Object.keys(r.phases).filter(k=>r.phases[k].moves>=5).sort((a,b)=>rate(r.phases[b])-rate(r.phases[a]))[0];
  const rows=Object.entries(r.phases).map(([k,x])=>`<div class="ph" data-tip="Tỉ lệ nước đi bị đánh giá là thiếu chính xác, sai lầm hoặc sai lầm nghiêm trọng trong giai đoạn này"><div><b>${PH[k][0]}</b> <span class="m">${PH[k][1]}</span></div>
    <div class="bar2"><i style="width:${Math.min(100,rate(x)*2.5)}%"></i></div>
    <div class="m">${x.moves?rate(x).toFixed(0)+'% nước có lỗi':'chưa có dữ liệu'} · ${x.inacc} thiếu chính xác, ${x.mistake} sai lầm, ${x.blunder} nghiêm trọng (${x.moves} nước)</div></div>`).join('');
  const T=r.trend,W=T.length>1?600/(T.length-1):0,pts=T.map((t,i)=>`${i*W},${84-t.acc*.84}`).join(' ');
  box.innerHTML=`<div class="row" style="margin:0 0 14px"><label>Người chơi <select id="spl">${r.players.map(n=>`<option ${n===r.player?'selected':''}>${esc(n)}</option>`).join('')}</select></label></div>
  <div class="acc cards4"><div><span>Số ván</span><b>${r.games}</b></div><div data-tip="Thắng / Hòa / Thua"><span>Thắng / Hòa / Thua</span><b>${r.wdl.join(' / ')}</b></div>
  <div data-tip="Độ chính xác trung bình qua mọi ván"><span>Chính xác trung bình</span><b>${r.avg_acc}%</b></div>
  <div><span>Cầm Trắng / Đen</span><b>${r.acc_w??'–'} / ${r.acc_b??'–'}</b></div></div>
  ${worst?`<p class="sub" style="margin:16px 0 0">Bạn mắc nhiều lỗi nhất ở <b>${PH[worst][0].toLowerCase()}</b> (${rate(r.phases[worst]).toFixed(0)}% số nước có lỗi).</p>`:''}
  <div class="panel" style="padding:4px 16px 14px;margin-top:12px">${rows}</div>
  <div class="panel" style="padding:12px 16px;margin-top:12px" data-tip="Độ chính xác từng ván theo thứ tự thời gian phân tích"><div class="m">Độ chính xác theo từng ván</div>
  <svg viewBox="0 0 600 84" preserveAspectRatio="none" style="width:100%;height:84px;display:block"><polyline points="${pts}" fill="none" style="stroke:var(--amber)" stroke-width="2.5" vector-effect="non-scaling-stroke"/></svg></div>`;
  $('#spl').onchange=e=>loadStats(e.target.value);
}

// ---- mở lại trang khi đang có phân tích chạy nền: nối lại tiến độ ----
(async()=>{try{const j=await (await fetch('/api/job')).json();if(!j.running)return;
  if(j.kind==='single'){$('#bar').style.display='block';$('#msg').textContent='Đang phân tích (chạy nền)...';attach('single')}
  else{tab('import');$('#imsg').textContent='Đang phân tích hàng loạt ở nền...';attach('batch',null)}}catch(e){}})();