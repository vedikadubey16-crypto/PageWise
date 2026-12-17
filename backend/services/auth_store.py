"""Secure authentication, scrypt password hashing, OTP verification, and activity store."""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import threading
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from backend.config import get_settings
from backend.database.repositories import SupabaseAuthRepository
from backend.database.supabase_client import resolve_supabase_repository
from backend.models.auth_schemas import ActivityEntry, UserPublic

_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_MAX_OTP_ATTEMPTS = 5
_MAX_RESENDS_PER_HOUR = 5


class AuthError(Exception):
    """Domain error raised by AuthStore with an HTTP-friendly status code."""

    def __init__(self, message: str, status_code: int = 400, retry_after: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after


class _UserRecord(BaseModel):
    user_id: str
    full_name: str
    email: str
    password_hash: str
    is_verified: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_login_at: Optional[datetime] = None

    def to_public(self) -> UserPublic:
        return UserPublic(
            user_id=self.user_id,
            full_name=self.full_name,
            email=self.email,
            is_verified=self.is_verified,
            created_at=self.created_at,
            last_login_at=self.last_login_at,
        )


class _OTPRecord(BaseModel):
    email: str
    purpose: str
    otp_hash: str
    expires_at: datetime
    attempts: int = 0
    resend_timestamps: list[datetime] = Field(default_factory=list)
    last_sent_at: datetime


def normalize_and_validate_email(email: str) -> str:
    cleaned = (email or "").strip().lower()
    if not cleaned or len(cleaned) > 254 or not _EMAIL_RE.match(cleaned):
        raise AuthError("Please enter a valid email address.", status_code=400)
    return cleaned


def hash_password(password: str) -> str:
    """Hash a plaintext password using memory-hard scrypt and a random 16-byte salt."""
    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters long.", status_code=400)
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
    )
    return (
        f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(derived).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored scrypt hash using constant-time comparison."""
    try:
        scheme, n_str, r_str, p_str, salt_b64, digest_b64 = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(digest_b64.encode("ascii"))
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_str),
            r=int(r_str),
            p=int(p_str),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


class AuthStore:
    """Thread-safe store for users, hashed OTPs, tokens, and activity (Supabase + local fallback)."""

    def __init__(
        self,
        data_dir: Optional[Path] = None,
        supabase_repo: Optional[Any] = None,
    ) -> None:
        self._data_dir = data_dir or get_settings().resolved_data_dir
        self._auth_dir = self._data_dir / "auth"
        self._activity_dir = self._auth_dir / "activity"
        self._auth_dir.mkdir(parents=True, exist_ok=True)
        self._activity_dir.mkdir(parents=True, exist_ok=True)
        self._users_path = self._auth_dir / "users.json"
        self._otps_path = self._auth_dir / "otps.json"
        self._secret_path = self._auth_dir / ".secret"
        self._supabase_repo = supabase_repo
        self._lock = threading.RLock()

    def _repo(self) -> Optional[Any]:
        return resolve_supabase_repository(self._supabase_repo, SupabaseAuthRepository)

    def _get_signing_key(self) -> bytes:
        configured = (get_settings().auth_secret_key or "").strip()
        if configured and configured != "replace_with_a_long_random_secret_in_production":
            return configured.encode("utf-8")
        with self._lock:
            if self._secret_path.exists():
                val = self._secret_path.read_text(encoding="utf-8").strip()
                if val:
                    return val.encode("utf-8")
            generated = secrets.token_urlsafe(48)
            self._secret_path.write_text(generated, encoding="utf-8")
            return generated.encode("utf-8")

    def _read_json(self, path: Path) -> dict:
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            return {}

    def _write_json(self, path: Path, payload: dict) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        tmp.replace(path)

    def _load_user_by_email(self, email: str) -> Optional[_UserRecord]:
        repo = self._repo()
        if repo is not None:
            raw = repo.get_user_by_email(email)
            return _UserRecord.model_validate(raw) if raw else None
        users = self._read_json(self._users_path)
        raw = users.get(email)
        return _UserRecord.model_validate(raw) if raw else None

    def _save_user(self, record: _UserRecord) -> None:
        repo = self._repo()
        if repo is not None:
            repo.upsert_user(record.model_dump(mode="json"))
            return
        users = self._read_json(self._users_path)
        users[record.email] = record.model_dump(mode="json")
        self._write_json(self._users_path, users)

    def _load_otp(self, email: str, purpose: str) -> Optional[_OTPRecord]:
        repo = self._repo()
        if repo is not None:
            raw = repo.get_otp(email, purpose)
            return _OTPRecord.model_validate(raw) if raw else None
        otps = self._read_json(self._otps_path)
        raw = otps.get(f"{email}:{purpose}")
        return _OTPRecord.model_validate(raw) if raw else None

    def _save_otp(self, record: _OTPRecord) -> None:
        repo = self._repo()
        if repo is not None:
            repo.upsert_otp(record.model_dump(mode="json"))
            return
        otps = self._read_json(self._otps_path)
        otps[f"{record.email}:{record.purpose}"] = record.model_dump(mode="json")
        self._write_json(self._otps_path, otps)

    def _delete_otp(self, email: str, purpose: str) -> None:
        repo = self._repo()
        if repo is not None:
            repo.delete_otp(email, purpose)
            return
        otps = self._read_json(self._otps_path)
        otps.pop(f"{email}:{purpose}", None)
        self._write_json(self._otps_path, otps)

    def _hash_otp(self, email: str, purpose: str, otp: str) -> str:
        key = self._get_signing_key()
        message = f"{email}:{purpose}:{otp}".encode("utf-8")
        return hmac.new(key, message, hashlib.sha256).hexdigest()

    def create_session_token(self, user_id: str, remember_me: bool = False) -> tuple[str, int]:
        ttl_seconds = 14 * 24 * 3600 if remember_me else 24 * 3600
        exp = int(datetime.now(timezone.utc).timestamp()) + ttl_seconds
        payload = {"uid": user_id, "exp": exp, "jti": secrets.token_hex(8)}
        encoded_payload = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        sig = hmac.new(
            self._get_signing_key(), encoded_payload.encode("ascii"), hashlib.sha256
        ).digest()
        return f"{encoded_payload}.{_b64url_encode(sig)}", ttl_seconds

    def verify_session_token(self, token: str) -> Optional[UserPublic]:
        if not token or "." not in token:
            return None
        try:
            encoded_payload, encoded_sig = token.split(".", 1)
            expected_sig = hmac.new(
                self._get_signing_key(), encoded_payload.encode("ascii"), hashlib.sha256
            ).digest()
            actual_sig = _b64url_decode(encoded_sig)
            if not hmac.compare_digest(expected_sig, actual_sig):
                return None
            payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
            if int(payload.get("exp", 0)) < int(datetime.now(timezone.utc).timestamp()):
                return None
            user_id = str(payload.get("uid") or "")
            if not user_id:
                return None
        except Exception:
            return None

        user = self.get_user_by_id(user_id)
        if not user or not user.is_verified:
            return None
        return user

    def get_user_by_id(self, user_id: str) -> Optional[UserPublic]:
        repo = self._repo()
        if repo is not None:
            raw = repo.get_user_by_id(user_id)
            return _UserRecord.model_validate(raw).to_public() if raw else None
        with self._lock:
            users = self._read_json(self._users_path)
            for raw in users.values():
                if raw.get("user_id") == user_id:
                    return _UserRecord.model_validate(raw).to_public()
            return None

    def register_user(
        self, full_name: str, email: str, password: str, confirm_password: str
    ) -> tuple[UserPublic, str]:
        clean_name = " ".join((full_name or "").split())
        if len(clean_name) < 2:
            raise AuthError("Full name must be at least 2 characters.", status_code=400)
        clean_email = normalize_and_validate_email(email)
        if password != confirm_password:
            raise AuthError("Passwords do not match.", status_code=400)
        pw_hash = hash_password(password)

        with self._lock:
            existing = self._load_user_by_email(clean_email)
            if existing and existing.is_verified:
                raise AuthError(
                    "An account with this email already exists. Please sign in.",
                    status_code=409,
                )

            user_id = existing.user_id if existing else uuid4().hex[:16]
            record = _UserRecord(
                user_id=user_id,
                full_name=clean_name,
                email=clean_email,
                password_hash=pw_hash,
                is_verified=False,
            )
            self._save_user(record)
            otp_code = self._issue_otp_locked(clean_email, purpose="register", enforce_cooldown=False)
            return record.to_public(), otp_code

    def _issue_otp_locked(
        self, email: str, purpose: str, enforce_cooldown: bool = True
    ) -> str:
        settings = get_settings()
        now = datetime.now(timezone.utc)
        existing = self._load_otp(email, purpose)

        resend_history: list[datetime] = []
        if existing:
            if enforce_cooldown:
                elapsed = (now - existing.last_sent_at).total_seconds()
                if elapsed < settings.otp_resend_cooldown_seconds:
                    remaining = max(1, int(settings.otp_resend_cooldown_seconds - elapsed))
                    raise AuthError(
                        f"Please wait {remaining}s before requesting another code.",
                        status_code=429,
                        retry_after=remaining,
                    )
            one_hour_ago = now - timedelta(hours=1)
            resend_history = [ts for ts in existing.resend_timestamps if ts > one_hour_ago]
            if enforce_cooldown and len(resend_history) >= _MAX_RESENDS_PER_HOUR:
                raise AuthError(
                    "Maximum resend limit reached for this hour. Please try again later.",
                    status_code=429,
                    retry_after=300,
                )

        otp_code = f"{secrets.randbelow(1_000_000):06d}"
        resend_history.append(now)
        otp_record = _OTPRecord(
            email=email,
            purpose=purpose,
            otp_hash=self._hash_otp(email, purpose, otp_code),
            expires_at=now + timedelta(minutes=settings.otp_expiry_minutes),
            attempts=0,
            resend_timestamps=resend_history,
            last_sent_at=now,
        )
        self._save_otp(otp_record)
        return otp_code

    def issue_resend_otp(self, email: str, purpose: str = "register") -> str:
        clean_email = normalize_and_validate_email(email)
        with self._lock:
            user = self._load_user_by_email(clean_email)
            if not user:
                raise AuthError("No account found for that email address.", status_code=404)
            if purpose == "register" and user.is_verified:
                raise AuthError("This email is already verified. Please sign in.", status_code=400)
            return self._issue_otp_locked(clean_email, purpose=purpose, enforce_cooldown=True)

    def verify_registration_otp(self, email: str, otp_code: str) -> UserPublic:
        clean_email = normalize_and_validate_email(email)
        now = datetime.now(timezone.utc)
        with self._lock:
            otp_record = self._load_otp(clean_email, "register")
            if not otp_record:
                raise AuthError(
                    "No active verification code found. Please request a new OTP.",
                    status_code=400,
                )

            if now > otp_record.expires_at:
                self._delete_otp(clean_email, "register")
                raise AuthError(
                    "This verification code has expired. Please click Resend OTP.",
                    status_code=400,
                )

            if otp_record.attempts >= _MAX_OTP_ATTEMPTS:
                self._delete_otp(clean_email, "register")
                raise AuthError(
                    "Too many invalid attempts. Please request a new verification code.",
                    status_code=429,
                )

            expected_hash = self._hash_otp(clean_email, "register", otp_code.strip())
            if not hmac.compare_digest(expected_hash, otp_record.otp_hash):
                otp_record.attempts += 1
                remaining = _MAX_OTP_ATTEMPTS - otp_record.attempts
                if remaining <= 0:
                    self._delete_otp(clean_email, "register")
                else:
                    self._save_otp(otp_record)
                raise AuthError(
                    f"Invalid verification code. {max(0, remaining)} attempt(s) remaining.",
                    status_code=400,
                )

            user_record = self._load_user_by_email(clean_email)
            if not user_record:
                raise AuthError("Account not found.", status_code=404)

            user_record.is_verified = True
            user_record.last_login_at = now
            self._save_user(user_record)
            self._delete_otp(clean_email, "register")
            return user_record.to_public()

    def authenticate_user(self, email: str, password: str) -> tuple[Optional[UserPublic], Optional[str]]:
        """Authenticate email+password. Returns (UserPublic, None) or (None, fresh_otp) if unverified."""
        clean_email = normalize_and_validate_email(email)
        now = datetime.now(timezone.utc)
        with self._lock:
            user_record = self._load_user_by_email(clean_email)
            if not user_record or not verify_password(password, user_record.password_hash):
                raise AuthError("Invalid email or password.", status_code=401)

            if not user_record.is_verified:
                otp_code = self._issue_otp_locked(clean_email, purpose="register", enforce_cooldown=False)
                return None, otp_code

            user_record.last_login_at = now
            self._save_user(user_record)
            return user_record.to_public(), None

    def request_password_reset(self, email: str) -> Optional[str]:
        clean_email = normalize_and_validate_email(email)
        with self._lock:
            if not self._load_user_by_email(clean_email):
                return None
            return self._issue_otp_locked(clean_email, purpose="reset", enforce_cooldown=False)

    def reset_password_with_otp(
        self, email: str, otp_code: str, new_password: str, confirm_password: str
    ) -> UserPublic:
        clean_email = normalize_and_validate_email(email)
        if new_password != confirm_password:
            raise AuthError("Passwords do not match.", status_code=400)
        new_hash = hash_password(new_password)
        now = datetime.now(timezone.utc)

        with self._lock:
            otp_record = self._load_otp(clean_email, "reset")
            if not otp_record:
                raise AuthError("No active password reset code found.", status_code=400)
            if now > otp_record.expires_at:
                self._delete_otp(clean_email, "reset")
                raise AuthError("Reset code has expired. Please request a new one.", status_code=400)
            expected_hash = self._hash_otp(clean_email, "reset", otp_code.strip())
            if not hmac.compare_digest(expected_hash, otp_record.otp_hash):
                otp_record.attempts += 1
                if otp_record.attempts >= _MAX_OTP_ATTEMPTS:
                    self._delete_otp(clean_email, "reset")
                else:
                    self._save_otp(otp_record)
                raise AuthError("Invalid reset code.", status_code=400)

            user_record = self._load_user_by_email(clean_email)
            if not user_record:
                raise AuthError("Account not found.", status_code=404)
            user_record.password_hash = new_hash
            user_record.is_verified = True
            self._save_user(user_record)
            self._delete_otp(clean_email, "reset")
            return user_record.to_public()

    def record_activity(
        self,
        user_id: str,
        document_id: str,
        document_name: str,
        activity_type: str,
        detail: str = "",
        activity_id: Optional[str] = None,
    ) -> ActivityEntry:
        resolved_id = (activity_id or "").strip() or uuid4().hex[:12]
        entry = ActivityEntry(
            activity_id=resolved_id,
            document_id=document_id,
            document_name=document_name,
            activity_type=activity_type,
            detail=detail,
        )
        repo = self._repo()
        if repo is not None:
            return repo.insert_activity(user_id, entry)
        with self._lock:
            path = self._activity_dir / f"{user_id}.json"
            data = self._read_json(path)
            items = data.get("items", [])
            items.insert(0, entry.model_dump(mode="json"))
            data["items"] = items[:100]
            self._write_json(path, data)
        return entry

    def list_activities(self, user_id: str, limit: int = 20) -> list[ActivityEntry]:
        repo = self._repo()
        if repo is not None:
            return repo.list_activities(user_id, limit=limit)
        with self._lock:
            path = self._activity_dir / f"{user_id}.json"
            data = self._read_json(path)
            items = data.get("items", [])[:limit]
            return [ActivityEntry.model_validate(item) for item in items]


_auth_store_lock = threading.Lock()
_auth_store: Optional[AuthStore] = None
_auth_store_dir: Optional[Path] = None


def get_auth_store() -> AuthStore:
    """Return singleton AuthStore synchronized with current settings."""
    global _auth_store, _auth_store_dir
    data_dir = get_settings().resolved_data_dir
    with _auth_store_lock:
        if _auth_store is None or _auth_store_dir != data_dir:
            _auth_store = AuthStore(data_dir=data_dir)
            _auth_store_dir = data_dir
        return _auth_store
