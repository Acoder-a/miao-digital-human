from .memory import search_memory


def select_facts(store, question, available):
    selected = []
    for item in search_memory(store, question):
        content = item.get("content", "")
        if item.get("source_id") and content and len(content) <= available:
            selected.append({"source_id": item["source_id"], "content": content})
            available -= len(content)
        if len(selected) >= 4:
            break
    return selected
