"""Phần phân tích: chạy Stockfish (MultiPV), chấm điểm từng nước, phân loại, lưu cache."""
import io, math, os, signal, threading
from config import HASH_MB, STOCKFISH, THREADS
import chess, chess.engine, chess.pgn
import db

busy = threading.Lock()  # mỗi lúc chỉ một ván, để dồn hết luồng CPU cho ván đó


class Ctl:
    """Điều khiển một lượt phân tích từ luồng khác (dùng để hủy)."""
    def __init__(self):
        self.cancel = threading.Event()
        self.engine = None

    def stop(self):
        self.cancel.set()
        e = self.engine
        if not e:
            return
        try:  # giết tiến trình Stockfish để dừng ngay, kể cả khi đang nghĩ dở
            os.kill(e.transport.get_pid(), getattr(signal, "SIGKILL", signal.SIGTERM))
        except Exception:
            try: e.close()
            except Exception: pass


def win(cp):  # centipawn -> % xác suất thắng (công thức Lichess)
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def accuracy(loss):
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * loss) - 3.1669))


def classify(is_best, loss):
    if is_best:
        return "best"
    for limit, name in ((2, "excellent"), (5, "good"), (10, "inaccuracy"), (20, "mistake")):
        if loss < limit:
            return name
    return "blunder"


def evaluate(engine, board, limit, multipv):
    """Trả về (điểm theo phía Trắng, các nước gợi ý tốt nhất)."""
    if board.is_checkmate():
        return (-10000 if board.turn else 10000), []
    if board.is_game_over():
        return 0, []
    lines = []
    for info in engine.analyse(board, limit, multipv=multipv):
        pv = info.get("pv", [])
        if not pv:
            continue
        b, san = board.copy(), []
        for m in pv[:6]:
            san.append(b.san(m)); b.push(m)
        lines.append({"uci": pv[0].uci(), "san": san[0], "pv": san,
                      "cp": info["score"].white().score(mate_score=10000)})
    return (lines[0]["cp"] if lines else 0), lines


def analyze(data, ctl=None):
    """Generator phát sự kiện: meta, progress, result, error, cancelled."""
    ctl = ctl or Ctl()
    game = chess.pgn.read_game(io.StringIO(data.get("pgn", "")))
    moves = list(game.mainline_moves()) if game else []
    if not moves:
        yield {"type": "error", "msg": "Không đọc được PGN hoặc ván cờ không có nước đi."}
        return
    seconds = max(0.1, min(float(data.get("seconds", 5)), 60))
    multipv = max(1, min(int(data.get("multipv", 3)), 5))
    source = str(data.get("source") or "manual")[:20]
    key = db.make_key(game)
    hit = db.lookup(key, seconds, multipv)
    if hit:  # đã phân tích kỹ bằng hoặc hơn: lấy từ lịch sử
        yield {"type": "result", **hit[1], "id": hit[0], "cached": True}
        return
    if not busy.acquire(blocking=False):
        yield {"type": "error", "msg": "Server đang phân tích ván khác, thử lại sau."}
        return
    engine = None
    try:
        engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH)
        ctl.engine = engine
        engine.configure({"Threads": THREADS, "Hash": HASH_MB})
        if ctl.cancel.is_set():
            yield {"type": "cancelled"}
            return
        boards = [game.board()]
        for m in moves:
            b = boards[-1].copy(); b.push(m); boards.append(b)
        name = engine.id.get("name", "Stockfish")
        yield {"type": "meta", "headers": dict(game.headers), "engine": name, "threads": THREADS}

        limit, ev, cands = chess.engine.Limit(time=seconds), [], []
        for i, b in enumerate(boards):
            if ctl.cancel.is_set():
                yield {"type": "cancelled"}
                return
            cp, lines = evaluate(engine, b, limit, multipv)
            ev.append(cp); cands.append(lines)
            yield {"type": "progress", "done": i + 1, "total": len(boards)}

        plies, accs = [], {True: [], False: []}
        for i, m in enumerate(moves):
            before, mover = boards[i], boards[i].turn
            sign = 1 if mover else -1
            loss = max(0.0, win(sign * ev[i]) - win(sign * ev[i + 1]))
            top = cands[i][0] if cands[i] else None
            cls = classify(bool(top) and top["uci"] == m.uci(), loss)
            accs[mover].append(accuracy(loss))
            plies.append({"san": before.san(m), "uci": m.uci(), "fen": boards[i + 1].fen(),
                          "color": "w" if mover else "b", "cp": ev[i + 1], "cls": cls, "loss": round(loss, 1),
                          "best": top["san"] if top else None, "best_uci": top["uci"] if top else None,
                          "pv": top["pv"] if top else []})
        summary = {}
        for color, k in ((True, "w"), (False, "b")):
            cs = [p["cls"] for p in plies if p["color"] == k]
            summary[k] = {"accuracy": round(sum(accs[color]) / len(accs[color]), 1) if accs[color] else 0,
                          **{x: cs.count(x) for x in ("best", "excellent", "good", "inaccuracy", "mistake", "blunder")}}
        res = {"headers": dict(game.headers), "engine": name, "start_fen": boards[0].fen(), "start_cp": ev[0],
               "plies": plies, "summary": summary, "cands": cands}
        yield {"type": "result", **res, "id": db.save(key, res, source, seconds, multipv), "cached": False}
    except Exception as e:
        yield {"type": "cancelled"} if ctl.cancel.is_set() else {"type": "error", "msg": f"Lỗi engine: {e}"}
    finally:
        ctl.engine = None
        if engine:
            try: engine.quit()
            except Exception: pass
        busy.release()


def analyze_batch(data, ctl=None):
    """Phân tích lần lượt nhiều ván, chỉ gửi tóm tắt từng ván (kết quả đầy đủ nằm trong lịch sử)."""
    ctl = ctl or Ctl()
    games = list(data.get("games", []))[:50]
    yield {"type": "batch", "total": len(games)}
    for i, pgn in enumerate(games):
        if ctl.cancel.is_set():
            break
        for ev in analyze({**data, "pgn": pgn}, ctl):
            t = ev["type"]
            if t == "progress":
                yield {"type": "b_progress", "i": i, "done": ev["done"], "total": ev["total"]}
            elif t == "result":
                yield {"type": "b_done", "i": i, "id": ev["id"], "cached": ev["cached"], "summary": ev["summary"]}
            elif t == "error":
                yield {"type": "b_error", "i": i, "msg": ev["msg"]}
    yield {"type": "cancelled"} if ctl.cancel.is_set() else {"type": "batch_end"}