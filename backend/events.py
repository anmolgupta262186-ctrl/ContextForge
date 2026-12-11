"""Operational events with an allowlist of fields and no request data."""

import json
import logging

logger = logging.getLogger("uvicorn.error")


def event(level, name, **fields):
    logger.log(level, json.dumps({"event": name, **fields}))
