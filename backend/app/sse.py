"""Server-sent events for long operations, so the UI can drive its blur + LatticeLoader overlay.

Event types (one JSON object per `data:` line):
  {"type":"progress","step":"requirements","label":"Reading job description","pct":20}
  {"type":"notice","message":"AI is busy — showing keyword match"}
  {"type":"result", ...payload}
  {"type":"error","status":503,"message":"..."}
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

log = logging.getLogger("vfj.sse")


def progress(step: str, label: str, pct: int) -> dict:
    return {"type": "progress", "step": step, "label": label, "pct": pct}


def stream(events: Iterator[dict]) -> StreamingResponse:
    def gen():
        try:
            for ev in events:
                yield f"data: {json.dumps(ev, default=str)}\n\n"
        except HTTPException as e:
            yield f"data: {json.dumps({'type': 'error', 'status': e.status_code, 'message': e.detail})}\n\n"
        except Exception:
            log.exception("stream failed")
            yield 'data: {"type":"error","status":500,"message":"Something went wrong. Please try again."}\n\n'

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
