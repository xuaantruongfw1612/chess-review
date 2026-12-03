const $=s=>document.querySelector(s),G={K:'♚',Q:'♛',R:'♜',B:'♝',N:'♞',P:'♟'};
const NM={best:'Nước tốt nhất',excellent:'Rất tốt',good:'Tốt',inaccuracy:'Thiếu chính xác',mistake:'Sai lầm',blunder:'Sai lầm nghiêm trọng'};
const MK={best:'',excellent:'',good:'',inaccuracy:'?!',mistake:'?',blunder:'??'};
const TIP={best:'Trùng với nước engine chọn',excellent:'Gần như tốt bằng nước tốt nhất (mất dưới 2% xác suất thắng)',good:'Nước ổn, mất 2–5% xác suất thắng',inaccuracy:'Nước kém chính xác, mất 5–10% xác suất thắng (?!)',mistake:'Sai lầm, mất 10–20% xác suất thắng (?)',blunder:'Sai lầm nghiêm trọng, mất trên 20% xác suất thắng (??)'};
const mt=p=>NM[p.cls]+(p.loss>0?' · mất '+p.loss+'% xác suất thắng':'')+(p.cls!=='best'&&p.best?' · engine chọn '+p.best:'');
let R=null,cur=0,flip=false;
$('#file').onchange=e=>{const f=e.target.files[0];if(f)f.text().then(t=>$('#pgn').value=t)};
$('#run').onclick=async()=>{
  const pgn=$('#pgn').value.trim();if(!pgn){$('#msg').textContent='Hãy dán PGN trước.';return}
  $('#run').disabled=true;$('#bar').style.display='block';$('#bar i').style.width='0';$('#msg').textContent='Đang khởi động engine...';
  $('#view').classList.remove('on');R=null;
  try{
    const d=await (await post('/api/analyze',{pgn,seconds:+$('#secs').value||5,multipv:+$('#mpv').value||3,source:window.SRC||'manual'})).json();
    if(d.error){$('#msg').textContent=d.error;$('#bar').style.display='none';$('#run').disabled=false;return}
    await attach('single');
  }catch(e){$('#msg').textContent='Lỗi kết nối: '+e.message;$('#run').disabled=false}
};
function handle(ev){
  if(ev.type==='error'){$('#msg').textContent=ev.msg;$('#bar').style.display='none'}
  else if(ev.type==='meta'){const h=ev.headers;$('#eng').textContent=`${h.White||'Trắng'} – ${h.Black||'Đen'}  ·  ${ev.engine}  ·  ${ev.threads} luồng`;$('#msg').textContent='Đang phân tích...'}
  else if(ev.type==='progress'){$('#bar i').style.width=(100*ev.done/ev.total)+'%';$('#msg').textContent=`Đã xong ${ev.done}/${ev.total} thế cờ`}
  else if(ev.type==='result'){openResult(ev)}
  else if(ev.type==='cancelled'){$('#msg').textContent='Đã hủy phân tích.';$('#bar').style.display='none'}
}
const pct=cp=>50+50*(2/(1+Math.exp(-0.00368208*cp))-1);
const fmt=cp=>Math.abs(cp)>=9000?'#':(cp>0?'+':'')+(cp/100).toFixed(1);
function build(){
  const S=R.summary,rows=['best','excellent','good','inaccuracy','mistake','blunder'];
  $('#acc').innerHTML=`<div data-tip="Độ chính xác của Trắng (0–100%): càng cao thì các nước càng gần lựa chọn của engine"><span>Trắng</span><b>${S.w.accuracy}%</b></div><div data-tip="Độ chính xác của Đen (0–100%): càng cao thì các nước càng gần lựa chọn của engine"><span>Đen</span><b>${S.b.accuracy}%</b></div>`;
  $('#sum').innerHTML=rows.map(r=>`<tr data-tip="${TIP[r]}. Số liệu: Trắng / Đen"><td><span class="dot" style="background:var(--${r})"></span>${NM[r]}</td><td>${S.w[r]} / ${S.b[r]}</td></tr>`).join('');
  let h='';R.plies.forEach((p,i)=>{if(i%2===0)h+=`<span class="n">${i/2+1}.</span>`;h+=`<button data-i="${i+1}" data-tip="${mt(p)}" class="c-${p.cls}">${p.san}${MK[p.cls]}</button>`});
  $('#moves').innerHTML=h;$('#moves').onclick=e=>{const b=e.target.closest('button');if(b)go(+b.dataset.i)};
  const pts=[R.start_cp,...R.plies.map(p=>p.cp)].map(pct),W=600/Math.max(1,pts.length-1);
  $('#graph').innerHTML=`<rect width="600" height="84" fill="#10171f"/><polygon points="0,84 ${pts.map((v,i)=>`${i*W},${84-v*.84}`).join(' ')} 600,84" fill="#dfe7ee" opacity=".92"/><line x1="0" x2="600" y1="42" y2="42" style="stroke:var(--amber)" stroke-dasharray="4" opacity=".6"/><line id="gx" y1="0" y2="84" style="stroke:var(--amber)" stroke-width="2"/>`;
}
function openResult(ev){R=ev;flip=false;const h=ev.headers||{};
  $('#eng').textContent=`${h.White||'Trắng'} – ${h.Black||'Đen'}  ·  ${ev.engine||'Stockfish'}`+(ev.cached?'  ·  lấy từ lịch sử':'');
  $('#bar').style.display='none';$('#msg').textContent=ev.cached?'Kết quả có sẵn trong lịch sử, không phải chạy lại.':'';
  $('#in').open=false;$('#view').classList.add('on');build();go(0)}
