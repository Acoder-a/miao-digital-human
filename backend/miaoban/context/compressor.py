"""Bound model input by characters while retaining intact, recent exchanges."""
def recent_exchanges(turns, available):
    pairs = []
    pending = None
    for turn in turns:
        if turn["role"] == "user":
            pending = turn["text"]
        elif turn["role"] == "assistant" and pending:
            pairs.append({"user_text": pending, "reply_text": turn["text"]})
            pending = None
    kept = []
    for pair in reversed(pairs[-8:]):
        cost = sum(map(len, pair.values()))
        if cost > available:
            break
        kept.append(pair)
        available -= cost
    return list(reversed(kept)), available
