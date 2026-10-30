"""每次通话独立维护回应情绪，用户明确说的话优先于视觉线索。

这里是有界的交互状态机，不是心理诊断；视觉强度是面部特征值，并非情绪概率。
"""
import time


class CallAffectState:
    """平滑情绪切换，并在连续中性轮次后恢复微笑待机。"""
    STYLES = {
        "smile": "自然、温暖地回应。",
        "happy": "轻快地回应，分享喜悦，不要过分兴奋。",
        "comfort": "温和地倾听、确认感受，避免说教，不要强行让对方开心。",
        "sleepy": "简短、轻柔地回应，可以自然地谈休息，不要断言用户困了。",
        "serious": "平静、清楚地回应，优先理解对方的实际需要。",
        "surprised": "带一点好奇地回应，避免夸张。",
        "embarrassed": "轻松、体贴地回应。",
    }

    def __init__(self):
        self.emotion = "smile"
        self.updated_at = 0.0
        self.neutral_turns = 0

    def advance(self, user_text: str, visual: dict | None, classify) -> dict:
        now = time.monotonic()
        # 语义线索只取用户的话，不能因 AI 建议休息就判定用户困倦。
        semantic = classify(user_text)
        target = semantic["emotion"]
        source = "words"
        if target == "speaking":
            visual_result = classify("", visual_emotion=visual)
            target = visual_result["emotion"]
            source = "vision" if target != "speaking" else "continuity"
        if target == "sad":
            target = "comfort"
        if target != "speaking":
            self.emotion = target
            self.updated_at = now
            self.neutral_turns = 0
        else:
            self.neutral_turns += 1
            if now - self.updated_at > 20 or self.neutral_turns >= 2:
                self.emotion = "smile"
                source = "default"
        return {"emotion": self.emotion, "source": source,
                "repeat_count": 3 if self.emotion != "smile" else 1,
                "return_state": "smile",
                "response_style": self.STYLES.get(self.emotion, self.STYLES["smile"])}
