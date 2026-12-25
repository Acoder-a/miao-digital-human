package cn.miaoban.miaoban_app

import android.Manifest
import android.app.*
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.*
import android.graphics.drawable.AnimatedImageDrawable
import android.graphics.drawable.GradientDrawable
import android.media.MediaRecorder
import android.os.*
import android.provider.Settings
import android.view.*
import android.widget.*
import androidx.core.content.ContextCompat
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * 后台快捷录音前台服务：
 * 1) 快捷键/磁贴触发后在屏幕中央展示大号圆形喵伴 IP（自动/点击切换多种表情）；
 * 2) 下方显示实时计时与大号触屏停止按钮；
 * 3) 停止后自动保存到本地并入队，供 Flutter 端自动写入「录音与导入档案」。
 */
class QuickRecordService : Service() {
    companion object {
        const val ACTION_TOGGLE = "cn.miaoban.miaoban_app.ACTION_TOGGLE_QUICK_RECORD"
        const val ACTION_STOP = "cn.miaoban.miaoban_app.ACTION_STOP_QUICK_RECORD"
        private const val CHANNEL_ID = "miaoban_quick_record"
        private const val NOTIF_ID = 4108
        private const val PREFS = "quick_record"
        private const val KEY_PENDING = "pending_imports"

        @Volatile
        var isRecording: Boolean = false
            private set

        @Volatile
        var currentFilePath: String? = null
            private set

        @Volatile
        var startedAtMs: Long = 0L
            private set

        private val EMOTES = listOf(
            "smile.gif" to "正在认真听你说…",
            "investigate.gif" to "仔细记录重点中…",
            "ponder.gif" to "思考整理中…",
            "laugh.gif" to "开心陪伴录音中…",
            "music.gif" to "捕捉声音细节…",
            "confident.gif" to "放心说，我记着呢…",
            "leisure.gif" to "轻松记录中…",
            "shy.gif" to "认真倾听每一句…",
            "question.gif" to "还有什么想补充的？",
            "badminton.gif" to "元气满满记录中…",
        )

        fun toggle(context: Context) {
            val intent = Intent(context, QuickRecordService::class.java).apply {
                action = ACTION_TOGGLE
            }
            if (isRecording) {
                context.startService(intent)
            } else {
                ContextCompat.startForegroundService(context, intent)
            }
        }

        fun recordingsDir(context: Context): File =
            File(context.filesDir, "quick_recordings").apply { mkdirs() }

        fun listRecordings(context: Context): List<Map<String, Any>> {
            val dir = recordingsDir(context)
            val files = dir.listFiles { f -> f.isFile && f.extension.lowercase() == "m4a" }
                ?.sortedByDescending { it.lastModified() }
                ?: emptyList()
            return files.take(50).map { f ->
                mapOf(
                    "name" to f.name,
                    "path" to f.absolutePath,
                    "size" to f.length(),
                    "modified_ms" to f.lastModified(),
                )
            }
        }

        fun enqueuePendingImport(context: Context, file: File, durationMs: Long, createdAtMs: Long) {
            val prefs = context.getSharedPreferences(PREFS, MODE_PRIVATE)
            val arr = try {
                JSONArray(prefs.getString(KEY_PENDING, "[]") ?: "[]")
            } catch (_: Exception) {
                JSONArray()
            }
            val label = SimpleDateFormat("MM-dd HH:mm", Locale.getDefault()).format(Date(createdAtMs))
            arr.put(
                JSONObject().apply {
                    put("title", "快捷录音 $label")
                    put("path", file.absolutePath)
                    put("bytes", file.length())
                    put("duration_ms", durationMs.coerceAtLeast(1000L))
                    put("created_at_ms", createdAtMs)
                },
            )
            prefs.edit().putString(KEY_PENDING, arr.toString()).apply()
        }

        fun consumePendingImports(context: Context): List<Map<String, Any>> {
            val prefs = context.getSharedPreferences(PREFS, MODE_PRIVATE)
            val raw = prefs.getString(KEY_PENDING, "[]") ?: "[]"
            prefs.edit().putString(KEY_PENDING, "[]").apply()
            val out = mutableListOf<Map<String, Any>>()
            try {
                val arr = JSONArray(raw)
                for (i in 0 until arr.length()) {
                    val obj = arr.optJSONObject(i) ?: continue
                    val path = obj.optString("path", "")
                    if (path.isNotBlank() && File(path).exists()) {
                        out.add(
                            mapOf(
                                "title" to obj.optString("title", "快捷录音"),
                                "path" to path,
                                "bytes" to obj.optLong("bytes", File(path).length()),
                                "duration_ms" to obj.optLong("duration_ms", 1000L),
                                "created_at_ms" to obj.optLong("created_at_ms", System.currentTimeMillis()),
                            ),
                        )
                    }
                }
            } catch (_: Exception) {
            }
            return out
        }
    }

    private val handler = Handler(Looper.getMainLooper())
    private var recorder: MediaRecorder? = null
    private var wm: WindowManager? = null
    private var overlayRoot: View? = null
    private var emoteImage: ImageView? = null
    private var currentAnim: AnimatedImageDrawable? = null
    private var emoteCaption: TextView? = null
    private var timerText: TextView? = null
    private var emoteIndex = 0
    private var tickCount = 0

