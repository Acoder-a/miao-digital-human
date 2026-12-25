package cn.miaoban.miaoban_app

import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URI
import java.util.concurrent.Executors

/** Authenticated desktop chat using the same backend, memory and cloud TTS as App calls. */
class DesktopPetChat(private val result: (Reply?, String?) -> Unit) {
    data class Session(val base: String, val authorization: String)
    data class Reply(
        val text: String,
        val emotion: String,
        val audio: ByteArray?,
        val audioError: Boolean,
        val suggestion: SuggestedAction?,
    )
    enum class ActionRoute(val tool: String, val argument: String, val maxLength: Int) {
        TRAVEL("native:travel_plan", "text", 3000),
        REMINDER("native:reminder", "text", 2000),
        MEMORY("native:memory_search", "question", 500),
    }
    class SuggestedAction private constructor(val route: ActionRoute, val text: String) {
        companion object {
            fun fromJson(data: JSONObject?): SuggestedAction? {
                if (data?.opt("requires_confirmation") != true) return null
                val route = when (data.opt("route")) {
                    "travel_plan" -> ActionRoute.TRAVEL
                    "reminder" -> ActionRoute.REMINDER
                    "memory_search" -> ActionRoute.MEMORY
                    else -> return null
                }
                val title = data.opt("title") as? String ?: return null
                if (title.isBlank() || title.length > 80) return null
                val arguments = data.optJSONObject("arguments") ?: return null
                if (arguments.length() != 1) return null
                val text = (arguments.opt(route.argument) as? String)?.trim() ?: return null
                if (text.isBlank() || text.length > route.maxLength) return null
                return SuggestedAction(route, text)
            }
        }
    }
    private val executor = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var session: Session? = null
    @Volatile private var generation = 0
    @Volatile private var connection: HttpURLConnection? = null
    @Volatile private var callId: String? = null
    private var pendingSuggestion: SuggestedAction? = null
    var busy = false; private set
    private var closed = false
    @Volatile private var character = "dafeiyu"
    private val voice: String
        get() = if (character == "dafeiyu") "zf_003" else "zf_001"

    fun setCharacter(next: String) {
        val normalized = if (next == "miaoban") "miaoban" else "dafeiyu"
        if (character != normalized) {
            character = normalized
            callId = null
        }
    }

    fun configure(next: Session?) {
        if (next == session) return
        generation++; connection?.disconnect(); session = next; callId = null; busy = false
        pendingSuggestion = null
    }
    fun send(text: String, screen: ByteArray? = null): Boolean {
        if (busy || closed) return false
        val credentials = session
        if (credentials == null) { result(null, "请先打开 App 登录并连接 AI，再开启桌宠聊天"); return false }
        if (text.isBlank()) return false
        pendingSuggestion = null
        busy = true
        val version = generation
        executor.execute {
            try {
                if (version != generation || closed) return@execute
                if (screen != null) {
                    val capabilities = JSONObject(String(request(credentials, "/api/v1/companion/capabilities", "GET"), Charsets.UTF_8))
                    require(capabilities.optBoolean("screen_companion")) { "当前后端尚未启用屏幕视觉陪看，请更新或连接支持的后端" }
                }
                var id = callId
                if (id == null) {
                    val start = JSONObject(String(request(credentials, "/api/v1/companion/calls", "POST",
                        JSONObject().put("profile_id", "miaoban").put("voice", voice).toString().toByteArray(), "application/json"), Charsets.UTF_8))
                    id = start.getString("id")
                    if (version == generation) callId = id
                }
                if (version != generation || closed) return@execute
                val safeId = encode(id)
                val boundary = "MiaobanDesktop${System.nanoTime()}"
                val form = java.io.ByteArrayOutputStream()
                val activeVoice = voice
                val activeCharacter = character
                form.write(("--$boundary\r\nContent-Disposition: form-data; name=\"voice\"\r\n\r\n$activeVoice\r\n" +
                    "--$boundary\r\nContent-Disposition: form-data; name=\"character\"\r\n\r\n$activeCharacter\r\n" +
                    "--$boundary\r\nContent-Disposition: form-data; name=\"text\"\r\n\r\n${text.take(2000)}\r\n").toByteArray(Charsets.UTF_8))
                if (screen != null) {
                    require(screen.size <= 500000) { "屏幕画面过大" }
                    form.write("--$boundary\r\nContent-Disposition: form-data; name=\"screen_image\"; filename=\"screen.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".toByteArray())
                    form.write(screen); form.write("\r\n".toByteArray())
                }
                form.write("--$boundary--\r\n".toByteArray())
                val body = form.toByteArray()
                val turn = JSONObject(String(request(credentials, "/api/v1/companion/calls/$safeId/turns", "POST", body,
                    "multipart/form-data; boundary=$boundary"), Charsets.UTF_8))
                if (version != generation) return@execute
                val emotion = turn.optJSONObject("emotion")?.optString("emotion", "smile") ?: "smile"
                val suggestion = if (screen != null) SuggestedAction.fromJson(turn.optJSONObject("suggested_action")) else null
                var audioError = false
                val audio = try { request(credentials, "/api/v1/companion/calls/$safeId/turns/${encode(turn.getString("id"))}/audio", "GET") }
                    catch (_: Exception) { audioError = true; null }
                val reply = Reply(turn.getString("reply_text"), emotion, audio, audioError, suggestion)
                main.post {
                    if (!closed && version == generation) {
                        busy = false
                        pendingSuggestion = suggestion
                        result(reply, null)
                    }
                }
            } catch (e: Exception) {
                val message = when (e) {
                    is java.net.SocketTimeoutException -> "AI 回复超时，请稍后重试"
                    is javax.net.ssl.SSLException -> "AI 连接证书验证失败，请检查服务器证书"
                    else -> e.message?.take(180) ?: "桌宠聊天连接失败"
                }
                main.post { if (!closed && version == generation) { busy = false; result(null, message) } }
            }
        }
        return true
    }

