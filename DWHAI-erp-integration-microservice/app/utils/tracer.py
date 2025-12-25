# app/utils/tracer.py
import contextvars
import functools
import importlib
import inspect
import json
import logging
import os
import pkgutil
import sys
from enum import Enum
from types import ModuleType
from typing import Callable

# --- Config paths ---
os.makedirs("logs", exist_ok=True)
LOG_FILE = os.path.join("logs", "trace_log.txt")
LOG_JSON_FILE = os.path.join("logs", "trace_log.json")

# ContextVar để quản lý độ sâu call stack (safe cho async)
_call_depth = contextvars.ContextVar("_call_depth", default=0)


# --- Enum cho trace_mode ---
class TraceMode(str, Enum):
    NAME_ONLY = "name_only"
    DETAILED = "detailed"


# --- Custom JSON formatter ---
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log_obj = {
            "time": self.formatTime(record, "%Y-%m-%d %H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "funcName": record.funcName,
            "line": record.lineno,
        }
        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_obj, ensure_ascii=False)


# --- Custom Logger subclass ---
class TraceLogger(logging.Logger):
    def __init__(self, name: str, level=logging.DEBUG):
        super().__init__(name, level)
        self.trace_mode: TraceMode = TraceMode.DETAILED

    def set_trace_mode(self, mode: TraceMode):
        if not isinstance(mode, TraceMode):
            raise ValueError("trace_mode must be a TraceMode enum value")
        self.trace_mode = mode


# đăng ký Logger subclass
logging.setLoggerClass(TraceLogger)


def _setup_trace_logger(
    clear_file: bool = False, log_format: str = "text"
) -> TraceLogger:
    """Setup trace logger with console + file (text/json/both)."""
    logger: TraceLogger = logging.getLogger("trace")  # type: ignore
    logger.setLevel(logging.DEBUG)

    if not logger.handlers:  # chỉ setup 1 lần
        # console handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.DEBUG)
        console_fmt = logging.Formatter(
            "%(asctime)s - %(levelname)s - %(message)s", "%Y-%m-%d %H:%M:%S"
        )
        console_handler.setFormatter(console_fmt)
        logger.addHandler(console_handler)

        # file handler(s)
        mode = "w" if clear_file else "a"

        if log_format in ("text", "both"):
            file_handler_text = logging.FileHandler(
                LOG_FILE, mode=mode, encoding="utf-8"
            )
            file_handler_text.setLevel(logging.DEBUG)
            file_handler_text.setFormatter(console_fmt)
            logger.addHandler(file_handler_text)

        if log_format in ("json", "both"):
            file_handler_json = logging.FileHandler(
                LOG_JSON_FILE, mode=mode, encoding="utf-8"
            )
            file_handler_json.setLevel(logging.DEBUG)
            file_handler_json.setFormatter(JsonFormatter())
            logger.addHandler(file_handler_json)

        logger.propagate = False

    return logger


# global logger instance
trace_logger: TraceLogger = _setup_trace_logger(log_format="both")


# --- Helpers ---
def _make_indent(depth: int) -> str:
    return "│   " * max(depth - 1, 0) + "├── " if depth > 0 else "├── "


def _is_wrapped(obj: Callable) -> bool:
    return getattr(obj, "__trace_wrapped__", False)


def _mark_wrapped(obj: Callable):
    try:
        setattr(obj, "__trace_wrapped__", True)
    except Exception:
        pass


# --- Decorator ---
def trace_call(func: Callable):
    """Decorator để trace function/method sync/async."""

    if _is_wrapped(func):
        return func

    if inspect.iscoroutinefunction(func):

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            depth = _call_depth.get()
            _call_depth.set(depth + 1)
            indent = _make_indent(depth + 1)

            if trace_logger.trace_mode == TraceMode.NAME_ONLY:
                trace_logger.debug(f"{indent}[ASYNC CALL] {func.__qualname__}")
            else:
                trace_logger.debug(
                    f"{indent}[ASYNC CALL] {func.__qualname__} args={args}, kwargs={kwargs}"
                )

            try:
                res = await func(*args, **kwargs)
                if trace_logger.trace_mode == TraceMode.NAME_ONLY:
                    trace_logger.debug(f"{indent}[ASYNC RETURN] {func.__qualname__}")
                else:
                    trace_logger.debug(
                        f"{indent}[ASYNC RETURN] {func.__qualname__} -> {res}"
                    )
                return res
            except Exception as e:
                trace_logger.exception(
                    f"{indent}💥 [ASYNC ERROR] {func.__qualname__}: {e}"
                )
                raise
            finally:
                _call_depth.set(depth)

        _mark_wrapped(async_wrapper)
        return async_wrapper

    else:

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            depth = _call_depth.get()
            _call_depth.set(depth + 1)
            indent = _make_indent(depth + 1)

            if trace_logger.trace_mode == TraceMode.NAME_ONLY:
                trace_logger.debug(f"{indent}[CALL] {func.__qualname__}")
            else:
                trace_logger.debug(
                    f"{indent}[CALL] {func.__qualname__} args={args}, kwargs={kwargs}"
                )

            try:
                res = func(*args, **kwargs)
                if trace_logger.trace_mode == TraceMode.NAME_ONLY:
                    trace_logger.debug(f"{indent}[RETURN] {func.__qualname__}")
                else:
                    trace_logger.debug(f"{indent}[RETURN] {func.__qualname__} -> {res}")
                return res
            except Exception as e:
                trace_logger.exception(f"{indent}💥 [ERROR] {func.__qualname__}: {e}")
                raise
            finally:
                _call_depth.set(depth)

        _mark_wrapped(sync_wrapper)
        return sync_wrapper


# --- Class & Module tracing ---
def trace_class(cls: type) -> type:
    for name, member in list(vars(cls).items()):
        if name.startswith("__"):
            continue
        if (
            inspect.isfunction(member)
            or inspect.ismethod(member)
            or inspect.iscoroutinefunction(member)
        ):
            if not _is_wrapped(member):
                setattr(cls, name, trace_call(member))
    trace_logger.debug(f"Traced class: {cls.__module__}.{cls.__name__}")
    return cls


def trace_module(module: ModuleType):
    try:
        for name, func in inspect.getmembers(module, inspect.isfunction):
            if getattr(func, "__module__", None) == module.__name__:
                if not _is_wrapped(func):
                    setattr(module, name, trace_call(func))
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if getattr(cls, "__module__", None) == module.__name__:
                trace_class(cls)
    except Exception:
        trace_logger.exception(f"Error tracing module {module.__name__}")


def enable_tracing_for_package(package_name: str, reload_modules: bool = False):
    try:
        pkg = importlib.import_module(package_name)
    except Exception as e:
        trace_logger.exception(f"Cannot import package {package_name}: {e}")
        return

    traced_modules = set()

    if hasattr(pkg, "__path__"):
        for _, modname, _ in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
            try:
                mod = importlib.import_module(modname)
                if reload_modules:
                    try:
                        importlib.reload(mod)
                    except Exception:
                        trace_logger.debug(f"Failed reload {modname}")
                trace_module(mod)
                traced_modules.add(modname)
            except Exception:
                trace_logger.exception(f"Failed to import/trace module {modname}")

    for modname, mod in list(sys.modules.items()):
        if modname.startswith(package_name) and isinstance(mod, ModuleType):
            if reload_modules:
                try:
                    importlib.reload(mod)
                except Exception:
                    pass
            trace_module(mod)
            traced_modules.add(modname)

    trace_logger.info(
        f"✅ Tracing enabled for package: {package_name} (modules traced: {len(traced_modules)})"
    )
    return traced_modules