    private val uiTicker = object : Runnable {
        override fun run() {
            if (!isRecording) return
            val elapsedSec = ((System.currentTimeMillis() - startedAtMs) / 1000L).coerceAtLeast(0L)
            val mm = elapsedSec / 60
            val ss = elapsedSec % 60
            timerText?.text = String.format(Locale.US, "%02d:%02d", mm, ss)
            tickCount++
            if (tickCount % 4 == 0) {
                nextEmote()
            }
            handler.postDelayed(this, 1000L)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> stopRecordingAndSelf()
            ACTION_TOGGLE, null -> {
                if (isRecording) stopRecordingAndSelf() else startRecording()
            }
        }
        return START_NOT_STICKY
    }

    private fun startRecording() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) {
            Toast.makeText(this, "请先在 App 中授予麦克风权限", Toast.LENGTH_SHORT).show()
            stopSelf()
            return
        }
        ensureChannel()
        val notification = buildNotification()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NOTIF_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE,
            )
        } else {
            startForeground(NOTIF_ID, notification)
        }

        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.getDefault()).format(Date())
        val outFile = File(recordingsDir(this), "quick_$stamp.m4a")
        try {
            val mr = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                MediaRecorder(this)
            } else {
                @Suppress("DEPRECATION")
                MediaRecorder()
            }
            mr.setAudioSource(MediaRecorder.AudioSource.MIC)
            mr.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            mr.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            mr.setAudioEncodingBitRate(96000)
            mr.setAudioSamplingRate(44100)
            mr.setOutputFile(outFile.absolutePath)
            mr.prepare()
            mr.start()

            recorder = mr
            isRecording = true
            currentFilePath = outFile.absolutePath
            startedAtMs = System.currentTimeMillis()
            emoteIndex = 0
            tickCount = 0
            vibrate(longArrayOf(0, 55))
            QuickRecordTileService.requestSync(this)
            handler.post {
                showRecordingOverlay()
                handler.removeCallbacks(uiTicker)
                handler.post(uiTicker)
            }
        } catch (e: Exception) {
            outFile.delete()
            releaseRecorder()
            isRecording = false
            currentFilePath = null
            Toast.makeText(this, "录音启动失败：${e.message}", Toast.LENGTH_SHORT).show()
            stopSelf()
        }
    }

    private fun showRecordingOverlay() {
        removeRecordingOverlay()
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "已开始后台录音（授予悬浮窗权限可弹出大圆形喵伴界面）", Toast.LENGTH_LONG).show()
            return
        }
        val dm = resources.displayMetrics
        fun dp(v: Int) = (v * dm.density).toInt()

        val root = FrameLayout(this).apply {
            setBackgroundColor(Color.argb(232, 16, 25, 31))
        }

        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(24), dp(48), dp(24), dp(48))
        }

        // 顶部红点状态胶囊
        val badge = TextView(this).apply {
            text = "● 正在录音 · 点圆形喵伴换表情"
            setTextColor(Color.WHITE)
            textSize = 14f
            setPadding(dp(16), dp(8), dp(16), dp(8))
            background = GradientDrawable().apply {
                setColor(Color.argb(56, 255, 255, 255))
                cornerRadius = dp(20).toFloat()
            }
        }
        column.addView(
            badge,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            ).apply { bottomMargin = dp(28) },
        )

        // 大号圆形喵伴 IP（260dp 直径）
        val circleSize = dp(260)
        val ring = FrameLayout(this).apply {
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.argb(40, 67, 135, 170))
                setStroke(dp(4), Color.rgb(94, 200, 248))
            }
            setPadding(dp(10), dp(10), dp(10), dp(10))
            setOnClickListener { nextEmote() }
        }
        val image = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            clipToOutline = true
            outlineProvider = object : ViewOutlineProvider() {
                override fun getOutline(view: View, outline: Outline) {
                    outline.setOval(0, 0, view.width, view.height)
                }
            }
        }
        emoteImage = image
        ring.addView(
            image,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT,
            ),
        )
        column.addView(
            ring,
            LinearLayout.LayoutParams(circleSize, circleSize).apply {
                bottomMargin = dp(20)
            },
        )

        val caption = TextView(this).apply {
            text = EMOTES.first().second
            setTextColor(Color.argb(215, 226, 240, 248))
            textSize = 16f
            gravity = Gravity.CENTER
        }
        emoteCaption = caption
        column.addView(
            caption,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            ).apply { bottomMargin = dp(18) },
        )

        // 大号实时计时器
        val timer = TextView(this).apply {
            text = "00:00"
            setTextColor(Color.WHITE)
            textSize = 46f
            typeface = Typeface.MONOSPACE
            gravity = Gravity.CENTER
        }
        timerText = timer
        column.addView(
            timer,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            ).apply { bottomMargin = dp(34) },
        )

        // 触屏手动停止按钮
        val stopBtn = TextView(this).apply {
            text = "■  停止并保存到档案"
            setTextColor(Color.WHITE)
            textSize = 17f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setPadding(dp(34), dp(16), dp(34), dp(16))
            background = GradientDrawable().apply {
                setColor(Color.rgb(229, 72, 77))
                cornerRadius = dp(32).toFloat()
            }
            setOnClickListener { stopRecordingAndSelf() }
        }
        column.addView(
            stopBtn,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            ),
        )

        root.addView(
            column,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER,
            ),
        )

        val overlayType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }
        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            overlayType,
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
            PixelFormat.TRANSLUCENT,
        )
        try {
            val manager = getSystemService(WINDOW_SERVICE) as WindowManager
            manager.addView(root, lp)
            wm = manager
            overlayRoot = root
            applyEmote(0)
        } catch (_: Exception) {
            overlayRoot = null
        }
    }

    private fun nextEmote() {
        emoteIndex = (emoteIndex + 1) % EMOTES.size
        applyEmote(emoteIndex)
    }

    private fun applyEmote(index: Int) {
        val (fileName, label) = EMOTES[index % EMOTES.size]
        emoteCaption?.text = label
        val target = emoteImage ?: return
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                currentAnim?.stop()
                currentAnim = null
                val source = ImageDecoder.createSource(assets, "flutter_assets/assets/emotes/$fileName")
                val drawable = ImageDecoder.decodeDrawable(source)
                target.alpha = 0.6f
                target.setImageDrawable(drawable)
                if (drawable is AnimatedImageDrawable) {
                    drawable.repeatCount = AnimatedImageDrawable.REPEAT_INFINITE
                    drawable.start()
                    currentAnim = drawable
                }
                target.animate().alpha(1f).setDuration(240).start()
            } else {
                val pngName = fileName.replace(".gif", ".png")
                assets.open("flutter_assets/assets/emote_thumbs/$pngName").use { stream ->
                    val bmp = BitmapFactory.decodeStream(stream)
                    if (bmp != null) target.setImageBitmap(bmp)
                }
            }
        } catch (_: Exception) {
        }
    }

    private fun removeRecordingOverlay() {
        handler.removeCallbacks(uiTicker)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            currentAnim?.stop()
            currentAnim = null
        }
        val view = overlayRoot ?: return
        try {
            wm?.removeView(view)
        } catch (_: Exception) {
        }
        overlayRoot = null
        emoteImage = null
        emoteCaption = null
        timerText = null
    }

    private fun stopRecordingAndSelf() {
        val savedPath = currentFilePath
        val started = startedAtMs
        val durationMs = (System.currentTimeMillis() - started).coerceAtLeast(1000L)
        var savedOk = false
        try {
            recorder?.stop()
            savedOk = true
        } catch (_: Exception) {
            savedPath?.let { File(it).delete() }
        } finally {
            releaseRecorder()
            isRecording = false
            currentFilePath = null
            startedAtMs = 0L
            handler.post { removeRecordingOverlay() }
            vibrate(longArrayOf(0, 40, 60, 40))
            QuickRecordTileService.requestSync(this)
        }
        if (savedOk && savedPath != null) {
            val file = File(savedPath)
            if (file.exists() && file.length() > 0) {
                enqueuePendingImport(applicationContext, file, durationMs, started)
            }
        }
        Toast.makeText(this, "录音已保存到「录音与导入档案」", Toast.LENGTH_SHORT).show()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun releaseRecorder() {
        try {
            recorder?.reset()
            recorder?.release()
        } catch (_: Exception) {
        }
        recorder = null
    }

    private fun ensureChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java)
            if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                val ch = NotificationChannel(
                    CHANNEL_ID,
                    "后台快捷录音",
                    NotificationManager.IMPORTANCE_LOW,
                )
                nm.createNotificationChannel(ch)
            }
        }
    }

    private fun buildNotification(): Notification {
        val stopIntent = Intent(this, QuickRecordService::class.java).apply {
            action = ACTION_STOP
        }
        val stopPi = PendingIntent.getService(
            this,
            1,
            stopIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val openIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP
        }
        val openPi = PendingIntent.getActivity(
            this,
            2,
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        return builder
            .setContentTitle("正在后台录音")
            .setContentText("点击“停止并保存”结束本次录音")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setOngoing(true)
            .setContentIntent(openPi)
            .addAction(
                Notification.Action.Builder(
                    null,
                    "停止并保存",
                    stopPi,
                ).build(),
            )
            .build()
    }

    private fun vibrate(pattern: LongArray) {
        try {
            val vib = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                getSystemService(VibratorManager::class.java)?.defaultVibrator
            } else {
                @Suppress("DEPRECATION")
                getSystemService(VIBRATOR_SERVICE) as? Vibrator
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                vib?.vibrate(VibrationEffect.createWaveform(pattern, -1))
            }
        } catch (_: Exception) {
        }
    }

    override fun onDestroy() {
        handler.post { removeRecordingOverlay() }
        releaseRecorder()
        isRecording = false
        QuickRecordTileService.requestSync(this)
        super.onDestroy()
    }
}
