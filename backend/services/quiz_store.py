"""Thread-safe JSON persistence for user-scoped quizzes under data/quizzes/{user_id}/."""

import json
from pathlib import Path
import re
import threading
from typing import Optional

from backend.config import get_settings
from backend.models.quiz_schemas import QuizRecord

_QUIZ_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def validate_quiz_id(quiz_id: str) -> str:
    value = (quiz_id or "").strip()
    if not _QUIZ_ID_RE.match(value):
        raise ValueError("Invalid quiz ID format.")
    return value


class QuizStore:
    """Persists quizzes partitioned strictly by user_id."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self._data_dir = data_dir or get_settings().resolved_data_dir
        self._quizzes_dir = self._data_dir / "quizzes"
        self._quizzes_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _user_file(self, user_id: str) -> Path:
        safe_uid = re.sub(r"[^A-Za-z0-9_-]", "_", user_id)
        user_dir = self._quizzes_dir / safe_uid
        user_dir.mkdir(parents=True, exist_ok=True)
        return user_dir / "quizzes.json"

    def _read_user_quizzes(self, user_id: str) -> dict[str, dict]:
        path = self._user_file(user_id)
        if not path.exists():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (json.JSONDecodeError, OSError):
            return {}

    def _write_user_quizzes(self, user_id: str, data: dict[str, dict]) -> None:
        path = self._user_file(user_id)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        tmp.replace(path)

    def save_quiz(self, quiz: QuizRecord) -> QuizRecord:
        with self._lock:
            data = self._read_user_quizzes(quiz.user_id)
            data[quiz.quiz_id] = quiz.model_dump(mode="json")
            self._write_user_quizzes(quiz.user_id, data)
            return quiz

    def get_quiz(self, user_id: str, quiz_id: str) -> Optional[QuizRecord]:
        valid_id = validate_quiz_id(quiz_id)
        with self._lock:
            data = self._read_user_quizzes(user_id)
            raw = data.get(valid_id)
            if not raw:
                return None
            return QuizRecord.model_validate(raw)

    def list_quizzes(
        self, user_id: str, document_id: Optional[str] = None
    ) -> list[QuizRecord]:
        with self._lock:
            data = self._read_user_quizzes(user_id)
            records = [QuizRecord.model_validate(item) for item in data.values()]
            if document_id:
                records = [r for r in records if r.document_id == document_id]
            records.sort(key=lambda r: r.created_at, reverse=True)
            return records


_quiz_store_lock = threading.Lock()
_quiz_store: Optional[QuizStore] = None
_quiz_store_dir: Optional[Path] = None


def get_quiz_store() -> QuizStore:
    """Return singleton QuizStore synchronized with current settings."""
    global _quiz_store, _quiz_store_dir
    data_dir = get_settings().resolved_data_dir
    with _quiz_store_lock:
        if _quiz_store is None or _quiz_store_dir != data_dir:
            _quiz_store = QuizStore(data_dir=data_dir)
            _quiz_store_dir = data_dir
        return _quiz_store
