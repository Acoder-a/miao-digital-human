package cn.miaoban.miaoban_app

import android.content.ContentValues
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.media.MediaMetadataRetriever
import android.os.Bundle
import android.provider.MediaStore
import android.view.KeyEvent
import android.view.WindowManager
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.util.TimeZone
import java.util.concurrent.Executors

class MainActivity : FlutterActivity() {
    private val worker = Executors.newSingleThreadExecutor()
    private var faceEmotionAnalyzer: FaceEmotionAnalyzer? = null
    private var pendingSharedText: String? = null
    private var lastVolDownMs: Long = 0L

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        captureSharedIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        captureSharedIntent(intent)
    }

    private fun captureSharedIntent(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            val shared = intent.getStringExtra(Intent.EXTRA_TEXT)?.trim()
            if (!shared.isNullOrEmpty()) pendingSharedText = shared
        }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        if (keyCode == KeyEvent.KEYCODE_VOLUME_DOWN && event?.repeatCount == 0) {
            val enabled = getSharedPreferences("quick_record", MODE_PRIVATE)
                .getBoolean("volume_hotkey", true)
            if (enabled) {
                val now = System.currentTimeMillis()
                if (now - lastVolDownMs in 50..450) {
                    lastVolDownMs = 0L
                    QuickRecordService.toggle(applicationContext)
                    return true
                }
                lastVolDownMs = now
            }
        }
        return super.onKeyDown(keyCode, event)
    }
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "cn.miaoban/desktop_pet")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "suspendWakeForCall" -> { DesktopPetService.suspendWakeForCall(); result.success(null) }
                    "configureChat" -> {
                        val base = call.argument<String>("baseUrl") ?: ""
                        val auth = call.argument<String>("authorization") ?: ""
                        DesktopPetService.configureChat(if (base.isNotBlank() && auth.startsWith("Bearer ")) DesktopPetChat.Session(base, auth) else null)
                        result.success(null)
                    }
                    "status" -> result.success(mapOf("allowed" to Settings.canDrawOverlays(this), "running" to DesktopPetService.running))
                    "permission" -> {
                        startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
                        result.success(null)
                    }
                    "show", "update" -> {
                        val config = call.argument<String>("config") ?: "{}"
                        if (config.length > 16000) { result.error("PET_CONFIG", "Configuration too large", null); return@setMethodCallHandler }
                        getSharedPreferences("desktop_pet", MODE_PRIVATE).edit().putString("config", config).apply()
                        if (call.method == "show") {
                            if (!Settings.canDrawOverlays(this)) { result.error("PET_PERMISSION", "请先允许显示在其他应用上层", null); return@setMethodCallHandler }
                            try {
                                // Explicitly showing the pet starts an automatic
                                // performance session; Pause still works in its menu.
                                getSharedPreferences("desktop_pet", MODE_PRIVATE).edit().putBoolean("autoMotion", true).apply()
                                startForegroundService(Intent(this, DesktopPetService::class.java))
                                result.success(null)
                            } catch (e: Exception) { result.error("PET_START", e.message, null) }
                        } else { DesktopPetService.refresh(); result.success(null) }
                    }
                    "hide" -> { stopService(Intent(this, DesktopPetService::class.java)); result.success(null) }
                    else -> result.notImplemented()
                }
            }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "cn.miaoban/face_emotion")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "initialize" -> worker.execute {
                        try {
                            val analyzer = faceEmotionAnalyzer ?: FaceEmotionAnalyzer(applicationContext).also { faceEmotionAnalyzer = it }
                            analyzer.initialize()
                            runOnUiThread { result.success(true) }
                        } catch (e: Exception) {
                            runOnUiThread { result.error("FACE_MODEL", e.message, null) }
                        }
                    }
                    "analyze" -> {
                        val frame = call.arguments as? Map<*, *>
                        if (frame == null) {
                            result.error("FACE_FRAME", "Missing camera frame", null)
                        } else worker.execute {
                            try {
                                val normalized = frame.entries.associate { it.key.toString() to it.value }
                                val output = requireNotNull(faceEmotionAnalyzer) { "Face model is not initialized" }.analyze(normalized)
                                runOnUiThread { result.success(output) }
                            } catch (e: Exception) {
                                runOnUiThread { result.error("FACE_FRAME", e.message, null) }
                            }
                        }
                    }
                    "close" -> worker.execute {
                        faceEmotionAnalyzer?.close()
                        faceEmotionAnalyzer = null
                        runOnUiThread { result.success(null) }
                    }
                    else -> result.notImplemented()
                }
            }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "cn.miaoban/device")
            .setMethodCallHandler { call, result ->
                if (call.method == "prepareReportMedia") {
                    val source = call.argument<String>("path")
                    worker.execute {
                        try {
                            val prepared = ReportMediaImporter.prepare(applicationContext, requireNotNull(source))
                            runOnUiThread { result.success(prepared) }
                        } catch (e: Exception) { runOnUiThread { result.error("REPORT_IMPORT", e.message, null) } }
                    }
                    return@setMethodCallHandler
                }
                if (call.method == "timezone") { result.success(TimeZone.getDefault().id); return@setMethodCallHandler }
                if (call.method == "keepScreenOn") {
                    if (call.argument<Boolean>("enabled") == true) {
                        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                    } else {
                        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                    }
                    result.success(null)
                    return@setMethodCallHandler
                }
                if (call.method != "metadata" && call.method != "exportImage" && call.method != "exportDocument") { result.notImplemented(); return@setMethodCallHandler }
                val path = call.argument<String>("path")
                worker.execute {
                    try {
                        val file = File(requireNotNull(path)).canonicalFile
                        val base = File(applicationInfo.dataDir).canonicalPath + File.separator
                        require(file.path.startsWith(base) && file.exists()) { "File must exist inside app storage" }
                        val output: Any? = if (call.method == "metadata") {
                            val retriever = MediaMetadataRetriever()
                            try {
                                retriever.setDataSource(file.path)
                                val m = mutableMapOf<String, Any>()
                                retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull()?.let { m["duration_ms"] = it }
                                retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull()?.let { m["width"] = it }
                                retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull()?.let { m["height"] = it }
                                retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_CAPTURE_FRAMERATE)?.toDoubleOrNull()?.let { m["fps"] = it }
                                m
                            } finally { retriever.release() }
                        } else if (call.method == "exportImage") {
                            val mime = when(file.extension.lowercase()) { "png" -> "image/png"; "gif" -> "image/gif"; "webp" -> "image/webp"; else -> "image/jpeg" }
                            val values = ContentValues().apply {
                                put(MediaStore.Images.Media.DISPLAY_NAME, "miaoban_${System.currentTimeMillis()}.${file.extension}")
                                put(MediaStore.Images.Media.MIME_TYPE, mime)
                                put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Miaoban")
                                put(MediaStore.Images.Media.IS_PENDING, 1)
                            }
                            val uri = requireNotNull(contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values))
                            try {
                                requireNotNull(contentResolver.openOutputStream(uri)).use { target -> file.inputStream().use { it.copyTo(target) } }
                                values.clear(); values.put(MediaStore.Images.Media.IS_PENDING, 0)
                                contentResolver.update(uri, values, null, null)
                            } catch (e: Exception) { contentResolver.delete(uri, null, null); throw e }
                            uri.toString()
                        } else {
                            val requested = call.argument<String>("filename") ?: file.name
                            val displayName = requested.replace(Regex("[\\\\/:*?\"<>|]"), "").ifBlank { "miaoban_report.docx" }
                            val values = ContentValues().apply {
                                put(MediaStore.Downloads.DISPLAY_NAME, displayName)
                                put(MediaStore.Downloads.MIME_TYPE, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                                put(MediaStore.Downloads.RELATIVE_PATH, "Download/Miaoban")
                                put(MediaStore.Downloads.IS_PENDING, 1)
                            }
                            val uri = requireNotNull(contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values))
                            try {
                                requireNotNull(contentResolver.openOutputStream(uri)).use { target -> file.inputStream().use { it.copyTo(target) } }
                                values.clear(); values.put(MediaStore.Downloads.IS_PENDING, 0)
                                contentResolver.update(uri, values, null, null)
                            } catch (e: Exception) { contentResolver.delete(uri, null, null); throw e }
                            uri.toString()
                        }
                        runOnUiThread { result.success(output) }
                    } catch (e: Exception) { runOnUiThread { result.error("LOCAL_MEDIA", e.message, null) } }
                }
            }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "cn.miaoban/quick_record")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "toggle" -> {
                        QuickRecordService.toggle(applicationContext)
                        result.success(QuickRecordService.isRecording)
                    }
                    "status" -> result.success(
                        mapOf(
                            "recording" to QuickRecordService.isRecording,
                            "path" to (QuickRecordService.currentFilePath ?: ""),
                            "started_at_ms" to QuickRecordService.startedAtMs,
                            "volume_hotkey" to getSharedPreferences("quick_record", MODE_PRIVATE)
                                .getBoolean("volume_hotkey", true),
                        ),
                    )
                    "setVolumeHotkey" -> {
                        val enabled = call.argument<Boolean>("enabled") ?: true
                        getSharedPreferences("quick_record", MODE_PRIVATE)
                            .edit()
                            .putBoolean("volume_hotkey", enabled)
                            .apply()
                        result.success(enabled)
                    }
                    "listRecordings" -> result.success(QuickRecordService.listRecordings(applicationContext))
                    "consumePendingRecordings" -> result.success(QuickRecordService.consumePendingImports(applicationContext))
                    "consumeSharedText" -> {
                        val text = pendingSharedText
                        pendingSharedText = null
                        result.success(text)
                    }
                    else -> result.notImplemented()
                }
            }
    }
    override fun onDestroy() {
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        faceEmotionAnalyzer?.close()
        worker.shutdown()
        super.onDestroy()
    }
}
