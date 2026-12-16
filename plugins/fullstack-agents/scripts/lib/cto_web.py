"""Dashboard bridge. Only accept board actions, never arbitrary commands or local file paths."""
import threading

import cto_board as board
import cto_consult

_lock = threading.Lock()
_running = None
_error = None


def state():
    with _lock:
        return dict(board.snapshot(), consulting=_running, failure=_error)


def _review(key, mode, context):
    global _running, _error
    error = None
    try:
        cto_consult.review(key, mode, context)
    except Exception:
        error = f"{key} consultation failed. Check both CLI logins and whether the question is still open."
    finally:
        with _lock:
            _running, _error = None, error


def post(body):
    global _running, _error
    if not isinstance(body, dict):
        raise ValueError("Expected object")
    action = body.get("action")
    if action == "ask":
        return board.record("question", request=body.get("request"), question=body.get("question"))
    key = board.require_text(body.get("decision"), 40)
    with _lock:
        if _running == key:
            raise ValueError("Consultation running")
        if action == "answer":
            return board.record("answer", decision=key, answer=body.get("answer"))
        mode = body.get("mode")
        context = body.get("context") or ""
        item = board.get_card(board.log.read(board.root())["events"], key)
        if action != "consult" or mode not in cto_consult.MODES or item["answer"] or _running:
            raise ValueError("Invalid action or busy")
        if context:
            board.require_text(context)
        worker = threading.Thread(target=_review, args=(key, mode, context), daemon=True)
        worker.start()
        _running, _error = key, None
        return {"ok": True}
