import re

from .compressor import recent_exchanges
from .selector import select_facts


class ContextBuilder:
    """One builder per account; source records stay in the owning business store."""
    def __init__(self, store, *, char_budget=12000):
        self.store = store
        self.char_budget = char_budget

    def chat(self, question, turns):
        history, remaining = recent_exchanges(turns, max(0, self.char_budget - len(question)))
        facts = select_facts(self.store, question, remaining) if remaining else []
        return history, facts


def routing_text(text: str) -> str:
    text = re.sub(
        r"(?i)(?<![a-z0-9_])(?:bearer\s+[^\s,，;；]+|sk-[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9_]{16,}|github_pat_[a-z0-9_]{16,}|ltai[a-z0-9]{12,}|akia[a-z0-9]{16})",
        "[已脱敏]", text,
    )
    text = re.sub(
        r"(?i)(?:api[-_ ]?key|token|secret|password|密钥|密码|令牌|百度\s*ak)\s*[=:：]\s*[\"']?[^\s,，;；\"']+",
        "[已脱敏]", text,
    )
    text = re.sub(r"[a-zA-Z0-9_.+%-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", "[邮箱]", text)
    return re.sub(r"(?<!\d)(?:1[3-9]\d{9}|\d{17}[\dXx])(?!\d)", "[个人号码]", text)
