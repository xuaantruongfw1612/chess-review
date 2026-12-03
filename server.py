#!/usr/bin/env python3
"""Phòng phân tích cờ vua: một file duy nhất.   Chạy:  python3 server.py
Tùy chọn (biến môi trường): THREADS=3 HASH_MB=2048 PORT=8000 HOST=127.0.0.1 STOCKFISH=/đường/dẫn
"""
import io, json, math, os, shutil, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "_deps"))
try:
    import chess, chess.engine, chess.pgn
except ImportError:  # tự cài thư viện lần đầu, không cần venv
    print("Đang cài thư viện 'chess' (chỉ lần đầu)...")
    cmd = [sys.executable, "-m", "pip", "install", "--quiet", "--target", os.path.join(HERE, "_deps"), "chess"]
    if subprocess.call(cmd) != 0:
        subprocess.call(cmd + ["--break-system-packages"])
    import importlib; importlib.invalidate_caches()
    import chess, chess.engine, chess.pgn

THREADS = int(os.environ.get("THREADS", 3))
HASH_MB = int(os.environ.get("HASH_MB", 2048))
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", 8000))
SF = next((p for p in (os.environ.get("STOCKFISH"), shutil.which("stockfish"), "/usr/games/stockfish",
                       "/usr/local/bin/stockfish") if p and os.path.exists(p)), None)
if not SF:
    sys.exit("Không thấy Stockfish. Cài bằng: sudo apt install -y stockfish")
try: os.nice(19)  # nhường CPU cho Minecraft (Stockfish con thừa hưởng mức này)
except Exception: pass

busy = threading.Lock()
win = lambda cp: 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)
acc = lambda l: max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * l) - 3.1669))
sse = lambda o: "data: " + json.dumps(o) + "\n\n"


def classify(best, loss):
    if best: return "best"
    for lim, name in ((2, "excellent"), (5, "good"), (10, "inaccuracy"), (20, "mistake")):
        if loss < lim: return name
    return "blunder"


def evaluate(engine, board, limit):
    if board.is_checkmate(): return (-10000 if board.turn else 10000), None, []
    if board.is_game_over(): return 0, None, []
    info = engine.analyse(board, limit)
    pv, b, san = info.get("pv", []), board.copy(), []
    for m in pv[:6]: san.append(b.san(m)); b.push(m)
    return info["score"].white().score(mate_score=10000), (pv[0] if pv else None), san


def analyze(data):
    game = chess.pgn.read_game(io.StringIO(data.get("pgn", "")))
    moves = list(game.mainline_moves()) if game else []
    if not moves:
        yield {"type": "error", "msg": "Không đọc được PGN hoặc ván cờ không có nước đi."}; return
    limit = chess.engine.Limit(time=max(0.1, min(float(data.get("seconds", 5)), 60)))
    if not busy.acquire(blocking=False):
        yield {"type": "error", "msg": "Server đang phân tích ván khác, thử lại sau."}; return
    engine = None
    try:
        engine = chess.engine.SimpleEngine.popen_uci(SF)
        engine.configure({"Threads": THREADS, "Hash": HASH_MB})
        boards = [game.board()]
        for m in moves:
            b = boards[-1].copy(); b.push(m); boards.append(b)
        n = len(boards)
        yield {"type": "meta", "headers": dict(game.headers), "engine": engine.id.get("name", "Stockfish"), "threads": THREADS}
        ev, bests, pvs = [], [], []
        for i, b in enumerate(boards):
            cp, best, pv = evaluate(engine, b, limit)
            ev.append(cp); bests.append(best); pvs.append(pv)
            yield {"type": "progress", "done": i + 1, "total": n}
        plies, accs = [], {True: [], False: []}
        for i, m in enumerate(moves):
            before, mover = boards[i], boards[i].turn
            s = 1 if mover else -1
            loss = max(0.0, win(s * ev[i]) - win(s * ev[i + 1]))
            cls = classify(bests[i] == m, loss)
            accs[mover].append(acc(loss))
            plies.append({"san": before.san(m), "uci": m.uci(), "fen": boards[i + 1].fen(), "color": "w" if mover else "b",
                          "cp": ev[i + 1], "cls": cls, "loss": round(loss, 1),
                          "best": before.san(bests[i]) if bests[i] else None,
                          "best_uci": bests[i].uci() if bests[i] else None, "pv": pvs[i]})
        summ = {}
        for c, k in ((True, "w"), (False, "b")):
            cs = [p["cls"] for p in plies if p["color"] == k]
            summ[k] = {"accuracy": round(sum(accs[c]) / len(accs[c]), 1) if accs[c] else 0,
                       **{x: cs.count(x) for x in ("best", "excellent", "good", "inaccuracy", "mistake", "blunder")}}
        yield {"type": "result", "start_fen": boards[0].fen(), "start_cp": ev[0], "plies": plies, "summary": summ}
    except Exception as e:
        yield {"type": "error", "msg": f"Lỗi engine: {e}"}
    finally:
        if engine:
            try: engine.quit()
            except Exception: pass
        busy.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        if self.path.split("?")[0] not in ("/", "/index.html"):
            self.send_error(404); return
        body = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        if self.path != "/api/analyze":
            self.send_error(404); return
        try: data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except Exception: data = {}
        self.send_response(200)
        for k, v in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-cache"), ("X-Accel-Buffering", "no")):
            self.send_header(k, v)
        self.end_headers()
        gen = analyze(data)
        try:
            for e in gen:
                self.wfile.write(sse(e).encode()); self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            gen.close()  # đóng tab thì dừng Stockfish ngay