function go(i){cur=Math.max(0,Math.min(R.plies.length,i));render()}
function xy(n){let x='abcdefgh'.indexOf(n[0]),y=8-n[1];if(flip){x=7-x;y=7-y}return[x+.5,y+.5]}
function render(){
  const p=cur?R.plies[cur-1]:null,fen=p?p.fen:R.start_fen;
  const last=p?[p.uci.slice(0,2),p.uci.slice(2,4)]:[],grid=[];
  fen.split(' ')[0].split('/').forEach((r,y)=>{let x=0;for(const c of r){if(/\d/.test(c))x+=+c;else grid[y*8+x++]=c}});
  let out='';
  for(let k=0;k<64;k++){
    const i=flip?63-k:k,y=i>>3,x=i&7,nm='abcdefgh'[x]+(8-y),c=grid[i],cl=['sq',(x+y)%2?'d':'l'];if(last.includes(nm))cl.push('h');
    out+=`<div class="${cl.join(' ')}">${k%8===0?`<small class="r">${8-y}</small>`:''}${k>55?`<small class="f">${nm[0]}</small>`:''}${c?`<span class="pc ${(c===c.toUpperCase()?'w':'b')+c.toUpperCase()}"></span>`:''}</div>`}
  $('#board').innerHTML=out;
  const al=$('#al');
  if(p&&p.cls!=='best'&&p.best_uci){const[a,b]=xy(p.best_uci.slice(0,2)),[c,d]=xy(p.best_uci.slice(2,4));al.setAttribute('x1',a);al.setAttribute('y1',b);al.setAttribute('x2',c);al.setAttribute('y2',d);al.style.display=''}else al.style.display='none';
  const cp=p?p.cp:R.start_cp;$('#ev i').style.height=pct(cp)+'%';$('#ev b').textContent=fmt(cp);
  $('#info').innerHTML=p?`<span class="tag c-${p.cls}">${Math.ceil(cur/2)}${p.color==='w'?'.':'...'} ${p.san}${MK[p.cls]} · ${NM[p.cls]}</span> <span style="color:var(--mute)">(${fmt(cp)}${p.loss>0?`, mất ${p.loss}% xác suất thắng`:''})</span>`+
    (p.cls!=='best'&&p.best?`<div>Engine chọn: <b style="color:var(--amber)">${p.best}</b> <span class="pv">(mũi tên vàng)</span></div><div class="pv">${p.pv.join(' ')}</div>`:'<div class="pv">Trùng với nước engine chọn.</div>'):'<span class="tag">Thế cờ ban đầu</span><div class="pv">Dùng phím ← → hoặc bấm vào biểu đồ để xem từng nước.</div>';
  const cd=(R.cands||[])[cur]||[];
  $('#cands').style.display=cd.length?'':'none';
  $('#cands').innerHTML='<div class="ch">Nước gợi ý tại thế cờ này</div>'+cd.map(c=>`<div class="cd" data-tip="${c.pv.join(' ')}"><b>${c.san}</b><span>${fmt(c.cp)}</span><span class="pv">${c.pv.slice(1).join(' ')}</span></div>`).join('');
  const gx=cur*600/R.plies.length;$('#gx').setAttribute('x1',gx);$('#gx').setAttribute('x2',gx);
  live();
  document.querySelectorAll('#moves button').forEach(b=>b.classList.toggle('cur',+b.dataset.i===cur));
  const c=document.querySelector('#moves .cur'),m=$('#moves');if(c){const t=c.offsetTop,h=c.offsetHeight;if(t<m.scrollTop+4)m.scrollTop=Math.max(0,t-4);else if(t+h>m.scrollTop+m.clientHeight)m.scrollTop=t+h-m.clientHeight+4}
}
const accOf=l=>Math.max(0,Math.min(100,103.1668*Math.exp(-0.04354*l)-3.1669));
function live(){  // bảng thống kê tính đến nước đang xem
  const K=['best','excellent','good','inaccuracy','mistake','blunder'],A={w:[],b:[]},C={w:{},b:{}};
  K.forEach(k=>{C.w[k]=0;C.b[k]=0});
  R.plies.slice(0,cur).forEach(p=>{A[p.color].push(accOf(p.loss));C[p.color][p.cls]++});
  const done=cur>=R.plies.length,S=R.summary;
  const ac=k=>done?S[k].accuracy+'%':A[k].length?(Math.round(A[k].reduce((x,y)=>x+y)/A[k].length*10)/10)+'%':'–';
  const n=(k,r)=>done?S[k][r]:C[k][r];
  $('#live').innerHTML=`<div class="m" style="margin-bottom:8px">Tính đến nước đang xem (${cur}/${R.plies.length})</div>
  <div class="acc"><div data-tip="Độ chính xác của Trắng tính đến nước đang xem"><span>Trắng</span><b>${ac('w')}</b></div><div data-tip="Độ chính xác của Đen tính đến nước đang xem"><span>Đen</span><b>${ac('b')}</b></div></div>
  <table>${K.map(r=>`<tr data-tip="${TIP[r]}. Số liệu: Trắng / Đen"><td><span class="dot" style="background:var(--${r})"></span>${NM[r]}</td><td>${n('w',r)} / ${n('b',r)}</td></tr>`).join('')}</table>`;
}
const tip=$('#tip');
function place(x,y){const w=tip.offsetWidth,h=tip.offsetHeight;if(x+w>innerWidth-8)x-=w+28;if(y+h>innerHeight-8)y-=h+32;tip.style.left=Math.max(8,x)+'px';tip.style.top=Math.max(8,y)+'px'}
function showTip(t,x,y){tip.textContent=t.dataset.tip;tip.style.opacity=1;place(x,y)}
document.addEventListener('mouseover',e=>{const t=e.target.closest('[data-tip]');t?showTip(t,e.clientX+14,e.clientY+16):tip.style.opacity=0});
document.addEventListener('mousemove',e=>{if(tip.style.opacity==='1')place(e.clientX+14,e.clientY+16)});
document.addEventListener('mouseout',e=>{if(!e.relatedTarget)tip.style.opacity=0});
document.addEventListener('focusin',e=>{const t=e.target.closest('[data-tip]');if(t){const r=t.getBoundingClientRect();showTip(t,r.left,r.bottom+8)}});
document.addEventListener('focusout',()=>tip.style.opacity=0);
$('#first').onclick=()=>go(0);$('#prev').onclick=()=>go(cur-1);$('#next').onclick=()=>go(cur+1);$('#last').onclick=()=>go(1e9);
$('#flip').onclick=()=>{flip=!flip;render()};
$('#graph').onclick=e=>{const r=e.currentTarget.getBoundingClientRect();go(Math.round((e.clientX-r.left)/r.width*R.plies.length))};
addEventListener('keydown',e=>{if(!R||e.target.matches('textarea,input'))return;
  ({ArrowLeft:()=>go(cur-1),ArrowRight:()=>go(cur+1),Home:()=>go(0),End:()=>go(1e9)})[e.key]?.()});