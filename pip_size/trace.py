"""curl-style ``-v`` trace: ``* info`` lines, ``> request`` and ``< response`` lines on stderr.

Library code logs with the plain ``logging`` API and never configures handlers. A record picks its
curl prefix explicitly through ``extra=SENT`` or ``extra=RECEIVED``; everything else is ``*``.
Only the command line calls :func:`enable`.
"""

from __future__ import annotations

import logging
import sys

LOGGER_NAME = "pip_size"

SENT     = {"trace_prefix": ">"}      # log.debug("GET %s", url, extra=SENT)
RECEIVED = {"trace_prefix": "<"}      # log.debug("%d %s", status, reason, extra=RECEIVED)


class CurlFormatter(logging.Formatter):
    """``* message`` by default, ``> `` / ``< `` for requests and responses, ``Warning:`` for warnings."""

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if record.levelno >= logging.WARNING:
            return f"Warning: {message}"
        return f"{getattr(record, 'trace_prefix', '*')} {message}"


def enable(level: int) -> logging.Handler:
    """Send pip-size's own log records to stderr in curl style (and nowhere else)."""
    logger = logging.getLogger(LOGGER_NAME)
    for old in [h for h in logger.handlers if isinstance(h.formatter, CurlFormatter)]:
        logger.removeHandler(old)          # calling enable() twice must not duplicate every line
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(CurlFormatter())
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return handler
