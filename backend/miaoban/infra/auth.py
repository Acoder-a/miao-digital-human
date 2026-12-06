"""多账户密码登录、失败锁定及可撤销会话。"""
import hashlib
import hmac
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path


class AuthError(ValueError):
    pass


class AuthStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS accounts(
              username TEXT PRIMARY KEY, salt BLOB NOT NULL, password_hash BLOB NOT NULL,
              failed_count INTEGER NOT NULL DEFAULT 0, locked_until TEXT);
            CREATE TABLE IF NOT EXISTS sessions(
              token_hash TEXT PRIMARY KEY, username TEXT NOT NULL,
              expires_at TEXT NOT NULL, FOREIGN KEY(username) REFERENCES accounts(username));
            CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
            -- 从已登录 Android 设备迁移时保留其本机密码校验值。
            -- 首次成功登录后立即升级为服务端 PBKDF2，并删除此较旧的校验值。
            CREATE TABLE IF NOT EXISTS migrated_device_passwords(
              username TEXT PRIMARY KEY, salt TEXT NOT NULL, password_hash TEXT NOT NULL,
              FOREIGN KEY(username) REFERENCES accounts(username));
            """)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def setup_required(self) -> bool:
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 0

    @staticmethod
    def _hash(password: str, salt: bytes) -> bytes:
        return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)

    @staticmethod
    def _device_hash(password: str, salt: str) -> str:
        """仅用于验证旧手机本地账户；验证成功后换成服务端强散列。"""
        import base64
        block = hmac.new(salt.encode(), password.encode(), hashlib.sha256).digest()
        result = bytearray(block)
        for _ in range(1, 31_000):
            block = hmac.new(salt.encode(), block, hashlib.sha256).digest()
            for index, value in enumerate(block):
                result[index] ^= value
        return base64.b64encode(result).decode()

    def _session(self, db, username: str) -> str:
        token = secrets.token_urlsafe(32)
        expiry = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), username, expiry))
        return token

    @staticmethod
    def _validate(username: str, password: str) -> str:
        username = username.strip().casefold()
        if not (re.fullmatch(r"1\d{10}", username) or
                re.fullmatch(r"[a-z0-9_]{3,32}", username)):
            raise AuthError("请输入有效手机号")
        if len(password) < 6 or len(password) > 128:
            raise AuthError("密码需为6–128个字符")
        return username

    def register(self, username: str, password: str) -> str:
        username = self._validate(username, password)
        salt = secrets.token_bytes(16)
        digest = self._hash(password, salt)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM accounts WHERE username=?", (username,)).fetchone():
                raise AuthError("该手机号已注册，请直接登录")
            db.execute("INSERT INTO accounts(username,salt,password_hash) VALUES(?,?,?)", (username, salt, digest))
            return self._session(db, username)

    def setup(self, username: str, password: str) -> str:
        """兼容首次创建管理员账户的旧入口。"""
        with self._db() as db:
            if db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]:
                raise AuthError("管理员账号已经创建")
        return self.register(username, password)

    def login(self, username: str, password: str) -> str:
        username = username.strip().casefold()
        now = datetime.now(timezone.utc)
        failure = None
        token = None
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT salt,password_hash,failed_count,locked_until FROM accounts WHERE username=?", (username,)).fetchone()
            if row and row[3] and datetime.fromisoformat(row[3]) > now:
                failure = "尝试次数过多，请5分钟后重试"
            salt = row[0] if row else b"\0" * 16
            valid = hmac.compare_digest(self._hash(password, salt), row[1] if row else b"\0" * 32)
            migrated = None
            if row and not valid and failure is None:
                migrated = db.execute(
                    "SELECT salt,password_hash FROM migrated_device_passwords WHERE username=?",
                    (username,)).fetchone()
                if migrated:
                    valid = hmac.compare_digest(
                        self._device_hash(password, migrated[0]), migrated[1])
            if failure is None and (not row or not valid):
                if row:
                    count = row[2] + 1
                    locked = (now + timedelta(minutes=5)).isoformat() if count >= 5 else None
                    db.execute("UPDATE accounts SET failed_count=?,locked_until=? WHERE username=?", (0 if locked else count, locked, username))
                failure = "账号或密码错误"
            if failure is None:
                if migrated and valid:
                    stronger_salt = secrets.token_bytes(16)
                    db.execute("UPDATE accounts SET salt=?,password_hash=? WHERE username=?",
                               (stronger_salt, self._hash(password, stronger_salt), username))
                    db.execute("DELETE FROM migrated_device_passwords WHERE username=?", (username,))
                db.execute("UPDATE accounts SET failed_count=0,locked_until=NULL WHERE username=?", (username,))
                token = self._session(db, username)
        if failure:
            raise AuthError(failure)
        return token

    def exists(self, username: str) -> bool:
        """检查当前后端是否有此账户，不泄露登录失败的具体原因。"""
        username = username.strip().casefold()
        if not (
            re.fullmatch(r"1\d{10}", username)
            or re.fullmatch(r"[a-z0-9_]{3,32}", username)
        ):
            return False
        with self._db() as db:
            return (
                db.execute(
                    "SELECT 1 FROM accounts WHERE username=?", (username,)
                ).fetchone()
                is not None
            )

    def reset_password(self, username: str, new_password: str) -> None:
        """演示级重置入口：应用内验证码不能证明账户所有权，正式部署前须加固。"""
        username = self._validate(username, new_password)
        with self._db() as db:
            if not db.execute(
                "SELECT 1 FROM accounts WHERE username=?", (username,)
            ).fetchone():
                raise AuthError("该手机号尚未注册")
            salt = secrets.token_bytes(16)
            digest = self._hash(new_password, salt)
            db.execute(
                "UPDATE accounts SET salt=?, password_hash=?, failed_count=0, "
                "locked_until=NULL WHERE username=?",
                (salt, digest, username),
            )
            db.execute("DELETE FROM sessions WHERE username=?", (username,))

    def authenticate(self, token: str) -> str | None:
        if not token:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = datetime.now(timezone.utc)
        with self._db() as db:
            row = db.execute("SELECT username,expires_at FROM sessions WHERE token_hash=? AND expires_at>?",
                             (digest, now.isoformat())).fetchone()
            if row and datetime.fromisoformat(row[1]) - now < timedelta(days=7):
                db.execute("UPDATE sessions SET expires_at=? WHERE token_hash=?",
                           ((now + timedelta(days=30)).isoformat(), digest))
        return row[0] if row else None

    def usernames(self) -> list[str]:
        with self._db() as db:
            return [row[0] for row in db.execute(
                "SELECT username FROM accounts ORDER BY username").fetchall()]

    def logout(self, token: str):
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))

    def rotate_password_local(self, password: str) -> str:
        """本机管理密码轮换，同时撤销所有旧会话。"""
        if len(password) < 6 or len(password) > 128:
            raise AuthError("密码需为6–128个字符")
        salt = secrets.token_bytes(16)
        digest = self._hash(password, salt)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT username FROM accounts LIMIT 1").fetchone()
            if not row:
                raise AuthError("主账号尚未创建")
            username = row[0]
            db.execute("UPDATE accounts SET salt=?,password_hash=?,failed_count=0,locked_until=NULL WHERE username=?",
                       (salt, digest, username))
            db.execute("DELETE FROM sessions")
        return username
