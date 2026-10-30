package cn.miaoban.miaoban_app

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import org.vosk.android.RecognitionListener
import org.vosk.android.SpeechService
import java.io.File
import java.util.concurrent.Executors

/** Local Chinese ASR: ambient audio never leaves this recognizer. */
class DesktopWakeVoice(private val context: Context, private val wake: () -> Unit,
    private val utterance: (String) -> Unit, private val failure: (String) -> Unit,
    private val diagnostic: (String) -> Unit = {}) : RecognitionListener {
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private var model: Model? = null
    private var recognizer: Recognizer? = null
    private var speech: SpeechService? = null
    @Volatile private var closed = false
    private var paused = false
    private var awakeUntil = 0L
    private var lastWakeAt = -10000L
    // The small Chinese ASR vocabulary often spells the product name with a
    // homophone. Require the full four syllables rather than a loose '你好'.
    private val keyword = Regex("你好[喵苗妙秒瞄猫鸟][伴半办班版板拌]")
    fun start(ready: () -> Unit) {
        worker.execute {
            try {
                val directory = File(context.filesDir, "vosk-cn-v022")
                val marker = File(directory, ".ready")
                if (!marker.exists()) {
                    fun copy(path: String, target: File) {
                        val entries = context.assets.list(path) ?: emptyArray()
                        if (entries.isEmpty()) {
                            target.parentFile?.mkdirs()
                            context.assets.open(path).use { input -> target.outputStream().use { input.copyTo(it) } }
                        } else { target.mkdirs(); entries.forEach { copy("$path/$it", File(target, it)) } }
                    }
                    copy("vosk-cn", directory); marker.writeText("0.22")
                }
                val loaded = Model(directory.path)
                main.post {
                    if (closed) loaded.close() else {
                        try {
                            model = loaded
                            val rec = Recognizer(loaded, 16000f); recognizer = rec
                            val service = SpeechService(rec, 16000f); speech = service
                            check(service.startListening(this)) { "麦克风监听未能启动" }
                            service.setPause(paused); ready()
                        } catch (e: Exception) { failure("本地麦克风启动失败：${e.message}") }
                          catch (e: LinkageError) { failure("本地语音库无法加载：${e.message}") }
                    }
                }
            } catch (e: Exception) { main.post { if (!closed) failure("本地唤醒模型加载失败：${e.message}") } }
              catch (e: LinkageError) { main.post { if (!closed) failure("本地语音库无法加载：${e.message}") } }
        }
    }
    private fun text(json: String, field: String) = try { JSONObject(json).optString(field).replace(Regex("[\\s，。！？,.!?]"), "") } catch (_: Exception) { "" }
    override fun onPartialResult(hypothesis: String) {
        if (closed || paused) return
        val current = text(hypothesis, "partial")
        if (current.isNotBlank()) diagnostic("本机听到：${current.takeLast(32)}")
        if (SystemClock.elapsedRealtime() > awakeUntil && keyword.containsMatchIn(current)) {
            activate()
        }
    }
    override fun onResult(hypothesis: String) {
        if (closed || paused) return
        val value = text(hypothesis, "text")
        val hasWake = keyword.containsMatchIn(value)
        if (!hasWake && SystemClock.elapsedRealtime() > awakeUntil) return
        if (hasWake && SystemClock.elapsedRealtime() > awakeUntil) { activate(); return }
        val message = value.replace(keyword, "").trim()
        if (message.contains("停止聊天") || message.contains("退出聊天") || message.contains("别听了")) {
            awakeUntil = 0; speech?.reset(); return
        }
        awakeUntil = SystemClock.elapsedRealtime() + 45000
        if (message.isNotEmpty()) utterance(message)
    }
    private fun activate() {
        val now = SystemClock.elapsedRealtime()
        if (now - lastWakeAt < 3000) return
        lastWakeAt = now; awakeUntil = now + 45000
        wake()
        // Do not wait for Vosk's end-of-speech decision: other-app video audio
        // may keep the segment open indefinitely. Playback pauses/reset ASR.
        utterance("你好喵伴，请按照你的陪伴性格简短问候我一句，表示你已经听到我的呼唤。")
    }
    fun pause(value: Boolean) { paused = value; speech?.setPause(value); if (!value) speech?.reset() }
    fun keepConversation() { if (awakeUntil > 0) awakeUntil = SystemClock.elapsedRealtime() + 45000 }
    override fun onFinalResult(hypothesis: String) { if (!closed) onResult(hypothesis) }
    override fun onError(e: Exception) { if (!closed) failure("麦克风识别中断：${e.message}") }
    override fun onTimeout() { if (!closed) failure("本地语音监听已停止，请重新开启") }
    fun close() {
        if (closed) return
        closed = true; speech?.cancel(); speech?.shutdown(); speech = null
        recognizer?.close(); recognizer = null; model?.close(); model = null
        worker.shutdown(); main.removeCallbacksAndMessages(null)
    }
}
