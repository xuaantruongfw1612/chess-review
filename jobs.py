"""Chạy phân tích ở nền: đóng trang web không làm dừng, có thể nối lại và hủy."""
import threading, uuid
from analysis import Ctl, analyze, analyze_batch

_lock = threading.Lock()
CURRENT = None  # chỉ giữ công việc mới nhất


class Job:
    def __init__(self, kind):
        self.id, self.kind = uuid.uuid4().hex[:8], kind
        self.events, self.done = [], False
        self.ctl, self.cond = Ctl(), threading.Condition()

    def run(self, gen):
        try:
            for ev in gen:
                with self.cond:
                    self.events.append(ev)
                    self.cond.notify_all()
        except Exception as e:
            with self.cond:
                self.events.append({"type": "error", "msg": f"Lỗi: {e}"})
        finally:
            with self.cond:
                self.done = True
                self.cond.notify_all()


def start(kind, data):
    global CURRENT
    with _lock:
        if CURRENT and not CURRENT.done:
            raise RuntimeError("Đang có một phân tích chạy nền. Hãy chờ hoặc bấm Hủy phân tích.")
        job = CURRENT = Job(kind)
        gen = (analyze if kind == "single" else analyze_batch)(data, job.ctl)
    threading.Thread(target=job.run, args=(gen,), daemon=True).start()
    return job


def current():
    return CURRENT


def cancel():
    j = CURRENT
    if j and not j.done:
        j.ctl.stop()
        return True
    return False


def follow(job, i=0):
    """Phát lại mọi sự kiện từ vị trí i rồi tiếp tục theo dõi đến khi công việc kết thúc."""
    if job is None:
        return
    while True:
        with job.cond:
            if i >= len(job.events) and not job.done:
                job.cond.wait(15)
            chunk, finished = job.events[i:], job.done
        if chunk:
            i += len(chunk)
            yield from chunk
        elif finished:
            return
        else:
            yield {"type": "ping"}  # giữ kết nối, tránh bị proxy cắt