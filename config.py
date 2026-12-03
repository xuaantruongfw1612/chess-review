"""Cấu hình, tự cài thư viện và tìm Stockfish. Import file này TRƯỚC khi import chess."""
import importlib, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "_deps"))
try:
    import chess  # noqa: F401
except ImportError:  # tự cài lần đầu, không cần venv
    print("Đang cài thư viện 'chess' (chỉ lần đầu)...")
    cmd = [sys.executable, "-m", "pip", "install", "--quiet", "--target", os.path.join(HERE, "_deps"), "chess"]
    if subprocess.call(cmd) != 0:
        subprocess.call(cmd + ["--break-system-packages"])
    importlib.invalidate_caches()

THREADS = int(os.environ.get("THREADS", 3))
HASH_MB = int(os.environ.get("HASH_MB", 2048))
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", 8000))
STATIC = os.path.join(HERE, "static")

STOCKFISH = next((p for p in (os.environ.get("STOCKFISH"), shutil.which("stockfish"),
                              "/usr/games/stockfish", "/usr/local/bin/stockfish") if p and os.path.exists(p)), None)
if not STOCKFISH:
    sys.exit("Không thấy Stockfish. Cài bằng: sudo apt install -y stockfish")

try:
    os.nice(19)  # nhường CPU cho Minecraft; tiến trình Stockfish con thừa hưởng mức này
except Exception:
    pass
