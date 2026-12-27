"""One synchronous UTF-8 file sink for the GUI and its task coordinators."""

from datetime import datetime
from threading import RLock

from loguru import logger

from BasicSystem.paths import data_path

_lock = RLock()
_path = None
_sink = None


def start_session():
    global _path, _sink
    with _lock:
        if _path is None:
            path = data_path("logs") / f"app_{datetime.now():%Y%m%d_%H%M%S_%f}.log"
            path.parent.mkdir(exist_ok=True)
            _sink = logger.add(
                path,
                filter=lambda record: record["extra"].get("ivw", False),
                format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {extra[tags]} | {message}",
                diagnose=False,
                backtrace=False,
                encoding="utf8",
                enqueue=False,
            )
            _path = path
        return _path


def close_session():
    global _path, _sink
    with _lock:
        if _sink is not None:
            logger.remove(_sink)
            _path = _sink = None


def session_log():
    return start_session()


def get_logger(tags="main"):
    return SessionLogger(tags)


def _field(value):
    return str(value)[:3000].replace("\r", "\\r").replace("\n", "\\n").replace("|", "｜")


class SessionLogger:
    def __init__(self, tags):
        self.tags = tags

    def __getattr__(self, level):
        if level not in ("debug", "info", "warning", "error", "critical", "success"):
            raise AttributeError(level)

        def log(message, tags=None, **extra):
            logger.bind(ivw=True, tags=_field(tags or self.tags)).log(level.upper(), "{}", _field(message))

        return log
