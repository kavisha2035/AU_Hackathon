"""Authentication for the API.

SECURE (default, fail closed): a caller proves who they are with a password (POST /auth/login) and then presents the
returned bearer token. The role is taken from the SERVER-SIDE user record, never from anything the client sends; the
X-User / X-Role headers are ignored. If no users are configured nobody can log in and every protected endpoint
answers 401.

DEV-INSECURE (explicit opt-in: IPO_AUTH_MODE=dev-insecure): the legacy X-User / X-Role headers are trusted so tests and
local demos work without users. Anyone who can reach the server can claim any role, including approver. Never use it
where the service is reachable by others; the server logs a warning and marks every response with X-Auth-Mode.

Scope of this prototype: static users file, PBKDF2 password hashes, in-memory sessions (lost on restart), per-username
login throttling. It is not SSO and has no MFA, password reset or per-case access lists; replace with the bank's identity
provider before real use.

Users file (IPO_USERS_FILE, default config/users.yaml, not committed):
    users:
      - {username: alice, role: reviewer, password_hash: "pbkdf2_sha256$..."}
Create a hash with:  python -m app.auth hash"""
from __future__ import annotations
import base64, hashlib, hmac, os, secrets, sys, threading, time
from pathlib import Path
import yaml
from app.core.models import Role

ITERATIONS = 310_000
SESSION_TTL_S = 8 * 3600
MAX_FAILURES, FAILURE_WINDOW_S = 5, 300


class AuthError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail); self.status, self.detail = status, detail


def mode() -> str:
    m = os.environ.get("IPO_AUTH_MODE", "secure").strip().lower()
    return "dev-insecure" if m == "dev-insecure" else "secure"      # anything unrecognised fails closed


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, it, salt, h = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(salt), int(it))
        return hmac.compare_digest(calc, base64.b64decode(h))
    except Exception:                                               # noqa: BLE001  malformed record: never authenticates
        return False


_DUMMY = hash_password("not-a-real-password", 1000)                  # equalises timing for unknown usernames


def users_file() -> Path:
    return Path(os.environ.get("IPO_USERS_FILE", "config/users.yaml"))


def load_users() -> dict[str, dict]:
    p = users_file()
    if not p.exists():
        return {}
    out = {}
    for u in (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("users", []):
        try:
            out[str(u["username"])] = {"role": Role(u["role"]), "password_hash": str(u["password_hash"])}
        except (KeyError, ValueError):
            continue                                                 # a malformed entry is skipped, never granted a role
    return out


class SessionStore:
    def __init__(self):
        self._s: dict[str, tuple[str, Role, float]] = {}; self._fail: dict[str, list[float]] = {}; self._lock = threading.Lock()

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def login(self, username: str, password: str) -> tuple[str, str, Role]:
        now = time.time(); users = load_users()
        if not users:
            raise AuthError(503, "authentication is not configured on this server (no users file); contact the administrator")
        with self._lock:
            recent = [t for t in self._fail.get(username, []) if now - t < FAILURE_WINDOW_S]
            if len(recent) >= MAX_FAILURES:
                raise AuthError(429, "too many failed attempts; try again later")
        rec = users.get(username)
        ok = verify_password(password, rec["password_hash"] if rec else _DUMMY) and rec is not None
        if not ok:
            with self._lock:
                self._fail[username] = [t for t in self._fail.get(username, []) if now - t < FAILURE_WINDOW_S] + [now]
            raise AuthError(401, "invalid username or password")
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._fail.pop(username, None); self._s[self._key(token)] = (username, rec["role"], now + SESSION_TTL_S)
        return token, username, rec["role"]

    def lookup(self, token: str) -> tuple[str, Role] | None:
        with self._lock:
            v = self._s.get(self._key(token))
            if not v:
                return None
            if v[2] < time.time():
                self._s.pop(self._key(token), None); return None
            users = load_users()                                     # a removed user or changed role takes effect at once
            rec = users.get(v[0])
            return (v[0], rec["role"]) if rec else None

    def logout(self, token: str) -> None:
        with self._lock:
            self._s.pop(self._key(token), None)

    def clear(self) -> None:
        with self._lock:
            self._s.clear(); self._fail.clear()


SESSIONS = SessionStore()


def bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def authenticate(authorization: str | None, x_user: str | None, x_role: str | None) -> tuple[str, Role]:
    """(username, role) for this request, or AuthError."""
    if mode() == "dev-insecure":
        if not x_user or not x_role:
            raise AuthError(401, "X-User and X-Role headers required (dev-insecure mode)")
        try:
            return x_user, Role(x_role)
        except ValueError:
            raise AuthError(400, "invalid role")
    tok = bearer(authorization)
    got = SESSIONS.lookup(tok) if tok else None
    if not got:
        raise AuthError(401, "authentication required")
    return got


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "hash":
        import getpass
        a, b = getpass.getpass("password: "), getpass.getpass("again: ")
        if a != b or len(a) < 12:
            sys.exit("passwords differ or are shorter than 12 characters")
        print(hash_password(a))
    else:
        sys.exit("usage: python -m app.auth hash")
