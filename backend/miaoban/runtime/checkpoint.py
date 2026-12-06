from contextlib import asynccontextmanager
from pathlib import Path

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langsmith import tracing_context


class AccountCheckpoints:
    """Account-owned checkpoint database, with connections scoped to active runs."""

    def __init__(self, account_dir: Path):
        self.path = account_dir.resolve() / "langgraph_checkpoints.db"

    @asynccontextmanager
    async def session(self):
        if self.path.is_symlink():
            raise RuntimeError("无效的账号检查点路径")
        async with AsyncSqliteSaver.from_conn_string(str(self.path)) as saver:
            await saver.setup()
            self.path.chmod(0o600)
            # An inherited LangSmith setting must not make account graph data leave this process.
            with tracing_context(enabled=False):
                yield saver

    async def clear(self):
        if self.path.exists():
            async with self.session() as saver:
                async with saver.lock:
                    await saver.conn.execute("DELETE FROM writes")
                    await saver.conn.execute("DELETE FROM checkpoints")
                    await saver.conn.commit()
