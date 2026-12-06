


from miaoban.agents.manager import BaseAgent


class MediaAgent(BaseAgent):
    """经授权工具检查用户上传的真实图片。"""
    agent_id = "media"
    capabilities = ("inspect_image", "inspect_media")
    prompt_file = "media.md"

    async def execute(self, action, payload, context):
        if action != "inspect_image":
            raise ValueError("不支持的媒体动作")
        return await context.tools.call(self.agent_id, "inspect_photo",
                                        {"media_id": payload["media_id"]}, context.job_id)
