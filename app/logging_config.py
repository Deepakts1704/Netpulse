import logging
import traceback

import structlog


_configured = False
_sensitive_fields = frozenset({"password", "token", "api_key", "authorization", "secret"})


def redact_sensitive_fields(logger, method_name, event_dict):
    for key in event_dict:
        if isinstance(key, str) and key.casefold() in _sensitive_fields:
            event_dict[key] = "***"
    return event_dict


def _format_safe_exception(exc_info) -> str:
    exception_type, _, traceback_object = exc_info
    frames = traceback.walk_tb(traceback_object)
    stack = "".join(
        f'  File "{frame.f_code.co_filename}", line {line_number}, in {frame.f_code.co_name}\n'
        for frame, line_number in frames
    )
    return f"Traceback (most recent call last):\n{stack}{exception_type.__name__}"


def configure_logging() -> None:
    global _configured
    if _configured:
        return

    logger = logging.getLogger("netpulse")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.ExceptionRenderer(exception_formatter=_format_safe_exception),
            redact_sensitive_fields,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    _configured = True