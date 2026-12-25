package cn.miaoban.miaoban_app

import android.app.*
import android.content.*
import android.content.pm.ServiceInfo
import android.graphics.Color
import android.graphics.PixelFormat
import android.os.*
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.provider.Settings
import android.view.*
import android.view.inputmethod.InputMethodManager
import android.webkit.*
import android.widget.*
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.File
import kotlin.math.*

/** Owns the WebView and APK assets independently of the Flutter activity. */
class DesktopPetService : Service() {
    companion object {
        private var instance: DesktopPetService? = null
        val running: Boolean get() = instance?.root != null
        fun refresh() { instance?.let { service -> service.handler.post { service.applyConfig() } } }
        private var chatSession: DesktopPetChat.Session? = null
        fun suspendWakeForCall() { instance?.let { if (it.wakeEnabled) { it.stopWake(); it.status("App通话已接管麦克风，桌面唤醒已关闭") } } }
        fun configureChat(session: DesktopPetChat.Session?) {
            if (chatSession == session) return
            chatSession = session
            instance?.let { service -> service.handler.post {
                service.stopVoice(); service.chat.configure(session)
                service.clearSuggestion()
                if (session == null) { service.stopWatching(); service.stopWake() }
                service.chatSend?.isEnabled = true
                service.lastCaption = if (session == null) "请先回 App 登录并连接 AI" else service.welcomeGreeting()
                service.chatText?.text = service.lastCaption
                service.chatState("listening", "smile")
            } }
        }
        private const val ORIGIN = "https://pet.miaoban.local/"
    }
    private val handler = Handler(Looper.getMainLooper())
    private lateinit var wm: WindowManager
    private lateinit var params: WindowManager.LayoutParams
    private var root: android.widget.FrameLayout? = null
    private var web: WebView? = null
    private var ready = false
    private var frameInFlight = false
    private val framePump = object : Runnable {
        override fun run() {
            if (destroyed || !ready) return
            val view = web ?: return
            // A service-owned overlay needs its own clock. Background Activity
            // visibility / requestAnimationFrame throttling must not freeze it.
            if (getSystemService(PowerManager::class.java).isInteractive && view.visibility == View.VISIBLE && !frameInFlight) {
                frameInFlight = true
                view.evaluateJavascript("window.verdureCall?.desktopFrame()") {
                    frameInFlight = false
                    if (!destroyed) view.invalidate()
                }
            }
            handler.postDelayed(this, 40)
        }
    }
    private var chatWindow: LinearLayout? = null
    private var chatText: TextView? = null
    private var chatSend: Button? = null
    private var chatScroll: ScrollView? = null
    private var suggestionContainer: LinearLayout? = null
    private var suggestedAction: DesktopPetChat.SuggestedAction? = null
    private var reviewingTravelSuggestion = false
    private var perceptionStatus: TextView? = null
    private var watchButton: Button? = null
    private var wakeButton: Button? = null
    private var wakeReady = false
    private var lastHeard = ""
    private var lastFeatureStatus = ""
    private var capturing = false
    private var voicePlayer: MediaPlayer? = null
    private var voiceFile: File? = null
    private var audioFocus: AudioFocusRequest? = null
    private var destroyed = false
    private var lastCaption = "你好呀，我是大肥鱼，今天想聊些什么？"
    private fun petName(): String = if (currentCharacter == "miaoban") "喵伴" else "大肥鱼"
    private fun welcomeGreeting(): String = "你好呀，我是${petName()}，今天想聊些什么？"
    private var screenCapture: PetScreenCapture? = null
    private var watchEnabled = false
    private var wakeVoice: DesktopWakeVoice? = null
    private var wakeEnabled = false
    private var proactiveRequest = false
    private var lastScreenHash = ""
    private val watchTimer = object : Runnable {
        override fun run() {
            if (destroyed || !watchEnabled) return
            if (!chat.busy && !capturing && voicePlayer == null && chatWindow == null) {
                val frame = screenCapture?.frame()
                if (frame != null) {
                    val hash = java.security.MessageDigest.getInstance("SHA-256").digest(frame).joinToString("") { "%02x".format(it) }
                    if (hash != lastScreenHash) {
                        lastScreenHash = hash
                        sendDesktopMessage("【用户已开启主动陪看】请根据当前屏幕真正可见的文章、视频画面或字幕，自然地和我讨论一两句。不要把桌宠本身当成视频内容，不要声称听到了原声；不清楚就直说。", frame, true)
                    }
                }
            }
            handler.postDelayed(this, 45000 + kotlin.random.Random.nextLong(20000))
        }
    }
    private val chat by lazy { DesktopPetChat { reply, error -> onChatReply(reply, error) }.also { it.configure(chatSession) } }
    private val prefs by lazy { getSharedPreferences("desktop_pet", MODE_PRIVATE) }
    private var downX = 0f; private var downY = 0f
    private var lastX = 0f; private var lastY = 0f; private var lastAt = 0L
    private var startX = 0; private var startY = 0
    private var moved = false; private var stroking = false
    private var downAt = 0L
    private var lastTapAt = 0L
    private var scaling = false
    private var pinchStartDist = 0f
    private var scaleStartDp = 160f
    private var currentCharacter = ""
    private val lift = Runnable { if (!stroking && !scaling) action("held", 60000) }
    private val longPressMenu = Runnable {
        if (!moved && !scaling && !destroyed) {
            root?.let { showMinimalMenu(it) }
        }
    }
    private val screenReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action == Intent.ACTION_SCREEN_OFF) {
                closeChatPanel(); stopVoice(); stopWatching()
                web?.evaluateJavascript("window.verdureCall?.setDesktopVisible(false)", null)
                web?.onPause(); web?.visibility = View.INVISIBLE
                handler.removeCallbacks(framePump)
            } else {
                web?.visibility = View.VISIBLE; web?.onResume()
                web?.evaluateJavascript("window.verdureCall?.setDesktopVisible(true)", null)
                handler.removeCallbacks(framePump); handler.post(framePump)
            }
        }
    }
    override fun onBind(intent: Intent?) = null
    override fun onCreate() {
        super.onCreate()
        instance = this
        updateForeground()
    }
    private fun updateForeground() {
        updatePerceptionStatus()
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("desktop_pet", "喵伴桌宠", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val stop = PendingIntent.getService(this, 1, Intent(this, DesktopPetService::class.java).setAction("stop"), PendingIntent.FLAG_IMMUTABLE)
        val notification = Notification.Builder(this, "desktop_pet")
            .setSmallIcon(android.R.drawable.ic_menu_myplaces).setContentTitle("${petName()}桌宠正在陪伴你")
            .setContentText("陪看${if (watchEnabled) "已开启" else "关闭"} · 语音${if (wakeReady) "监听中" else if (wakeEnabled) "加载中" else "关闭"} · 长按桌宠切换")
            .setContentIntent(open).setOngoing(true).addAction(Notification.Action.Builder(null, "关闭桌宠", stop).build()).build()
        var types = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        if (watchEnabled) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
        if (wakeEnabled && Build.VERSION.SDK_INT >= 30) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
        startForeground(7301, notification, types)
    }
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == "stop" || !Settings.canDrawOverlays(this)) { stopSelf(); return START_NOT_STICKY }
        try {
            if (root == null) createOverlay() else applyConfig()
            when(intent?.action) {
                "watch_start" -> {
                    val data = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra("projection_data", Intent::class.java) else @Suppress("DEPRECATION") intent.getParcelableExtra<Intent>("projection_data")
                    if (data != null) {
                        stopWatching(); watchEnabled = true; updateForeground()
                        screenCapture = PetScreenCapture(this, data, { android.graphics.Rect(params.x, params.y, params.x + params.width, params.y + params.height) }) {
                            screenCapture = null; watchEnabled = false; handler.removeCallbacks(watchTimer)
                            if (!destroyed) { updateForeground(); status("屏幕共享已停止") }
                        }
                        lastScreenHash = ""; handler.postDelayed(watchTimer, 8000)
                        status("陪看已开启，会间隔讨论当前画面；锁屏停止共享")
                    }
                }
                "voice_start" -> {
                    stopWake(); wakeEnabled = true; updateForeground(); status("正在加载本地中文唤醒模型…")
                    val listener = DesktopWakeVoice(this, {
                        runCatching {
                            val tone = android.media.ToneGenerator(AudioManager.STREAM_NOTIFICATION, 65)
                            tone.startTone(android.media.ToneGenerator.TONE_PROP_ACK, 180)
                            handler.postDelayed({ tone.release() }, 400)
                        }
                        action("nod"); chatState("listening", "smile"); status("我在，请说。说“停止聊天”可回到待唤醒")
                    }, { text ->
                        sendWithCurrentScreen(text)
                    }, { error -> status(error); stopWake() }, { heard ->
                        if (lastHeard != heard) { lastHeard = heard; updatePerceptionStatus() }
                    })
                    wakeVoice = listener
                    listener.start { if (!destroyed && wakeVoice === listener) { wakeReady = true; updateForeground(); status("本地唤醒正在监听，请说“你好喵伴”") } }
                }
            }
        }
        catch (e: Exception) {
            if (root == null) { Toast.makeText(this, "桌宠无法显示：${e.message}", Toast.LENGTH_LONG).show(); stopSelf() }
            else {
                if (intent?.action == "watch_start") stopWatching()
                if (intent?.action == "voice_start") stopWake()
                status("${if (intent?.action == "watch_start") "屏幕陪看" else "语音唤醒"}未能开启：${e.message}")
            }
        }
        // User explicitly starts again if the OS terminates the process.
        return START_NOT_STICKY
    }
    private fun dp(value: Int) = (value * resources.displayMetrics.density).roundToInt()
    private fun createOverlay() {
        wm = getSystemService(WindowManager::class.java)
        val savedSize = prefs.getInt("size", 200).let { if (it in listOf(160, 200, 240)) it else 160 }
        params = WindowManager.LayoutParams(dp(savedSize), dp(savedSize),
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS or
                WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED,
            PixelFormat.TRANSLUCENT).apply {
            gravity = Gravity.TOP or Gravity.LEFT
            x = prefs.getInt("x", 16); y = prefs.getInt("y", dp(260))
        }
        val container = FrameLayout(this)
        val view = WebView(this)
        web = view
        view.setBackgroundColor(Color.TRANSPARENT)
        view.settings.apply {
            javaScriptEnabled = true; domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false
            allowFileAccess = false; allowContentAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
        }
        view.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?) = true
            override fun shouldInterceptRequest(view: WebView?, request: WebResourceRequest): WebResourceResponse {
                val uri = request.url
                val path = uri.path?.removePrefix("/") ?: ""
                if (uri.scheme != "https" || uri.host != "pet.miaoban.local" || path.contains("..") || path.contains('\\')) return missing()
                return try {
                    val mime = when (path.substringAfterLast('.')) {
                        "html" -> "text/html"; "js" -> "application/javascript"; "webp" -> "image/webp"
                        "webm" -> "video/webm"
                        "png" -> "image/png"; "css" -> "text/css"; else -> "application/octet-stream"
                    }
                    val assetPath = if (path.startsWith("whale_pet/")) {
                        "flutter_assets/assets/$path"
                    } else {
                        "flutter_assets/assets/verdure_studio/$path"
                    }
                    WebResourceResponse(mime, "UTF-8", assets.open(assetPath))
                } catch (_: Exception) { missing() }
            }
            override fun onPageFinished(view: WebView?, url: String?) {
                ready = true; frameInFlight = false; applyConfig()
                val visible = getSystemService(PowerManager::class.java).isInteractive
                view?.evaluateJavascript("window.verdureCall?.setDesktopVisible($visible)", null)
                handler.removeCallbacks(framePump)
                if (visible) { view?.onResume(); handler.post(framePump) }
            }
        }
        // Only bundled trusted assets are loaded. No camera, microphone or network access is granted.
        view.setOnTouchListener { _, event ->
            touch(event)
            true
        }
        container.addView(view, FrameLayout.LayoutParams(-1, -1))
        root = container
        clampPosition(); wm.addView(container, params)
        val filter = IntentFilter().apply { addAction(Intent.ACTION_SCREEN_OFF); addAction(Intent.ACTION_SCREEN_ON) }
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(screenReceiver, filter, RECEIVER_NOT_EXPORTED)
        else registerReceiver(screenReceiver, filter)
        val cfg = try { JSONObject(prefs.getString("config", "{}") ?: "{}") } catch (_: Exception) { JSONObject() }
        val character = cfg.optString("character", "dafeiyu")
        currentCharacter = character
        chat.setCharacter(character)
        lastCaption = welcomeGreeting()
        updateForeground()
        val requestedSize = cfg.optInt("size", 160).coerceIn(96, 280)
        params.width = dp(requestedSize)
        params.height = dp(requestedSize)
        clampPosition()
        try { wm.updateViewLayout(container, params) } catch (_: Exception) {}
        view.loadUrl(if (character == "dafeiyu") ORIGIN + "whale_pet/whale.html" else ORIGIN + "call.html?desktop=1&nativeClock=1")
    }
    private fun missing() = WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", emptyMap(), ByteArrayInputStream(byteArrayOf()))
    private fun applyConfig() {
        val configObj = try { JSONObject(prefs.getString("config", "{}") ?: "{}") } catch (_: Exception) { JSONObject() }
        val character = configObj.optString("character", "dafeiyu")
        val requestedSize = configObj.optInt("size", 160).coerceIn(96, 280)
        val nextPx = dp(requestedSize)
        if (root != null && (params.width != nextPx || params.height != nextPx)) {
            params.width = nextPx
            params.height = nextPx
            clampPosition()
            root?.let { runCatching { wm.updateViewLayout(it, params) } }
        }
        if (character != currentCharacter) {
            currentCharacter = character
            chat.setCharacter(character)
            lastCaption = welcomeGreeting()
            chatText?.text = lastCaption
            updateForeground()
            if (chatWindow != null) {
                closeChatPanel()
                showChatPanel()
            }
            ready = false
            web?.loadUrl(if (character == "dafeiyu") ORIGIN + "whale_pet/whale.html" else ORIGIN + "call.html?desktop=1&nativeClock=1")
            return
        }
        if (ready) {
            val config = configObj.toString()
            web?.evaluateJavascript("window.verdureCall?.configure($config)", null)
            web?.evaluateJavascript("window.verdureCall?.setAutoMotion(${prefs.getBoolean("autoMotion", true)})", null)
        }
    }
    private fun action(name: String, duration: Int = 2200) {
        web?.evaluateJavascript("window.verdureCall?.interact(${JSONObject.quote(name)},$duration)", null)
        if (name == "held") {
            web?.evaluateJavascript("window.whalePet?.setDragging(true)", null)
        } else {
            web?.evaluateJavascript("window.whalePet?.setDragging(false); window.whalePet?.interact();", null)
        }
    }
    private fun clampPosition() {
        val width: Int; val height: Int; var top = dp(26); var bottom = dp(28)
        if (Build.VERSION.SDK_INT >= 30) {
            val metrics = wm.currentWindowMetrics
            width = metrics.bounds.width(); height = metrics.bounds.height()
            val insets = metrics.windowInsets.getInsetsIgnoringVisibility(WindowInsets.Type.systemBars())
            top = insets.top; bottom = insets.bottom
        } else {
            width = resources.displayMetrics.widthPixels; height = resources.displayMetrics.heightPixels
        }
        val bleedX = params.width / 5
        val bleedY = params.height / 5
        params.x = params.x.coerceIn(-bleedX, max(-bleedX, width - params.width + bleedX))
        params.y = params.y.coerceIn(top - bleedY, max(top - bleedY, height - bottom - params.height + bleedY))
    }
    private fun resizeByDelta(deltaDp: Int) {
        val currentDp = (params.width / resources.displayMetrics.density).roundToInt()
        val nextDp = (currentDp + deltaDp).coerceIn(96, 280)
        val nextPx = dp(nextDp)
        val cx = params.x + params.width / 2
        val cy = params.y + params.height / 2
        params.width = nextPx
        params.height = nextPx
        params.x = cx - nextPx / 2
        params.y = cy - nextPx / 2
        clampPosition()
        root?.let { runCatching { wm.updateViewLayout(it, params) } }
        val cfg = try { JSONObject(prefs.getString("config", "{}") ?: "{}") } catch (_: Exception) { JSONObject() }
        cfg.put("size", nextDp)
        prefs.edit().putString("config", cfg.toString()).putInt("x", params.x).putInt("y", params.y).apply()
    }
    private fun showMinimalMenu(anchor: View) {
        val cfg = try { JSONObject(prefs.getString("config", "{}") ?: "{}") } catch (_: Exception) { JSONObject() }
        val isWhale = cfg.optString("character", "dafeiyu") == "dafeiyu"
        val popup = PopupMenu(ContextThemeWrapper(this, android.R.style.Theme_Material_Light), anchor)
        popup.menu.add(0, 1, 0, if (isWhale) "切换为 3D 喵伴" else "切换为大肥鱼（Q 版）")
        popup.menu.add(0, 2, 1, if (watchEnabled) "关闭屏幕陪看" else "开启屏幕陪看")
        popup.menu.add(0, 3, 2, if (wakeEnabled) "关闭语音对话" else "开启语音对话")
        popup.menu.add(0, 4, 3, "放大一点")
        popup.menu.add(0, 5, 4, "缩小一点")
        popup.menu.add(0, 6, 5, "关闭桌宠")
        popup.setOnMenuItemClickListener { item ->
            when (item.itemId) {
                1 -> {
                    val next = if (isWhale) "miaoban" else "dafeiyu"
                    cfg.put("character", next)
                    prefs.edit().putString("config", cfg.toString()).apply()
                    applyConfig()
                    true
                }
                2 -> { if (watchEnabled) { stopWatching(); status("已关闭屏幕陪看") } else requestFeature("watch"); true }
                3 -> { if (wakeEnabled) { stopWake(); status("已关闭语音对话") } else requestFeature("voice"); true }
                4 -> { resizeByDelta(36); true }
                5 -> { resizeByDelta(-36); true }
                6 -> { stopSelf(); true }
                else -> false
            }
        }
        popup.show()
    }
    private fun pointerDist(e: MotionEvent): Float {
        if (e.pointerCount < 2) return 0f
        val dx = e.getX(0) - e.getX(1)
        val dy = e.getY(0) - e.getY(1)
        return hypot(dx, dy)
    }
    private fun touch(e: MotionEvent) {
        when(e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                scaling = false
                downX = e.rawX; downY = e.rawY; lastX = downX; lastY = downY
                startX = params.x; startY = params.y; moved = false; stroking = false
                downAt = SystemClock.uptimeMillis(); lastAt = downAt
                handler.postDelayed(lift, 260)
                handler.postDelayed(longPressMenu, 650)
            }
            MotionEvent.ACTION_POINTER_DOWN -> {
                if (e.pointerCount >= 2) {
                    val dist = pointerDist(e)
                    if (dist > dp(12)) {
                        scaling = true
                        moved = true
                        pinchStartDist = dist
                        scaleStartDp = params.width / resources.displayMetrics.density
                        handler.removeCallbacks(lift)
                        handler.removeCallbacks(longPressMenu)
                    }
                }
            }
            MotionEvent.ACTION_MOVE -> {
                if (scaling && e.pointerCount >= 2 && pinchStartDist > 1f) {
                    val dist = pointerDist(e)
                    if (dist > dp(10)) {
                        val factor = dist / pinchStartDist
                        val nextDp = (scaleStartDp * factor).coerceIn(96f, 280f)
                        val nextPx = dp(nextDp.roundToInt())
                        val cx = params.x + params.width / 2
                        val cy = params.y + params.height / 2
                        params.width = nextPx
                        params.height = nextPx
                        params.x = cx - nextPx / 2
                        params.y = cy - nextPx / 2
                        clampPosition()
                        root?.let { runCatching { wm.updateViewLayout(it, params) } }
                    }
                    return
                }
                if (scaling) return
                val dx = e.rawX - downX; val dy = e.rawY - downY
                val now = SystemClock.uptimeMillis()
                if (hypot(dx, dy) > dp(9)) {
                    moved = true
                    handler.removeCallbacks(longPressMenu)
                }
                if (moved) {
                    stroking = false; handler.removeCallbacks(lift)
                    params.x = startX + dx.roundToInt(); params.y = startY + dy.roundToInt()
                    clampPosition(); root?.let { wm.updateViewLayout(it, params) }
                    val speed = hypot(e.rawX-lastX, e.rawY-lastY) / max(16L, now-lastAt) / resources.displayMetrics.density
                    action(if (speed > 1.7f) "shaken" else "held", 60000)
                }
                lastX = e.rawX; lastY = e.rawY; lastAt = now
            }
            MotionEvent.ACTION_POINTER_UP -> {
                if (scaling && e.pointerCount <= 2) {
                    val finalDp = (params.width / resources.displayMetrics.density).roundToInt().coerceIn(96, 280)
                    val cfg = try { JSONObject(prefs.getString("config", "{}") ?: "{}") } catch (_: Exception) { JSONObject() }
                    cfg.put("size", finalDp)
                    prefs.edit().putString("config", cfg.toString()).putInt("x", params.x).putInt("y", params.y).apply()
                }
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                handler.removeCallbacks(lift)
                handler.removeCallbacks(longPressMenu)
                if (scaling) {
                    scaling = false
                    return
                }
                val heldMs = SystemClock.uptimeMillis() - downAt
                if (e.actionMasked == MotionEvent.ACTION_CANCEL) action("recover")
                else if (moved) action("recover")
                else if (heldMs < 620) {
                    val now = SystemClock.uptimeMillis()
                    if (now - lastTapAt < 320) {
                        lastTapAt = 0L
                        if (chatWindow == null) showChatPanel() else closeChatPanel()
                    } else {
                        lastTapAt = now
                        action("nod")
                    }
                }
                prefs.edit().putInt("x", params.x).putInt("y", params.y).apply()
            }
        }
    }
    private fun chatState(state: String, emotion: String) {
        val json = JSONObject().put("callState", state).put("emotion", emotion).put("energy", if (state == "speaking") .45 else 0)
        web?.evaluateJavascript("window.verdureCall?.setState($json)", null)
    }
    private fun status(message: String) {
        lastFeatureStatus = message
        updatePerceptionStatus()
        Toast.makeText(this, message, Toast.LENGTH_LONG).show()
    }
    private fun requestFeature(feature: String) {
        startActivity(Intent(this, PetConsentActivity::class.java).putExtra("feature", feature).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
    private fun stopWatching() {
        handler.removeCallbacks(watchTimer)
        val capture = screenCapture; screenCapture = null; watchEnabled = false; capture?.close()
        clearSuggestion()
        if (!destroyed) updateForeground()
    }
    private fun stopWake() {
        val voice = wakeVoice; wakeVoice = null; wakeEnabled = false; wakeReady = false; lastHeard = ""; voice?.close()
        if (!destroyed) updateForeground()
    }
    private fun updatePerceptionStatus() {
        perceptionStatus?.text = "屏幕：${if (watchEnabled) "已共享" else "未共享（只聊文字）"} · 语音：${if (wakeReady) "监听中" else if (wakeEnabled) "加载模型中" else "未开启"}" +
            (if (lastHeard.isNotBlank()) "\n$lastHeard" else "") +
            (if (lastFeatureStatus.isNotBlank()) "\n$lastFeatureStatus" else "")
        watchButton?.text = if (watchEnabled) "关闭陪看" else "开启陪看"
        wakeButton?.text = if (wakeEnabled) "关闭唤醒" else "开启唤醒"
    }
    private fun sendWithCurrentScreen(text: String): Boolean {
        if (chat.busy || capturing) { status("${petName()}正在处理，请稍等"); return false }
        val capture = screenCapture
        if (!watchEnabled || capture == null) {
            if (Regex("屏幕|我.*在看|看到我").containsMatchIn(text)) {
                status("尚未共享屏幕。请点击“开启陪看”并确认系统授权，再发送这个问题。")
                return false
            }
            return sendDesktopMessage(text)
        }
        capturing = true; chatSend?.isEnabled = false
        getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(chatWindow?.windowToken, 0)
        // Hide our entire chat, not only the small pet: otherwise the model
        // sees its own transcript covering the article the user is reading.
        chatWindow?.visibility = View.INVISIBLE; root?.visibility = View.INVISIBLE
        val since = SystemClock.elapsedRealtime()
        capture.requestFreshFrame()
        fun restore() {
            capturing = false
            chatWindow?.visibility = View.VISIBLE
            if (getSystemService(PowerManager::class.java).isInteractive) root?.visibility = View.VISIBLE
            chatSend?.isEnabled = !chat.busy
        }
        fun poll() {
            if (destroyed) return
            if (!watchEnabled || screenCapture !== capture) { restore(); status("屏幕共享已停止，请重新开启陪看"); return }
            val image = capture.frameAfter(since)
            if (image != null) {
                restore()
                lastFeatureStatus = "本次已附带当前屏幕画面"; updatePerceptionStatus()
                sendDesktopMessage(text, image)
            } else if (SystemClock.elapsedRealtime() - since >= 3000) {
                restore(); status("未获得可读画面，请确认共享整个屏幕；受保护内容可能无法读取。此次未发送纯文字替代。")
            } else handler.postDelayed({ poll() }, 100)
        }
        handler.postDelayed({ poll() }, 400)
        return true
    }
    private fun sendDesktopMessage(text: String, screen: ByteArray? = null, proactive: Boolean = false): Boolean {
        if (chat.busy) { if (!proactive) status("${petName()}正在回答，请稍等"); return false }
        stopVoice()
        if (!chat.send(text, screen)) return false
        clearSuggestion()
        proactiveRequest = proactive
        lastCaption = (lastCaption + if (proactive) "\n\n【陪看当前内容】" else "\n\n你：$text").takeLast(12000)
        chatText?.text = lastCaption + "\n\n${petName()}正在思考…"; chatSend?.isEnabled = false
        wakeVoice?.pause(true); chatState("thinking", "thinking")
        return true
    }

    private fun clearSuggestion() {
        suggestedAction = null
        reviewingTravelSuggestion = false
        chat.dismissSuggestion()
        renderSuggestion()
    }

    private fun renderSuggestion() {
        val card = suggestionContainer ?: return
        card.removeAllViews()
        val action = suggestedAction
        card.visibility = if (action == null) View.GONE else View.VISIBLE
        if (action == null) return
        val (title, label) = when (action.route) {
            DesktopPetChat.ActionRoute.TRAVEL -> "旅行规划" to
                if (reviewingTravelSuggestion) "确认生成行程" else "查看规划建议"
            DesktopPetChat.ActionRoute.REMINDER -> "待办草稿" to "生成待办草稿"
            DesktopPetChat.ActionRoute.MEMORY -> "记忆检索" to "搜索我的记忆"
        }
        card.addView(TextView(this).apply {
            text = "喵伴建议 · $title"
            setTextColor(0xFF9DE5D9.toInt()); textSize = 13f
        })
        val details = if (reviewingTravelSuggestion) "\n确认后会查询地图并生成行程。" else ""
        card.addView(TextView(this).apply {
            text = action.text + details
            setTextColor(0xFFE6F0F5.toInt()); textSize = 14f
            setPadding(0, dp(4), 0, dp(4))
        })
        val controls = LinearLayout(this)
        controls.addView(Button(this).apply {
            text = label
            setOnClickListener {
                if (suggestedAction !== action || !watchEnabled || chat.busy || capturing) {
                    return@setOnClickListener
                }
                if (action.route == DesktopPetChat.ActionRoute.TRAVEL && !reviewingTravelSuggestion) {
                    reviewingTravelSuggestion = true
                    renderSuggestion()
                    revealLatestChat()
                } else submitSuggestion(action)
            }
        }, LinearLayout.LayoutParams(0, -2, 1f))
        controls.addView(Button(this).apply {
            text = "忽略"
            setOnClickListener { clearSuggestion() }
        })
        card.addView(controls)
    }

    private fun revealLatestChat() {
        chatScroll?.let { scroll ->
            scroll.post { scroll.smoothScrollTo(0, scroll.getChildAt(0).height) }
        }
    }

    private fun submitSuggestion(action: DesktopPetChat.SuggestedAction) {
        val accepted = chat.submitSuggestion(action) { success ->
            if (destroyed) return@submitSuggestion
            chatSend?.isEnabled = true
            wakeVoice?.pause(false)
            val message = if (!success) {
                "未收到提交确认，请在 App 中查看已有任务。"
            } else when (action.route) {
                DesktopPetChat.ActionRoute.TRAVEL -> "行程已提交，到 App 的「喵伴旅行」查看进度。"
                DesktopPetChat.ActionRoute.REMINDER -> "草稿任务已提交，到 App 的「任务中心」查看并确认待办。"
                DesktopPetChat.ActionRoute.MEMORY -> "检索已提交，到 App 的「任务中心」查看结果。"
            }
            lastCaption = (lastCaption + "\n\n$message").takeLast(12000)
            chatText?.text = lastCaption
            revealLatestChat()
            if (chatWindow == null) status(message)
        }
        if (accepted) {
            clearSuggestion()
            chatSend?.isEnabled = false
            wakeVoice?.pause(true)
            chatText?.text = lastCaption + "\n\n正在提交…"
            revealLatestChat()
        }
    }

    private fun showChatPanel() {
        if (chatWindow != null) return
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(dp(12), dp(8), dp(12), dp(10))
            background = android.graphics.drawable.GradientDrawable().apply { setColor(0xF51C3042.toInt()); cornerRadius = dp(16).toFloat() }
        }
        val title = LinearLayout(this)
        title.addView(TextView(this).apply { text = "${petName()} · 桌面聊天"; setTextColor(Color.WHITE); textSize = 16f }, LinearLayout.LayoutParams(0, dp(40), 1f))
        title.addView(Button(this).apply { text = "收起"; setOnClickListener { closeChatPanel() } })
        panel.addView(title)
        perceptionStatus = TextView(this).apply { textSize = 12f; setTextColor(0xFF9DE5D9.toInt()); setPadding(dp(4), 0, dp(4), dp(4)) }
        panel.addView(perceptionStatus)
        val features = LinearLayout(this)
        watchButton = Button(this).apply { setOnClickListener { if (watchEnabled) stopWatching() else requestFeature("watch") } }
        wakeButton = Button(this).apply { setOnClickListener { if (wakeEnabled) stopWake() else requestFeature("voice") } }
        features.addView(watchButton, LinearLayout.LayoutParams(0, dp(44), 1f))
        features.addView(wakeButton, LinearLayout.LayoutParams(0, dp(44), 1f))
        panel.addView(features)
        updatePerceptionStatus()
        val transcript = TextView(this).apply {
            text = lastCaption
            textSize = 15f; setTextColor(0xFFE6F0F5.toInt()); setPadding(dp(4), dp(8), dp(4), dp(8))
            setTextIsSelectable(true)
        }
        val chatContent = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(transcript)
        }
        suggestionContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(8), dp(8), dp(8), dp(4))
            background = android.graphics.drawable.GradientDrawable().apply {
                setColor(0xFF274557.toInt())
                cornerRadius = dp(10).toFloat()
            }
            chatContent.addView(this)
        }
        val scroll = ScrollView(this).apply { addView(chatContent) }
        chatScroll = scroll
        panel.addView(scroll, LinearLayout.LayoutParams(-1, dp(135)))
        chatText = transcript
        val input = EditText(this).apply {
            hint = "和${petName()}说说话…"; setTextColor(Color.WHITE); setHintTextColor(0xFF9DB0BD.toInt())
            maxLines = 3; filters = arrayOf(android.text.InputFilter.LengthFilter(2000))
        }
        panel.addView(input, LinearLayout.LayoutParams(-1, dp(58)))
        val row = LinearLayout(this)
        val voiceToggle = CheckBox(this).apply {
            text = "语音播报"; setTextColor(Color.WHITE); isChecked = prefs.getBoolean("speakReplies", true)
            setOnCheckedChangeListener { _, enabled -> prefs.edit().putBoolean("speakReplies", enabled).apply(); if (!enabled) stopVoice() }
        }
        row.addView(voiceToggle, LinearLayout.LayoutParams(0, dp(48), 1f))
        val send = Button(this).apply { text = "发送"; isEnabled = !chat.busy }
        send.setOnClickListener {
            val text = input.text.toString().trim()
            if (text.isNotEmpty()) {
                if (sendWithCurrentScreen(text)) {
                    input.text.clear()
                    getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(input.windowToken, 0)
                }
            }
        }
        chatSend = send; row.addView(send); panel.addView(row)
        panel.isFocusableInTouchMode = true
        panel.setOnKeyListener { _, code, event ->
            if (code == KeyEvent.KEYCODE_BACK && event.action == KeyEvent.ACTION_UP) { closeChatPanel(); true } else false
        }
        val screen = resources.displayMetrics
        val layout = WindowManager.LayoutParams(min(dp(340), screen.widthPixels - dp(16)), -2,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY, WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
            PixelFormat.TRANSLUCENT).apply {
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL; y = dp(60)
            softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
        }
        chatWindow = panel
        try {
            wm.addView(panel, layout)
            renderSuggestion()
            revealLatestChat()
        }
        catch (_: Exception) { chatWindow = null; Toast.makeText(this, "聊天窗口无法显示，请检查悬浮权限", Toast.LENGTH_LONG).show() }
    }
    private fun closeChatPanel() {
        chatWindow?.let {
            getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(it.windowToken, 0)
            try { wm.removeView(it) } catch (_: Exception) { }
        }
        chatWindow = null; chatText = null; chatSend = null
        chatScroll = null; suggestionContainer = null
        perceptionStatus = null; watchButton = null; wakeButton = null
    }
    private fun onChatReply(reply: DesktopPetChat.Reply?, error: String?) {
        if (destroyed) return
        chatSend?.isEnabled = true
        wakeVoice?.keepConversation(); wakeVoice?.pause(false)
        if (proactiveRequest && !watchEnabled) { proactiveRequest = false; chatState("listening", "smile"); return }
        proactiveRequest = false
        if (error != null) {
            lastCaption = (lastCaption + "\n\n$error").takeLast(12000)
            chatText?.text = lastCaption; chatState("listening", "question")
            revealLatestChat()
            if (chatWindow == null) Toast.makeText(this, error, Toast.LENGTH_LONG).show()
            return
        }
        if (reply == null) return
        lastCaption = (lastCaption + "\n\n${petName()}：${reply.text}" + if (reply.audioError) "\n\n本次语音加载失败，文字回复已保留" else "").takeLast(12000)
        chatText?.text = lastCaption
        if (watchEnabled) suggestedAction = reply.suggestion else chat.dismissSuggestion()
        renderSuggestion()
        revealLatestChat()
        if (chatWindow == null) Toast.makeText(this, reply.text.take(100), Toast.LENGTH_LONG).show()
        chatState("listening", reply.emotion)
        handler.postDelayed({ if (!destroyed && !chat.busy && voicePlayer == null) chatState("listening", "smile") }, 3500)
        if (reply.audio != null && prefs.getBoolean("speakReplies", true)) playVoice(reply.audio, reply.emotion)
    }
    private fun playVoice(audio: ByteArray, emotion: String) {
        stopVoice()
        if (!getSystemService(android.os.PowerManager::class.java).isInteractive) return
        try {
            val attributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()
            val manager = getSystemService(AudioManager::class.java)
            val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(attributes)
                .setOnAudioFocusChangeListener { change -> if (change < 0) { stopVoice(); chatState("listening", "smile") } }.build()
            audioFocus = focus
            if (manager.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) throw IllegalStateException("音频被其他应用占用")
            val file = File.createTempFile("desktop_reply_", ".wav", cacheDir); voiceFile = file; file.writeBytes(audio)
            val player = MediaPlayer(); voicePlayer = player
            wakeVoice?.pause(true)
            player.setAudioAttributes(attributes); player.setDataSource(file.path)
            player.setOnPreparedListener { if (!destroyed && voicePlayer === it) { chatState("speaking", emotion); it.start() } }
            player.setOnCompletionListener { if (voicePlayer === it) { stopVoice(); chatState("listening", "smile") } }
            player.setOnErrorListener { failed, _, _ -> if (voicePlayer === failed) { stopVoice(); chatState("listening", "smile"); chatText?.append("\n语音播放失败，可继续阅读文字") }; true }
            player.prepareAsync()
        } catch (_: Exception) { stopVoice(); chatText?.append("\n语音暂时无法播放，可继续阅读文字") }
    }
    private fun stopVoice() {
        voicePlayer?.release(); voicePlayer = null
        voiceFile?.delete(); voiceFile = null
        audioFocus?.let { getSystemService(AudioManager::class.java).abandonAudioFocusRequest(it) }; audioFocus = null
        if (!destroyed) { wakeVoice?.keepConversation(); wakeVoice?.pause(chat.busy) }
    }
    private fun showMenu(anchor: View) {
        val popup = PopupMenu(this, anchor)
        listOf("小号 · 160", "中号 · 200", "大号 · 240", "躺下休息", "站起来", "回 App 换肤 / 拆零件", "关闭桌宠", "陪我聊天", "自动动作", "立即自动表演", if(watchEnabled) "停止屏幕陪看" else "开启屏幕陪看", if(wakeEnabled) "关闭语音唤醒" else "开启你好喵伴唤醒", "讨论当前屏幕").forEachIndexed { i, label -> popup.menu.add(0, i, i, label) }
        popup.menu.findItem(8).isCheckable = true
        popup.menu.findItem(8).isChecked = prefs.getBoolean("autoMotion", true)
        val motions = popup.menu.addSubMenu("表演一个动作")
        listOf("nod" to "点头问好", "lookAround" to "左顾右盼", "tilt" to "歪头好奇", "stretch" to "伸个懒腰", "kick" to "踢踢脚", "stomp" to "跺脚", "bounce" to "开心蹦跳", "turn" to "左右转身", "walk" to "踏步散步", "shakeHead" to "摇头", "yawn" to "打哈欠", "dance" to "跳舞").forEachIndexed { i, item -> motions.add(0, 20+i, i, item.second) }
        popup.setOnMenuItemClickListener {
            when(it.itemId) {
                0, 1, 2 -> {
                    val size = listOf(160, 200, 240)[it.itemId]
                    params.width = dp(size); params.height = dp(size * 4 / 3)
                    prefs.edit().putInt("size", size).apply(); clampPosition()
                    root?.let { view -> wm.updateViewLayout(view, params) }
                }
                3 -> action("lying", 60000)
                4 -> action("recover")
                5 -> startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP))
                6 -> stopSelf()
                7 -> showChatPanel()
                8 -> {
                    val enabled = !prefs.getBoolean("autoMotion", true)
                    prefs.edit().putBoolean("autoMotion", enabled).apply()
                    web?.evaluateJavascript("window.verdureCall?.setAutoMotion($enabled)", null)
                }
                9 -> {
                    prefs.edit().putBoolean("autoMotion", true).apply()
                    web?.evaluateJavascript("window.verdureCall?.restartAutoMotion()", null)
                }
                10 -> if (watchEnabled) stopWatching() else requestFeature("watch")
                11 -> if (wakeEnabled) stopWake() else requestFeature("voice")
                12 -> {
                    if (!watchEnabled) status("请先点击“开启屏幕陪看”并确认系统授权")
                    else sendWithCurrentScreen("请和我讨论当前屏幕里可见的内容，简短说说你看到了什么。")
                }
                in 20..31 -> action(listOf("nod", "lookAround", "tilt", "stretch", "kick", "stomp", "bounce", "turn", "walk", "shakeHead", "yawn", "dance")[it.itemId-20], 3300)
            }; true
        }
        popup.show()
    }
    override fun onConfigurationChanged(newConfig: android.content.res.Configuration) {
        super.onConfigurationChanged(newConfig)
        closeChatPanel()
        if (root != null) { clampPosition(); wm.updateViewLayout(root, params) }
    }
    override fun onDestroy() {
        destroyed = true; stopWatching(); stopWake(); closeChatPanel(); stopVoice(); chat.close()
        handler.removeCallbacksAndMessages(null)
        try { unregisterReceiver(screenReceiver) } catch (_: Exception) { }
        web?.evaluateJavascript("window.verdureCall?.dispose()", null)
        root?.let { try { wm.removeView(it) } catch (_: Exception) { } }
        web?.destroy(); web = null; root = null; ready = false
        instance = null; stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }
}
