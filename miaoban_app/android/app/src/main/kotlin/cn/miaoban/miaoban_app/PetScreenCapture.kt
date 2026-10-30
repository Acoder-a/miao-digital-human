package cn.miaoban.miaoban_app

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import java.io.ByteArrayOutputStream

class PetScreenCapture(context: Context, data: Intent, private val mask: () -> android.graphics.Rect?, private val stopped: () -> Unit) {
    private val thread = HandlerThread("PetScreenCapture").apply { start() }
    private val handler = Handler(thread.looper)
    private val main = Handler(android.os.Looper.getMainLooper())
    private val projection = requireNotNull(context.getSystemService(MediaProjectionManager::class.java).getMediaProjection(Activity.RESULT_OK, data)) { "屏幕共享授权无效" }
    private var reader: ImageReader? = null
    private var display: VirtualDisplay? = null
    @Volatile private var closed = false
    @Volatile private var latest: Pair<Long, ByteArray>? = null
    @Volatile private var sampledAt = 0L
    init {
        try {
            projection.registerCallback(object : MediaProjection.Callback() { override fun onStop() { if (!closed) { close(); main.post(stopped) } } }, main)
            val metrics = context.resources.displayMetrics
            val ratio = minOf(1.0, 720.0 / metrics.widthPixels, 2000.0 / metrics.heightPixels)
            val width = (metrics.widthPixels * ratio).toInt().coerceAtLeast(1)
            val height = (metrics.heightPixels * ratio).toInt().coerceAtLeast(1)
            val source = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 2); reader = source
            source.setOnImageAvailableListener({ input ->
                if (closed) return@setOnImageAvailableListener
                val frame = try { input.acquireLatestImage() } catch (_: Exception) { null } ?: return@setOnImageAvailableListener
                frame.use { image ->
                    val now = SystemClock.elapsedRealtime()
                    if (now - sampledAt < 1800) return@use
                    sampledAt = now
                    try {
                        val plane = image.planes[0]
                        val paddedWidth = plane.rowStride / plane.pixelStride
                        val bitmap = Bitmap.createBitmap(paddedWidth, image.height, Bitmap.Config.ARGB_8888)
                        bitmap.copyPixelsFromBuffer(plane.buffer)
                        mask()?.let { rect ->
                            val canvas = android.graphics.Canvas(bitmap)
                            val scale = width.toFloat() / metrics.widthPixels
                            canvas.drawRect(rect.left * scale, rect.top * scale, rect.right * scale, rect.bottom * scale,
                                android.graphics.Paint().apply { color = android.graphics.Color.BLACK })
                        }
                        val cropped = Bitmap.createBitmap(bitmap, 0, 0, image.width, image.height)
                        // Secure / blocked content often yields black frames: never invent a summary.
                        var lit = 0
                        for (y in 0 until cropped.height step 32) for (x in 0 until cropped.width step 32) {
                            val pixel = cropped.getPixel(x, y)
                            if (android.graphics.Color.red(pixel) + android.graphics.Color.green(pixel) + android.graphics.Color.blue(pixel) > 70) lit++
                        }
                        if (lit > 8) {
                            val out = ByteArrayOutputStream(); cropped.compress(Bitmap.CompressFormat.JPEG, 68, out)
                            latest = now to out.toByteArray()
                        } else latest = null
                        if (cropped !== bitmap) cropped.recycle(); bitmap.recycle()
                    } catch (_: Exception) { latest = null }
                }
            }, handler)
            display = projection.createVirtualDisplay("MiaobanWatch", width, height, metrics.densityDpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, source.surface, null, handler)
        } catch (error: Exception) { close(); throw error }
    }
    // An unchanged screen need not produce new ImageReader frames. Projection
    // stop clears the cache; elapsed time alone does not invalidate a still image.
    fun frame(): ByteArray? = if (closed) null else latest?.second
    fun frameAfter(since: Long): ByteArray? = if (closed) null else latest?.takeIf { it.first >= since }?.second
    fun requestFreshFrame() { sampledAt = 0L }
    fun close() {
        if (closed) return
        closed = true; latest = null
        display?.release(); reader?.close(); projection.stop(); thread.quitSafely()
    }
}
