package cn.miaoban.miaoban_app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Matrix
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker

/** On-device Face Landmarker. Camera pixels are consumed locally and never persisted. */
internal class FaceEmotionAnalyzer(private val context: Context) {
    private var landmarker: FaceLandmarker? = null

    @Synchronized fun initialize() {
        if (landmarker != null) return
        val base = BaseOptions.builder()
            .setModelAssetPath("face_landmarker.task")
            .setDelegate(Delegate.CPU)
            .build()
        val options = FaceLandmarker.FaceLandmarkerOptions.builder()
            .setBaseOptions(base)
            .setRunningMode(RunningMode.IMAGE)
            .setNumFaces(1)
            .setOutputFaceBlendshapes(true)
            .build()
        landmarker = FaceLandmarker.createFromOptions(context, options)
    }

    @Synchronized fun analyze(frame: Map<String, Any?>): Map<String, Any?> {
        val width = (frame["width"] as? Number)?.toInt() ?: error("missing width")
        val height = (frame["height"] as? Number)?.toInt() ?: error("missing height")
        val planes = frame["planes"] as? List<*> ?: error("missing camera planes")
        require(width > 0 && height > 0 && planes.size >= 3)
        val yPlane = plane(planes[0])
        val uPlane = plane(planes[1])
        val vPlane = plane(planes[2])
        val pixels = IntArray(width * height)
        for (y in 0 until height) {
            val yRow = y * yPlane.rowStride
            val uvRow = (y / 2) * uPlane.rowStride
            for (x in 0 until width) {
                val luminance = (yPlane.bytes[yRow + x * yPlane.pixelStride].toInt() and 0xff) - 16
                val u = (uPlane.bytes[uvRow + (x / 2) * uPlane.pixelStride].toInt() and 0xff) - 128
                val v = (vPlane.bytes[(y / 2) * vPlane.rowStride + (x / 2) * vPlane.pixelStride].toInt() and 0xff) - 128
                val yy = (luminance.coerceAtLeast(0) * 1192)
                val red = (yy + 1634 * v).coerceIn(0, 262143)
                val green = (yy - 833 * v - 400 * u).coerceIn(0, 262143)
                val blue = (yy + 2066 * u).coerceIn(0, 262143)
                pixels[y * width + x] = (0xff shl 24) or
                    ((red shr 10) shl 16) or ((green shr 10) shl 8) or (blue shr 10)
            }
        }
        val bitmap = Bitmap.createBitmap(pixels, width, height, Bitmap.Config.ARGB_8888)
        val rotation = (frame["rotation"] as? Number)?.toInt() ?: 0
        val oriented = if (rotation % 360 == 0) bitmap else {
            val matrix = Matrix().apply { postRotate(rotation.toFloat()) }
            Bitmap.createBitmap(bitmap, 0, 0, width, height, matrix, true).also { bitmap.recycle() }
        }
        val image = BitmapImageBuilder(oriented).build()
        val result = try {
            requireNotNull(landmarker).detect(image)
        } finally {
            image.close()
            if (!oriented.isRecycled) oriented.recycle()
        }
        val categories = result.faceBlendshapes().orElse(emptyList()).firstOrNull()
            ?: return mapOf("found" to false, "scores" to emptyMap<String, Double>())
        val selected = setOf(
            "mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft", "mouthFrownRight",
            "browInnerUp", "browDownLeft", "browDownRight", "eyeBlinkLeft",
            "eyeBlinkRight", "eyeWideLeft", "eyeWideRight", "jawOpen",
            "mouthPressLeft", "mouthPressRight"
        )
        val scores = categories.asSequence()
            .filter { it.categoryName() in selected }
            .associate { it.categoryName() to it.score().toDouble() }
        return mapOf("found" to true, "scores" to scores)
    }

    private fun plane(value: Any?): Plane {
        val map = value as? Map<*, *> ?: error("invalid camera plane")
        return Plane(
            bytes = map["bytes"] as? ByteArray ?: error("missing plane bytes"),
            rowStride = (map["rowStride"] as? Number)?.toInt() ?: error("missing row stride"),
            pixelStride = (map["pixelStride"] as? Number)?.toInt() ?: error("missing pixel stride")
        )
    }

    @Synchronized fun close() {
        landmarker?.close()
        landmarker = null
    }

    private data class Plane(val bytes: ByteArray, val rowStride: Int, val pixelStride: Int)
}