PAGE = r"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Phòng phân tích cờ vua</title>
<style>
:root{color-scheme:dark;--bg:#0d131a;--panel:#141d27;--raise:#1b2735;--line:#263648;--ink:#e9eff5;--mute:#8396a8;--amber:#f4b942;
--lt:#d3dde7;--dk:#5f7b95;--hl:rgba(244,185,66,.45);
--best:#3fb985;--excellent:#4fb0cf;--good:#93aab9;--inaccuracy:#e6b43a;--mistake:#ee8a3c;--blunder:#e5504f}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(1200px 500px at 70% -10%,#17263a,transparent),var(--bg);color:var(--ink);font:15px/1.5 system-ui,"Segoe UI",sans-serif}
main{max-width:1120px;margin:0 auto;padding:26px 16px 48px}
h1{font:600 30px/1.1 "Palatino Linotype",Palatino,Georgia,serif;margin:0;letter-spacing:.2px}
.sub{color:var(--mute);margin:6px 0 20px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px}
details.panel{padding:0}summary{cursor:pointer;padding:14px 18px;font-weight:600;list-style:none}
summary::after{content:"▾";float:right;color:var(--mute)}details:not([open]) summary::after{content:"▸"}
.in{padding:0 18px 18px}
textarea{width:100%;height:130px;resize:vertical;background:var(--bg);color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:10px;font:13px ui-monospace,Consolas,monospace}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:12px}
button,input[type=number]{font:inherit;color:var(--ink);background:var(--raise);border:1px solid var(--line);border-radius:8px;padding:7px 14px}
button{cursor:pointer}button:hover{border-color:var(--amber)}
button.go{background:var(--amber);border-color:var(--amber);color:#1a1405;font-weight:700;margin-left:auto}
button:disabled{opacity:.55;cursor:wait}input[type=number]{width:74px}
:focus-visible{outline:2px solid var(--amber);outline-offset:2px}
input[type=file]{color:var(--mute);max-width:230px}
#bar{height:5px;background:var(--line);border-radius:3px;margin-top:14px;overflow:hidden;display:none}
#bar i{display:block;height:100%;width:0;background:var(--amber);transition:width .25s}
#msg{color:var(--mute);margin-top:8px;min-height:22px}
#view{display:none;margin-top:18px;grid-template-columns:minmax(0,1fr) 340px;gap:18px}#view.on{display:grid}
@media(max-width:860px){#view.on{grid-template-columns:1fr}}
.bw{display:flex;gap:10px}
#ev{width:22px;background:#1a222b;border-radius:6px;position:relative;overflow:hidden;flex:none;border:1px solid var(--line)}
#ev i{position:absolute;left:0;right:0;bottom:0;background:#eef2f6;transition:height .3s}
#ev b{position:absolute;left:0;right:0;font:700 9px/1 system-ui;text-align:center;mix-blend-mode:difference;color:#fff;writing-mode:vertical-rl;top:50%;transform:translateY(-50%) rotate(180deg);margin:auto}
.bd{position:relative;flex:1;aspect-ratio:1;border-radius:8px;overflow:hidden;box-shadow:0 10px 30px rgba(0,0,0,.45)}
#board{position:absolute;inset:0;display:grid;grid-template:repeat(8,1fr)/repeat(8,1fr);font-size:min(7.4vw,56px)}
.sq{display:flex;align-items:center;justify-content:center;position:relative;line-height:1;user-select:none}
.sq.l{background:var(--lt)}.sq.d{background:var(--dk)}
.sq.h::before{content:"";position:absolute;inset:0;background:var(--hl)}
.sq small{position:absolute;font:600 10px/1 system-ui;opacity:.7}.sq.l small{color:var(--dk)}.sq.d small{color:var(--lt)}
.sq small.r{top:3px;left:3px}.sq small.f{bottom:3px;right:3px}
.pc{position:relative;z-index:1;font-family:"Segoe UI Symbol","Noto Sans Symbols2","DejaVu Sans",sans-serif}
.pc.w{color:#fff;text-shadow:0 0 1px #000,0 0 2px #000,0 1px 2px rgba(0,0,0,.6)}.pc.k{color:#0c1218;text-shadow:0 0 1px rgba(255,255,255,.4)}
#arr{position:absolute;inset:0;pointer-events:none;z-index:3}
.card{margin-top:12px;padding:14px 18px;min-height:84px}
.tag{font-weight:700;font-size:17px}.pv{color:var(--mute);font-size:13px;margin-top:2px}
.c-best{color:var(--best)}.c-excellent{color:var(--excellent)}.c-good{color:var(--good)}.c-inaccuracy{color:var(--inaccuracy)}.c-mistake{color:var(--mistake)}.c-blunder{color:var(--blunder)}
#graph{width:100%;height:84px;display:block;margin-top:12px;cursor:pointer;border:1px solid var(--line);border-radius:10px;background:var(--panel)}
.ctl button{min-width:44px}
.acc{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.acc div{background:var(--raise);border:1px solid var(--line);border-radius:10px;padding:10px 14px}
.acc span{display:block;color:var(--mute);font-size:13px}.acc b{font:600 30px/1.1 "Palatino Linotype",Georgia,serif}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:10px}td{padding:3px 0}td+td{text-align:right;width:70px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:7px}
#moves{max-height:330px;overflow:auto;margin-top:12px;display:grid;grid-template-columns:34px 1fr 1fr;gap:2px 4px;padding:10px;align-content:start}
#moves .n{color:var(--mute);font-size:13px;padding-top:3px}
#moves button{border:0;background:transparent;padding:3px 8px;text-align:left;border-radius:6px}
#moves button:hover{background:var(--raise)}#moves button.cur{background:var(--ink);color:var(--bg)!important}
.side .panel{padding:14px}
#tip{position:fixed;z-index:50;max-width:270px;background:#080c11;color:var(--ink);border:1px solid var(--amber);padding:7px 11px;border-radius:8px;font-size:13px;line-height:1.4;pointer-events:none;opacity:0;transition:opacity .12s;box-shadow:0 8px 24px rgba(0,0,0,.5)}
[data-tip]{cursor:help}button[data-tip]{cursor:pointer}
</style></head><body><main>
<h1>Phòng phân tích cờ vua</h1>
<p class="sub" id="eng">Stockfish chạy trên server của bạn. Dán PGN rồi bấm phân tích.</p>
<details class="panel" id="in" open><summary data-tip="Bấm để thu gọn hoặc mở lại ô nhập ván cờ">Ván cờ</summary><div class="in">
<textarea id="pgn" data-tip="Dán nội dung PGN của ván cờ (tải từ Lichess hoặc Chess.com). Nếu có nhiều ván, chỉ phân tích ván đầu tiên" placeholder="1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 ..." aria-label="PGN"></textarea>
<div class="row"><input type="file" id="file" data-tip="Chọn file .pgn từ máy, nội dung sẽ tự điền vào ô bên trên" accept=".pgn,.txt" aria-label="Chọn file PGN">
<label data-tip="Thời gian Stockfish suy nghĩ cho mỗi thế cờ. Càng nhiều giây càng chính xác nhưng càng lâu. Gợi ý: 3–5 giây để xem nhanh, 10–15 giây để phân tích sâu">Giây mỗi thế cờ <input type="number" id="secs" value="5" min="0.2" max="60" step="0.5"></label>
<button class="go" id="run" data-tip="Gửi ván cờ cho Stockfish trên server để chấm điểm từng nước đi">Phân tích</button></div>
<div id="bar"><i></i></div><div id="msg"></div></div></details>

<section id="view">
<div>
<div class="bw"><div id="ev" data-tip="Thanh lợi thế: phần trắng càng cao thì Trắng càng hơn, phần tối càng cao thì Đen càng hơn. Số là điểm (đơn vị tốt), # nghĩa là sắp chiếu hết"><i></i><b></b></div>
<div class="bd" data-tip="Ô vàng là nước vừa đi. Mũi tên vàng là nước engine cho là tốt hơn (chỉ hiện khi nước đi chưa phải tốt nhất)"><div id="board" role="img" aria-label="Bàn cờ"></div>
<svg id="arr" viewBox="0 0 8 8"><defs><marker id="ah" markerWidth="3.2" markerHeight="3.2" refX="1.9" refY="1.6" orient="auto"><path d="M0,0L3.2,1.6L0,3.2z" fill="#f4b942"/></marker></defs><line id="al" stroke="#f4b942" stroke-width=".17" stroke-linecap="round" opacity=".85" marker-end="url(#ah)" style="display:none"/></svg></div></div>
<div class="panel card" id="info"></div>
<svg id="graph" data-tip="Biểu đồ lợi thế theo từng nước: vùng sáng là phần Trắng nắm giữ. Bấm vào để nhảy tới nước đó" viewBox="0 0 600 84" preserveAspectRatio="none" aria-label="Biểu đồ lợi thế"></svg>
<div class="row ctl"><button id="first" aria-label="Đầu" data-tip="Về thế cờ ban đầu (phím Home)">⏮</button><button id="prev" aria-label="Lùi" data-tip="Lùi một nước (phím ←)">◀</button><button id="next" aria-label="Tiến" data-tip="Tiến một nước (phím →)">▶</button><button id="last" aria-label="Cuối" data-tip="Tới nước cuối cùng (phím End)">⏭</button><button id="flip" data-tip="Quay bàn cờ để xem từ phía quân Đen">Lật bàn</button></div>
</div>
<div class="side"><div class="panel"><div class="acc" id="acc"></div><table id="sum"></table></div><div class="panel" id="moves"></div></div>
</section></main><div id="tip" role="tooltip"></div>
<script>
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
    const res=await fetch('/api/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pgn,seconds:+$('#secs').value||5})});
    const rd=res.body.getReader(),dec=new TextDecoder();let buf='';
    for(;;){const {done,value}=await rd.read();if(done)break;buf+=dec.decode(value,{stream:true});
      let k;while((k=buf.indexOf('\n\n'))>=0){const ev=JSON.parse(buf.slice(buf.indexOf('data: ')+6,k));buf=buf.slice(k+2);handle(ev)}}
  }catch(e){$('#msg').textContent='Lỗi kết nối: '+e.message}
  $('#run').disabled=false;
};
function handle(ev){
  if(ev.type==='error'){$('#msg').textContent=ev.msg;$('#bar').style.display='none'}
  else if(ev.type==='meta'){const h=ev.headers;$('#eng').textContent=`${h.White||'Trắng'} – ${h.Black||'Đen'}  ·  ${ev.engine}  ·  ${ev.threads} luồng`;$('#msg').textContent='Đang phân tích...'}
  else if(ev.type==='progress'){$('#bar i').style.width=(100*ev.done/ev.total)+'%';$('#msg').textContent=`Đã xong ${ev.done}/${ev.total} thế cờ`}
  else if(ev.type==='result'){R=ev;$('#bar').style.display='none';$('#msg').textContent='';$('#in').open=false;$('#view').classList.add('on');build();go(0)}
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
  $('#graph').innerHTML=`<rect width="600" height="84" fill="#10171f"/><polygon points="0,84 ${pts.map((v,i)=>`${i*W},${84-v*.84}`).join(' ')} 600,84" fill="#dfe7ee" opacity=".92"/><line x1="0" x2="600" y1="42" y2="42" stroke="#f4b942" stroke-dasharray="4" opacity=".6"/><line id="gx" y1="0" y2="84" stroke="#f4b942" stroke-width="2"/>`;
}
function go(i){cur=Math.max(0,Math.min(R.plies.length,i));render()}
function xy(n){let x='abcdefgh'.indexOf(n[0]),y=8-n[1];if(flip){x=7-x;y=7-y}return[x+.5,y+.5]}
function render(){
  const p=cur?R.plies[cur-1]:null,fen=p?p.fen:R.start_fen;
  const last=p?[p.uci.slice(0,2),p.uci.slice(2,4)]:[],grid=[];
  fen.split(' ')[0].split('/').forEach((r,y)=>{let x=0;for(const c of r){if(/\d/.test(c))x+=+c;else grid[y*8+x++]=c}});
  let out='';
  for(let k=0;k<64;k++){
    const i=flip?63-k:k,y=i>>3,x=i&7,nm='abcdefgh'[x]+(8-y),c=grid[i],cl=['sq',(x+y)%2?'d':'l'];if(last.includes(nm))cl.push('h');
    out+=`<div class="${cl.join(' ')}">${k%8===0?`<small class="r">${8-y}</small>`:''}${k>55?`<small class="f">${nm[0]}</small>`:''}${c?`<span class="pc ${c===c.toUpperCase()?'w':'k'}">${G[c.toUpperCase()]}</span>`:''}</div>`}
  $('#board').innerHTML=out;
  const al=$('#al');
  if(p&&p.cls!=='best'&&p.best_uci){const[a,b]=xy(p.best_uci.slice(0,2)),[c,d]=xy(p.best_uci.slice(2,4));al.setAttribute('x1',a);al.setAttribute('y1',b);al.setAttribute('x2',c);al.setAttribute('y2',d);al.style.display=''}else al.style.display='none';
  const cp=p?p.cp:R.start_cp;$('#ev i').style.height=pct(cp)+'%';$('#ev b').textContent=fmt(cp);
  $('#info').innerHTML=p?`<span class="tag c-${p.cls}">${Math.ceil(cur/2)}${p.color==='w'?'.':'...'} ${p.san}${MK[p.cls]} · ${NM[p.cls]}</span> <span style="color:var(--mute)">(${fmt(cp)}${p.loss>0?`, mất ${p.loss}% xác suất thắng`:''})</span>`+
    (p.cls!=='best'&&p.best?`<div>Engine chọn: <b style="color:var(--amber)">${p.best}</b> <span class="pv">(mũi tên vàng)</span></div><div class="pv">${p.pv.join(' ')}</div>`:'<div class="pv">Trùng với nước engine chọn.</div>'):'<span class="tag">Thế cờ ban đầu</span><div class="pv">Dùng phím ← → hoặc bấm vào biểu đồ để xem từng nước.</div>';
  const gx=cur*600/R.plies.length;$('#gx').setAttribute('x1',gx);$('#gx').setAttribute('x2',gx);
  document.querySelectorAll('#moves button').forEach(b=>b.classList.toggle('cur',+b.dataset.i===cur));
  const c=document.querySelector('#moves .cur');if(c)c.scrollIntoView({block:'nearest'});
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
</script></body></html>
"""

if __name__ == "__main__":
    print(f"Stockfish: {SF} | Threads: {THREADS} | Hash: {HASH_MB} MB | http://{HOST}:{PORT}")
    try:
        ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng.")