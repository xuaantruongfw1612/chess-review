"""Nhập ván từ Lichess và Chess.com qua API công khai (không cần tài khoản hay khóa)."""
import io, json, re, urllib.error, urllib.parse, urllib.request
import config  # noqa: F401  (thiết lập thư viện)
import chess.pgn
import db

UA = {"User-Agent": "chess-analyzer/1.0 (personal use)"}
STD = ("Standard", "From Position")


def _get(url, accept=None):
    req = urllib.request.Request(url, headers={**UA, **({"Accept": accept} if accept else {})})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise ValueError("Không tìm thấy tài khoản hoặc ván cờ." if e.code == 404 else f"Trang web trả về lỗi {e.code}.")
    except Exception as e:
        raise ValueError(f"Không kết nối được: {e}")


def _parse(text):
    games, f = [], io.StringIO(text)
    while (g := chess.pgn.read_game(f)) is not None:
        if g.headers.get("Variant", "Standard") in STD and list(g.mainline_moves()):
            h = g.headers
            games.append({"key": db.make_key(g), "pgn": g.accept(chess.pgn.StringExporter(headers=True, variations=False, comments=False)),
                          "white": h.get("White", "?"), "black": h.get("Black", "?"), "result": h.get("Result", "*"),
                          "date": h.get("Date", "?"), "moves": len(list(g.mainline_moves()))})
    return games


def fetch(source, query, count=10):
    count = max(1, min(int(count), 50))
    query = query.strip()
    if source == "lichess":
        m = re.search(r"lichess\.org/(?:game/export/)?([A-Za-z0-9]{8})", query)
        if m:
            url = f"https://lichess.org/game/export/{m.group(1)}?clocks=false&evals=false&opening=false"
        else:
            user = urllib.parse.quote(query.rsplit("/", 1)[-1])
            url = f"https://lichess.org/api/games/user/{user}?max={count}&clocks=false&evals=false&opening=false"
        games = _parse(_get(url, "application/x-chess-pgn"))
    elif source == "chesscom":
        m = re.search(r"chess\.com/member/([\w-]+)", query)
        user = (m.group(1) if m else query).lower()
        if not re.fullmatch(r"[\w-]+", user):
            raise ValueError("Với Chess.com hãy nhập tên tài khoản (không phải link ván).")
        archives = json.loads(_get(f"https://api.chess.com/pub/player/{user}/games/archives"))["archives"]
        games = []
        for url in reversed(archives):  # tháng mới nhất trước
            for g in reversed(json.loads(_get(url)).get("games", [])):
                if g.get("pgn"):
                    games += _parse(g["pgn"])
                if len(games) >= count:
                    break
            if len(games) >= count:
                break
    else:
        raise ValueError("Nguồn không hợp lệ.")
    if not games:
        raise ValueError("Không có ván cờ vua tiêu chuẩn nào.")
    games = games[:count]
    for g in games:  # đánh dấu ván đã phân tích trước đó
        g["done"] = db.find(g.pop("key"))
    return games