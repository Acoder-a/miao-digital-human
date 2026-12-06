


from miaoban.agents.manager import BaseAgent


class MemoryAgent(BaseAgent):
    """基于当前账户检索结果回答，并把来源一起交给客户端。"""
    agent_id = "memory"
    capabilities = ("memory_search",)
    prompt_file = "memory.md"

    async def execute(self, action, payload, context):
        if action != "search":
            raise ValueError("不支持的记忆动作")
        sources = await context.tools.call(self.agent_id, "search_memory",
            {"question": payload["question"], "category": payload.get("category")}, context.job_id)
        if not sources:
            return {"answer": "没有找到相关记录。", "sources": []}
        text = "\n".join(record["content"][:350] for record in sources[:5])
        return {"answer": text, "sources": [
            {"id": x["id"], "source_id": x["source_id"],
             "category": x["category"], "content": x["content"]} for x in sources]}
