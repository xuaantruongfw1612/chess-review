"""Lịch sử ván đã phân tích (SQLite) và thống kê theo người chơi."""
import hashlib, json, os, sqlite3, time
from collections import Counter
from config import HERE

PATH = os.path.join(HERE, "history.db")


def _q(sql, args=(), commit=False):
    c = sqlite3.connect(PATH)
    c.row_factory = sqlite3.Row
    try:
        rows = c.execute(sql, args).fetchall()
        if commit:
            c.commit()
        return rows
    finally:
        c.close()


_q("""CREATE TABLE IF NOT EXISTS games(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, white TEXT, black TEXT,
result TEXT, date TEXT, source TEXT, seconds REAL, multipv INTEGER, moves INTEGER, acc_w REAL, acc_b REAL,
created REAL, data TEXT)""", commit=True)


def make_key(game):  # khóa theo thế cờ đầu + chuỗi nước đi, bỏ qua tên, bình luận
    s = game.board().fen() + " " + " ".join(m.uci() for m in game.mainline_moves())
    return hashlib.sha1(s.encode()).hexdigest()


def lookup(key, seconds, multipv):
    """Dùng lại kết quả cũ nếu nó được phân tích kỹ bằng hoặc hơn yêu cầu hiện tại."""
    r = _q("SELECT id,data,seconds,multipv FROM games WHERE key=?", (key,))
    if r and r[0]["seconds"] >= seconds and r[0]["multipv"] >= multipv:
        return r[0]["id"], json.loads(r[0]["data"])


def find(key):  # ván này đã có trong lịch sử chưa (để đánh dấu ở danh sách nhập)
    r = _q("SELECT id,seconds,multipv FROM games WHERE key=?", (key,))
    return dict(r[0]) if r else None


def save(key, res, source, seconds, multipv):
    h, S = res["headers"], res["summary"]
    _q("""INSERT INTO games(key,white,black,result,date,source,seconds,multipv,moves,acc_w,acc_b,created,data)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET source=excluded.source, seconds=excluded.seconds,
multipv=excluded.multipv, acc_w=excluded.acc_w, acc_b=excluded.acc_b, created=excluded.created, data=excluded.data""",
       (key, h.get("White", "?"), h.get("Black", "?"), h.get("Result", "*"), h.get("Date", "?"), source, seconds,
        multipv, len(res["plies"]), S["w"]["accuracy"], S["b"]["accuracy"], time.time(), json.dumps(res)), commit=True)
    return _q("SELECT id FROM games WHERE key=?", (key,))[0][0]


def list_games():
    return [dict(r) for r in _q("SELECT id,white,black,result,date,source,seconds,multipv,moves,acc_w,acc_b,created "
                                "FROM games ORDER BY created DESC LIMIT 300")]


def get(gid):
    r = _q("SELECT data FROM games WHERE id=?", (gid,))
    return dict(json.loads(r[0]["data"]), id=gid, cached=True) if r else None


def delete(gid):
    _q("DELETE FROM games WHERE id=?", (gid,), commit=True)


def phase(ply):  # nước 1-12, 13-35, 36+
    return "open" if ply <= 24 else "mid" if ply <= 70 else "end"


def stats(player=None):
    rows = _q("SELECT id,white,black,result,created,data FROM games ORDER BY created")
    cnt = Counter()
    for r in rows:
        cnt.update([r["white"], r["black"]])
    players = [n for n, _ in cnt.most_common(15) if n not in ("?", "")]
    player = player or (players[0] if players else None)
    out = {"players": players, "player": player}
    if not player:
        return out
    low, wdl, trend = player.lower(), [0, 0, 0], []
    ph = {k: {"moves": 0, "inacc": 0, "mistake": 0, "blunder": 0} for k in ("open", "mid", "end")}
    col = {"w": [], "b": []}
    for r in rows:
        side = "w" if r["white"].lower() == low else "b" if r["black"].lower() == low else None
        if not side:
            continue
        d, res = json.loads(r["data"]), r["result"]
        acc = d["summary"][side]["accuracy"]
        if res == "1/2-1/2": wdl[1] += 1
        elif res in ("1-0", "0-1"): wdl[0 if (res == "1-0") == (side == "w") else 2] += 1
        trend.append({"id": r["id"], "acc": acc}); col[side].append(acc)
        for i, p in enumerate(d["plies"]):
            if p["color"] != side:
                continue
            x = ph[phase(i + 1)]; x["moves"] += 1
            for cls, k in (("inaccuracy", "inacc"), ("mistake", "mistake"), ("blunder", "blunder")):
                if p["cls"] == cls: x[k] += 1
    avg = lambda a: round(sum(a) / len(a), 1) if a else None
    out.update(games=len(trend), wdl=wdl, avg_acc=avg([t["acc"] for t in trend]),
               acc_w=avg(col["w"]), acc_b=avg(col["b"]), trend=trend, phases=ph)
    return out