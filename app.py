"""Chess analyzer: Flask + Stockfish + python-chess.

Run:  python app.py
Env:  STOCKFISH=/path/to/stockfish  THREADS=4  HASH_MB=1024  HOST=127.0.0.1  PORT=5000
"""
import io, json, math, os, shutil, threading
import chess, chess.engine, chess.pgn
from flask import Flask, Response, request, send_from_directory

SF = os.environ.get("STOCKFISH") or shutil.which("stockfish") or "/usr/games/stockfish"
THREADS = int(os.environ.get("THREADS", os.cpu_count() or 1))
HASH_MB = int(os.environ.get("HASH_MB", 1024))
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", 5000))

app = Flask(__name__, static_folder="static")
busy = threading.Lock()  # one analysis at a time, so all cores go to one game


def win(cp):  # centipawns -> win % (Lichess formula)
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def accuracy(loss):
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * loss) - 3.1669))


def classify(played_is_best, loss):
    if played_is_best: return "best"
    if loss < 2: return "excellent"
    if loss < 5: return "good"
    if loss < 10: return "inaccuracy"
    if loss < 20: return "mistake"
    return "blunder"


def sse(obj):
    return f"data: {json.dumps(obj)}\n\n"


def eval_position(engine, board, limit):
    """Return (cp from White's view, best move or None, pv list of SAN)."""
    if board.is_checkmate():
        return (-10000 if board.turn == chess.WHITE else 10000), None, []
    if board.is_game_over():
        return 0, None, []
    info = engine.analyse(board, limit)
    cp = info["score"].white().score(mate_score=10000)
    pv = info.get("pv", [])
    b, san = board.copy(), []
    for m in pv[:6]:
        san.append(b.san(m)); b.push(m)
    return cp, (pv[0] if pv else None), san


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/analyze", methods=["POST"])
def analyze():
    data = request.get_json(force=True)
    game = chess.pgn.read_game(io.StringIO(data.get("pgn", "")))
    if game is None or not list(game.mainline_moves()):
        return Response(sse({"type": "error", "msg": "Không đọc được PGN hoặc ván cờ không có nước đi."}),
                        mimetype="text/event-stream")
    secs = max(0.1, min(float(data.get("seconds", 3)), 60))
    limit = chess.engine.Limit(time=secs)

    def run():
        if not busy.acquire(blocking=False):
            yield sse({"type": "error", "msg": "Server đang phân tích ván khác, thử lại sau."})
            return
        engine = None
        try:
            try:
                engine = chess.engine.SimpleEngine.popen_uci(SF)
            except Exception as e:
                yield sse({"type": "error", "msg": f"Không mở được Stockfish ({SF}): {e}"})
                return
            engine.configure({"Threads": THREADS, "Hash": HASH_MB})
            moves = list(game.mainline_moves())
            boards = [game.board()]
            for m in moves:
                b = boards[-1].copy(); b.push(m); boards.append(b)
            n = len(boards)
            yield sse({"type": "meta", "total": n, "headers": dict(game.headers),
                       "engine": engine.id.get("name", "Stockfish"), "threads": THREADS})
            evals, bests, pvs = [], [], []
            for i, b in enumerate(boards):
                cp, best, pv = eval_position(engine, b, limit)
                evals.append(cp); bests.append(best); pvs.append(pv)
                yield sse({"type": "progress", "done": i + 1, "total": n})

            plies, losses = [], {chess.WHITE: [], chess.BLACK: []}
            for i, m in enumerate(moves):
                before, after = boards[i], boards[i + 1]
                mover = before.turn
                sign = 1 if mover == chess.WHITE else -1
                loss = max(0.0, win(sign * evals[i]) - win(sign * evals[i + 1]))
                is_best = bests[i] == m
                cls = classify(is_best, loss)
                losses[mover].append(accuracy(loss))
                plies.append({
                    "san": before.san(m), "uci": m.uci(), "fen": after.fen(), "color": "w" if mover else "b",
                    "cp": evals[i + 1], "cls": cls, "loss": round(loss, 1),
                    "best": before.san(bests[i]) if bests[i] else None,
                    "best_uci": bests[i].uci() if bests[i] else None,
                    "pv": pvs[i],
                })
            summary = {}
            for c, k in ((chess.WHITE, "w"), (chess.BLACK, "b")):
                cs = [p["cls"] for p in plies if p["color"] == k]
                summary[k] = {
                    "accuracy": round(sum(losses[c]) / len(losses[c]), 1) if losses[c] else 0,
                    **{x: cs.count(x) for x in ("best", "excellent", "good", "inaccuracy", "mistake", "blunder")},
                }
            yield sse({"type": "result", "start_fen": boards[0].fen(), "start_cp": evals[0],
                       "plies": plies, "summary": summary})
        finally:
            if engine: engine.quit()
            busy.release()

    return Response(run(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    print(f"Stockfish: {SF} | Threads: {THREADS} | Hash: {HASH_MB} MB")
    app.run(host=HOST, port=PORT, threaded=True)