from miaoban.infra.store import Store


class PersistentSessionManager:
    """使用账户物理隔离的数据库，仅保留每个会话最近若干轮。"""
    def __init__(self, store: Store, account_id: str, max_turns: int = 12):
        self.store = store
        self.account_id = account_id
        self.max_turns = max_turns

    def _check_account(self, account_id: str):
        if not account_id or account_id != self.account_id:
            raise PermissionError("不能访问其他账号的会话")

    def append(self, account_id: str, session_id: str, role: str, text: str) -> None:
        self._check_account(account_id)
        self.store.append_session_turn(account_id, session_id, role, text, limit=self.max_turns)

    def get(self, account_id: str, session_id: str) -> list[dict]:
        self._check_account(account_id)
        return self.store.session_turns(account_id, session_id, limit=self.max_turns)

