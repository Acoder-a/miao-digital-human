import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
import wave
from pathlib import Path
from uuid import uuid4

from fastapi import WebSocketDisconnect

from miaoban.models import ModelError
from miaoban.realtime.affect import CallAffectState
from miaoban.realtime.companion import CompanionChat
from miaoban.realtime.personality import personality as personality_config

logger = logging.getLogger("uvicorn.error.miaoban")


async def handle_realtime_call(websocket, call_id, voice, *,
                               auth, base_settings, normalize_voice, registry, speech, runtime_context, companion_chat, audio):
    """实时陪伴通话：客户端本地断句，经认证连接收发 PCM 和语音回复。

    每段语音以 commit 结束；同一连接返回文字、状态和 WAV，免去逐句上传。
    """
    authorization = websocket.headers.get("authorization", "")
    bearer = authorization[7:] if authorization.startswith("Bearer ") else ""
    username = auth.authenticate(bearer) if bearer else None
    if not username:
        legacy = websocket.headers.get("x-miaoban-token", "")
        if (base_settings.app_token and legacy and
                hmac.compare_digest(legacy, base_settings.app_token)):
            username = "_legacy"
    if not username:
        await websocket.close(code=4401, reason="登录已失效")
        return
    voice = normalize_voice(voice)
    runtime = registry.get(username)
    if voice not in speech.VOICES:
        # 允许人物复刻完成的专属音色直接接通，与 set_voice 语义一致。
        call = runtime.companion.call(call_id) if runtime else None
        profile_id = str(call.get("profile_id") or "") if call else ""
        profile = (runtime.companion.profile(profile_id)
                   if runtime and profile_id and profile_id != "miaoban" else None)
        cloned = (profile.get("clone_voice_id")
                  if profile and profile.get("clone_state") == "ready" else None)
        if voice != cloned:
            await websocket.close(code=4400, reason="不支持的预设音色")
            return

    marker = runtime_context.set(runtime)
    await websocket.accept()
    send_lock = asyncio.Lock()
    utterance = bytearray()
    processing: asyncio.Task | None = None
    pending_turns: asyncio.Queue[dict] = asyncio.Queue(maxsize=3)
    response_stage = "greeting"
    suppress_audio = False
    active_voice = voice
    latest_visual_emotion: dict | None = None
    latest_visual_emotion_at = 0.0
    latest_visual_frame: bytes | None = None
    latest_visual_frame_at = 0.0
    affect_state = CallAffectState()
    max_pcm_bytes = 16000 * 2 * 60

    async def send_json(payload: dict):
        try:
            async with send_lock:
                await websocket.send_json(payload)
        except Exception:
            # 挂断时清理仍在识别或合成的后台任务，避免留下孤立协程。
            return False
        return True

    async def send_bytes(payload: bytes):
        try:
            async with send_lock:
                await websocket.send_bytes(payload)
        except Exception:
            return False
        return True

    def call_profile() -> tuple[dict, dict]:
        call = runtime.companion.call(call_id)
        if not call or call["ended_at"]:
            raise ModelError("通话不存在或已经结束")
        profile = (runtime.companion.profile(call["profile_id"])
                   if call["profile_id"] != "miaoban" else
                   {"id": "miaoban", "name": "喵伴", "voice": active_voice,
                    "sample_path": None})
        if not profile:
            raise ModelError("陪伴人物已删除")
        profile["personality"] = runtime.companion.personality()
        return call, profile

    async def process_greeting():
        """接通后由喵伴先播报问候语。"""
        try:
            _, profile = call_profile()
            if not speech.ready():
                raise ModelError("云端语音服务尚未就绪")
            effective_voice = active_voice
            greeting = f"你好，我是{profile['name']}。" + personality_config(profile["personality"])["greeting"]
            await send_json({"type": "greeting", "text": greeting,
                             "voice": effective_voice,
                             "emotion": {"emotion": "happy", "intensity": 0.72,
                                         "repeat_count": 2,
                                         "return_state": "listening"}})
            await send_json({"type": "state", "state": "synthesizing"})

            # 预设问候语共享缓存，减少下次接通的合成等待。
            if profile.get("clone_voice_id") and profile.get("clone_state") == "ready":
                output = (runtime.settings.data_dir / "companion" / "greetings" /
                          f"{uuid4()}.wav")
            else:
                digest = hashlib.sha256(
                    f"cloud-persona-v1:{speech.MODEL}:{effective_voice}:{profile['personality']}:{greeting}".encode("utf-8")
                ).hexdigest()[:16]
                output = (base_settings.data_dir / "companion" / "greeting-cache" /
                          f"{digest}.wav")
            if not output.is_file() or output.stat().st_size == 0:
                started = time.monotonic()
                await speech.speak(greeting, effective_voice, output,
                                   profile["sample_path"], personality=profile["personality"])
                logger.info("Companion greeting TTS ready voice=%s duration=%.2fs bytes=%s",
                            effective_voice, time.monotonic() - started,
                            output.stat().st_size)
            # 旧缓存也需修正 WAV 头，避免手机误判播放时长。
            greeting_audio = speech.playable_wav(output.read_bytes())
            if suppress_audio:
                pass
            elif await send_bytes(greeting_audio):
                await send_json({"type": "audio_done", "greeting": True})
            await send_json({"type": "state", "state": "listening"})
        except asyncio.CancelledError:
            await send_json({"type": "state", "state": "listening"})
            raise
        except (ModelError, ValueError) as exc:
            logger.warning("Companion greeting TTS failed: %s", exc, exc_info=True)
            await send_json({"type": "error",
                             "message": f"问候语播放失败：{exc}"})
            await send_json({"type": "state", "state": "listening"})
        except Exception:
            logger.exception("Unexpected companion greeting failure")
            await send_json({"type": "error",
                             "message": "问候语暂时无法播放，请直接开始说话"})
            await send_json({"type": "state", "state": "listening"})

    async def process_turn(pcm: bytes | None = None, text: str = ""):
        incoming: Path | None = None
        output: Path | None = None
        saved = False
        reply_sent = False
        try:
            nonlocal latest_visual_emotion, latest_visual_emotion_at
            nonlocal latest_visual_frame, latest_visual_frame_at
            nonlocal response_stage, suppress_audio
            suppress_audio = False
            visual_hint = (latest_visual_emotion
                           if time.monotonic() - latest_visual_emotion_at <= 4.0
                           else None)
            latest_visual_emotion = None
            latest_visual_emotion_at = 0.0
            visual_frame = (latest_visual_frame
                            if time.monotonic() - latest_visual_frame_at <= 5.0
                            else None)
            latest_visual_frame = None
            latest_visual_frame_at = 0.0
            call, profile = call_profile()
            if not speech.ready():
                raise ModelError("云端语音服务尚未就绪")

            response_stage = "recognizing" if pcm is not None else "thinking"
            await send_json({"type": "state", "state": response_stage})
            if pcm is not None:
                if len(pcm) < 16000 * 2 // 4:
                    await send_json({"type": "state", "state": "listening"})
                    return
                folder = runtime.settings.data_dir / "companion" / "incoming"
                folder.mkdir(parents=True, exist_ok=True)
                incoming = folder / f"{uuid4()}.wav"
                with wave.open(str(incoming), "wb") as writer:
                    writer.setnchannels(1)
                    writer.setsampwidth(2)
                    writer.setframerate(16000)
                    writer.writeframes(pcm)
                asr_started = time.monotonic()
                async def recognize_call_audio():
                    transcription = await speech.recognize_short(incoming)
                    if transcription is not None:
                        return transcription
                    return await audio.transcribe(incoming, cloud_timeout=6,
                                                  prefer_local=True)
                try:
                    transcription = await asyncio.wait_for(
                        recognize_call_audio(),
                        timeout=35,
                    )
                except TimeoutError as exc:
                    raise ModelError("语音识别超时，请再说一次") from exc
                user_text = transcription["transcript"]
                logger.info("Companion ASR call=%s engine=%s duration=%.2fs",
                            call_id, transcription.get("engine"),
                            time.monotonic() - asr_started)
                await send_json({"type": "transcript", "text": user_text})
            else:
                user_text = text.strip()[:2000]
                if not user_text:
                    return

            response_stage = "thinking"
            await send_json({"type": "state", "state": "thinking"})

            history = runtime.companion.turns(call_id)
            memories = runtime.companion.related_memories(
                call["profile_id"], user_text)
            chat_started = time.monotonic()
            emotion = affect_state.advance(user_text, visual_hint,
                                           companion_chat.emotion_for)
            try:
                reply = await asyncio.wait_for(
                    companion_chat.reply(
                        profile, history, memories, user_text, runtime.llm,
                        visual_emotion=visual_hint, affect=emotion,
                        visual_frame=visual_frame),
                    timeout=65,
                )
            except TimeoutError as exc:
                raise ModelError("AI 回复超时，请再说一次") from exc
            logger.info("Companion chat call=%s duration=%.2fs",
                        call_id, time.monotonic() - chat_started)
            turn = runtime.companion.save_turn(
                call_id, user_text, reply, None)
            saved = True
            public_turn = {key: value for key, value in turn.items()
                           if key != "audio_path"}
            public_turn["emotion"] = emotion
            public_turn["type"] = "turn"
            public_turn["audio_pending"] = True
            suggestion = CompanionChat.suggested_action(user_text, has_visual_input=bool(visual_frame))
            if suggestion:
                public_turn["suggested_action"] = suggestion
            await send_json(public_turn)
            reply_sent = True
            response_stage = "synthesizing"
            await send_json({"type": "state", "state": "synthesizing"})
            output = (runtime.settings.data_dir / "companion" / "replies" /
                      f"{uuid4()}.wav")
            tts_voice = active_voice
            started = time.monotonic()
            await speech.speak(
                reply,
                tts_voice,
                output,
                profile["sample_path"],
                emotion=emotion["emotion"],
                personality=profile["personality"],
            )
            logger.info("Companion reply TTS ready call=%s voice=%s duration=%.2fs bytes=%s",
                        call_id, tts_voice, time.monotonic() - started,
                        output.stat().st_size)
            runtime.companion.attach_turn_audio(turn["id"], str(output))
            if not suppress_audio:
                await send_bytes(output.read_bytes())
            await send_json({"type": "audio_done", "turn_id": turn["id"]})
            await send_json({"type": "state", "state": "listening"})
        except asyncio.CancelledError:
            await send_json({"type": "state", "state": "listening"})
            raise
        except (ModelError, ValueError) as exc:
            logger.warning("Companion call failed call=%s: %s", call_id, exc,
                           exc_info=True)
            message = str(exc)
            if reply_sent:
                message = f"文字回复已生成，但语音播放失败：{message}"
            await send_json({"type": "error", "message": message})
            await send_json({"type": "state", "state": "listening"})
        except Exception:
            logger.exception("Unexpected companion call failure call=%s", call_id)
            await send_json({"type": "error", "message": "实时陪伴暂时中断，请稍后重试"})
            await send_json({"type": "state", "state": "listening"})
        finally:
            response_stage = "listening"
            if incoming:
                incoming.unlink(missing_ok=True)
            if output and output.is_file() and not saved:
                output.unlink(missing_ok=True)

    async def process_call_queue():
        # 新的语音起点不能取消识别线程；原生推理不会随协程取消而停止。
        await process_greeting()
        while True:
            turn_input = await pending_turns.get()
            try:
                await process_turn(**turn_input)
            finally:
                pending_turns.task_done()

    async def enqueue_turn(turn_input: dict):
        try:
            pending_turns.put_nowait(turn_input)
            await send_json({"type": "input_received",
                             "pending": pending_turns.qsize()})
        except asyncio.QueueFull:
            await send_json({"type": "error",
                             "message": "正在处理前面的语音，请等喵伴回复后再说"})

    try:
        call = runtime.companion.call(call_id)
        if not call or call["ended_at"]:
            await send_json({"type": "error", "message": "通话不存在或已经结束"})
            await websocket.close(code=4404)
            return
        profile = (runtime.companion.profile(call["profile_id"])
                   if call["profile_id"] != "miaoban" else None)
        if profile and profile.get("clone_state") == "ready" and profile.get("clone_voice_id"):
            active_voice = profile["clone_voice_id"]
        await send_json({"type": "ready", "sample_rate": 16000,
                         "channels": 1, "encoding": "pcm_s16le",
                         "voice": active_voice,
                         "speech_model": speech.MODEL,
                         "vision": bool(not companion_chat.local_url and
                                        runtime.settings.image_api_key)})
        processing = asyncio.create_task(process_call_queue())
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            chunk = message.get("bytes")
            if chunk is not None:
                if len(utterance) + len(chunk) <= max_pcm_bytes:
                    utterance.extend(chunk)
                else:
                    await send_json({"type": "error",
                                     "message": "单次说话请控制在60秒以内"})
                    utterance.clear()
                continue
            raw = message.get("text")
            if raw is None:
                continue
            try:
                command = json.loads(raw)
            except json.JSONDecodeError:
                continue
            kind = command.get("type")
            if kind == "visual_emotion":
                mood = str(command.get("emotion", ""))
                confidence = command.get("confidence", 0)
                if (mood in {"neutral", "happy", "sad", "sleepy", "serious", "surprised"}
                        and isinstance(confidence, (int, float))
                        and 0 <= confidence <= 1):
                    # 仅接收本轮粗略情绪标签，视频和关键点留在手机端。
                    latest_visual_emotion = {"emotion": mood,
                                             "confidence": float(confidence)}
                    latest_visual_emotion_at = time.monotonic()
            elif kind == "visual_frame":
                encoded = command.get("jpeg")
                if isinstance(encoded, str) and len(encoded) <= 220000:
                    try:
                        frame_bytes = base64.b64decode(encoded, validate=True)
                    except (ValueError, TypeError):
                        frame_bytes = b""
                    if (100 <= len(frame_bytes) <= 160000 and
                            frame_bytes.startswith(b"\xff\xd8") and
                            frame_bytes.endswith(b"\xff\xd9")):
                        # 当前轮次临时使用这一帧，不写入通话数据库或文件。
                        latest_visual_frame = frame_bytes
                        latest_visual_frame_at = time.monotonic()
                        await send_json({"type": "visual_ready"})
            elif kind == "visual_clear":
                latest_visual_emotion = None
                latest_visual_emotion_at = 0.0
                latest_visual_frame = None
                latest_visual_frame_at = 0.0
            elif kind == "speech_start":
                logger.info("Companion microphone speech-start call=%s", call_id)
                if response_stage == "synthesizing":
                    suppress_audio = True
                utterance.clear()
            elif kind == "commit":
                pcm = bytes(utterance)
                logger.info("Companion microphone commit call=%s bytes=%s seconds=%.2f",
                            call_id, len(pcm), len(pcm) / 32000)
                utterance.clear()
                if len(pcm) >= 8000:
                    await enqueue_turn({"pcm": pcm})
            elif kind == "text":
                value = str(command.get("text", ""))
                if value.strip():
                    await enqueue_turn({"text": value})
            elif kind == "interrupt":
                if response_stage == "synthesizing":
                    suppress_audio = True
            elif kind == "set_voice":
                requested_voice = normalize_voice(str(command.get("voice", "")))
                _, current_profile = call_profile()
                cloned = (current_profile.get("clone_voice_id")
                          if current_profile.get("clone_state") == "ready" else None)
                if requested_voice not in speech.VOICES and requested_voice != cloned:
                    await send_json({"type": "error",
                                     "message": "不支持这个音色"})
                else:
                    active_voice = requested_voice
                    await send_json({"type": "voice_changed",
                                     "voice": active_voice,
                                     "name": speech.VOICES.get(active_voice, "复刻声音")})
            elif kind == "end":
                break
    except WebSocketDisconnect:
        pass
    finally:
        if processing and not processing.done():
            processing.cancel()
        runtime_context.reset(marker)