    /** Called only from a user's click on the currently displayed suggestion. */
    fun submitSuggestion(action: SuggestedAction, done: (Boolean) -> Unit): Boolean {
        val credentials = session ?: return false
        val currentCall = callId ?: return false
        if (closed || busy || pendingSuggestion !== action) return false
        // Do not re-submit after a timeout, since the server may have enqueued the job.
        pendingSuggestion = null
        busy = true
        val version = generation
        executor.execute {
            if (closed || version != generation) return@execute
            val success = try {
                val input = JSONObject()
                    .put("session_id", currentCall)
                    .put("tool_id", action.route.tool)
                    .put("arguments", JSONObject().put(action.route.argument, action.text))
                    .put("confirmed", false)
                val response = JSONObject(String(request(
                    credentials, "/api/v1/harness/tools/execute", "POST",
                    input.toString().toByteArray(Charsets.UTF_8),
                ), Charsets.UTF_8))
                response.opt("success") == true &&
                    !response.optJSONObject("data")?.optString("job_id").isNullOrBlank()
            } catch (_: Exception) {
                false
            }
            main.post {
                if (!closed && version == generation) {
                    busy = false
                    done(success)
                }
            }
        }
        return true
    }

    fun dismissSuggestion() {
        pendingSuggestion = null
    }
    private fun encode(value: String) = java.net.URLEncoder.encode(value, "UTF-8").replace("+", "%20")
    private fun request(s: Session, path: String, method: String, body: ByteArray? = null, contentType: String = "application/json"): ByteArray {
        val url = URI(s.base.trimEnd('/') + path).toURL()
        require(url.protocol in listOf("https", "http") && url.userInfo == null) { "AI 地址无效" }
        val conn = (url.openConnection() as HttpURLConnection)
        connection = conn
        try {
            conn.instanceFollowRedirects = false
            conn.connectTimeout = if (path.endsWith("/end")) 3000 else 10000
            conn.readTimeout = if (path.endsWith("/end")) 3000 else 90000
            conn.requestMethod = method
            conn.setRequestProperty("Authorization", s.authorization)
            if (body != null) {
                conn.doOutput = true; conn.setRequestProperty("Content-Type", contentType)
                conn.setFixedLengthStreamingMode(body.size); conn.outputStream.use { it.write(body) }
            }
            if (conn.responseCode !in 200..299) {
                val code = conn.responseCode
                if (code == 404) callId = null
                val detail = try { conn.errorStream?.bufferedReader()?.use {
                    val data = JSONObject(it.readText().take(4096))
                    data.optJSONObject("error")?.optString("message") ?: data.optString("detail")
                } } catch (_: Exception) { null }
                throw IllegalStateException(if (code == 401 || code == 403) "登录已过期，请回 App 重新登录" else detail?.takeIf { it.isNotBlank() }?.take(160) ?: "AI 服务暂不可用（$code）")
            }
            return conn.inputStream.use { stream ->
                val bytes = java.io.ByteArrayOutputStream()
                val buffer = ByteArray(8192)
                while (true) { val count = stream.read(buffer); if (count < 0) break; require(bytes.size() + count <= 12 * 1024 * 1024) { "语音回复过大" }; bytes.write(buffer, 0, count) }
                bytes.toByteArray()
            }
        } finally { conn.disconnect(); if (connection === conn) connection = null }
    }
    fun close() {
        closed = true; generation++; connection?.disconnect(); main.removeCallbacksAndMessages(null)
        val id = callId; val credentials = session
        if (id != null && credentials != null) executor.execute { try { request(credentials, "/api/v1/companion/calls/${encode(id)}/end", "POST", byteArrayOf()) } catch (_: Exception) { } }
        executor.shutdown()
    }
}
