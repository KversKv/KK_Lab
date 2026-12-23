"""进程级 logging 环形缓冲 Handler（供 LogContextProvider 读取最近运行日志）。

设计：
  - 线程安全（threading.Lock），各业务线程的 logger 都会写入；
  - 固定容量（collections.deque(maxlen)），自动丢弃最旧记录，零额外内存增长；
  - 在 setup_logging() 之后挂到 root logger 即可统一捕获所有 get_logger(__name__) 输出；
  - 只读消费：recent(n) 返回最近 n 行已格式化文本快照，不持有可变对象。
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

_DEFAULT_CAPACITY = 2000
_FORMAT = "[%(asctime)s] [%(name)s] [%(levelname)s] %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"


class LogRingHandler(logging.Handler):
    """线程安全的环形缓冲日志 Handler。"""

    def __init__(self, capacity: int = _DEFAULT_CAPACITY, level: int = logging.DEBUG):
        super().__init__(level=level)
        self._lock = threading.Lock()
        self._buffer: deque[tuple[float, int, str]] = deque(maxlen=capacity)
        self.setFormatter(logging.Formatter(_FORMAT, datefmt=_DATEFMT))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
        except Exception:
            self.handleError(record)
            return
        ts = float(getattr(record, "created", 0.0) or time.time())
        levelno = int(getattr(record, "levelno", logging.INFO))
        with self._lock:
            self._buffer.append((ts, levelno, line))

    def recent(self, lines: int = 300) -> list[str]:
        if lines <= 0:
            return []
        with self._lock:
            entries = (
                list(self._buffer)
                if lines >= len(self._buffer)
                else list(self._buffer)[-lines:]
            )
        return [line for _ts, _lvl, line in entries]

    def recent_errors(
        self,
        *,
        within_seconds: float = 60.0,
        limit: int = 3,
        now: float | None = None,
    ) -> list[str]:
        """返回最近 within_seconds 秒内的 ERROR/CRITICAL 日志行（最多 limit 条）。"""
        if limit <= 0:
            return []
        cutoff = (time.time() if now is None else float(now)) - max(0.0, float(within_seconds))
        with self._lock:
            matched = [
                line
                for ts, levelno, line in self._buffer
                if levelno >= logging.ERROR and ts >= cutoff
            ]
        return matched[-limit:]

    def clear(self) -> None:
        with self._lock:
            self._buffer.clear()


_handler: LogRingHandler | None = None
_install_lock = threading.Lock()


def install_log_ring(capacity: int = _DEFAULT_CAPACITY) -> LogRingHandler:
    """把环形 Handler 挂到 root logger（幂等，重复调用返回同一实例）。"""
    global _handler
    with _install_lock:
        if _handler is None:
            _handler = LogRingHandler(capacity=capacity)
            logging.getLogger().addHandler(_handler)
        return _handler


def get_log_ring() -> LogRingHandler | None:
    return _handler
