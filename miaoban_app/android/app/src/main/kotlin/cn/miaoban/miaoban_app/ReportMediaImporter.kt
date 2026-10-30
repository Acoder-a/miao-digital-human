package cn.miaoban.miaoban_app

import android.content.Context
import android.media.*
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Extract the complete first audio track; never upload a large video for ASR. */
object ReportMediaImporter {
    private const val MAX_US = 3600_000_000L
    fun prepare(context: Context, source: String): Map<String, Any> {
        val input = File(source).canonicalFile
        val privateRoot = File(context.applicationInfo.dataDir).canonicalPath + File.separator
        require(input.path.startsWith(privateRoot) && input.isFile && input.length() > 0) { "请从系统文件选择器导入本机文件" }
        val extractor = MediaExtractor()
        try {
            extractor.setDataSource(input.path)
            val track = (0 until extractor.trackCount).firstOrNull { extractor.getTrackFormat(it).getString(MediaFormat.KEY_MIME)?.startsWith("audio/") == true }
                ?: throw IllegalArgumentException("所选文件没有可用音轨，无法整理成文字报告")
            val format = extractor.getTrackFormat(track)
            val duration = if (format.containsKey(MediaFormat.KEY_DURATION)) format.getLong(MediaFormat.KEY_DURATION) else 0L
            require(duration > 0) { "无法读取完整时长，请换用本机已下载完成的音视频文件" }
            require(duration <= MAX_US) { "文件最长支持1小时；请先将超过1小时的文件分段" }
            extractor.selectTrack(track)
            val result = if (format.getString(MediaFormat.KEY_MIME) == "audio/mp4a-latm") copyAac(context, extractor, format) else decodeWav(context, extractor, format)
            return mapOf("path" to result.path, "duration_ms" to duration / 1000L)
        } finally { extractor.release() }
    }
    private fun copyAac(context: Context, source: MediaExtractor, format: MediaFormat): File {
        val file = File.createTempFile("report_audio_", ".m4a", context.cacheDir)
        val muxer = MediaMuxer(file.path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        var started = false
        try {
            val track = muxer.addTrack(format); muxer.start(); started = true
            val size = if (format.containsKey(MediaFormat.KEY_MAX_INPUT_SIZE)) format.getInteger(MediaFormat.KEY_MAX_INPUT_SIZE) else 1024 * 1024
            val buffer = ByteBuffer.allocateDirect(maxOf(size, 1024 * 1024))
            val info = MediaCodec.BufferInfo(); var packets = 0
            while (true) {
                buffer.clear(); val read = source.readSampleData(buffer, 0); if (read < 0) break
                require(source.sampleTime <= MAX_US + 100000) { "音轨超过1小时" }
                info.set(0, read, source.sampleTime, if ((source.sampleFlags and MediaExtractor.SAMPLE_FLAG_SYNC) != 0) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0)
                muxer.writeSampleData(track, buffer, info); packets++; source.advance()
                require(file.length() <= 128L * 1024 * 1024) { "提取音频超过128MB，请降低音频码率后再导入" }
            }
            require(packets > 0) { "音轨为空" }
            muxer.stop(); started = false
            require(file.length() <= 128L * 1024 * 1024) { "提取音频超过128MB，请降低音频码率后再导入" }
            return file
        } catch (error: Exception) { file.delete(); throw error }
        finally { if (started) try { muxer.stop() } catch (_: Exception) { }; muxer.release() }
    }
    private fun decodeWav(context: Context, source: MediaExtractor, format: MediaFormat): File {
        val file = File.createTempFile("report_audio_", ".wav", context.cacheDir)
        val codec = MediaCodec.createDecoderByType(requireNotNull(format.getString(MediaFormat.KEY_MIME)))
        var started = false
        try {
            format.setInteger(MediaFormat.KEY_PCM_ENCODING, AudioFormat.ENCODING_PCM_16BIT)
            codec.configure(format, null, null, 0); codec.start(); started = true
            RandomAccessFile(file, "rw").use { target ->
                target.write(ByteArray(44))
                val info = MediaCodec.BufferInfo()
                var inDone = false; var outDone = false; var bytes = 0L
                var rate = format.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                var channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                var encoding = AudioFormat.ENCODING_PCM_16BIT
                var phase = 0; var sum = 0L; var samples = 0; var lastProgress = android.os.SystemClock.elapsedRealtime()
                while (!outDone) {
                    if (!inDone) {
                        val index = codec.dequeueInputBuffer(10000)
                        if (index >= 0) {
                            val buffer = requireNotNull(codec.getInputBuffer(index)); buffer.clear()
                            val count = source.readSampleData(buffer, 0)
                            if (count < 0) { codec.queueInputBuffer(index, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM); inDone = true }
                            else {
                                require(source.sampleTime <= MAX_US + 100000) { "音轨超过1小时" }
                                codec.queueInputBuffer(index, 0, count, source.sampleTime, 0); source.advance()
                            }
                        }
                    }
                    when(val index = codec.dequeueOutputBuffer(info, 10000)) {
                        MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                            val output = codec.outputFormat
                            rate = output.getInteger(MediaFormat.KEY_SAMPLE_RATE); channels = output.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                            encoding = if (output.containsKey(MediaFormat.KEY_PCM_ENCODING)) output.getInteger(MediaFormat.KEY_PCM_ENCODING) else AudioFormat.ENCODING_PCM_16BIT
                            require(encoding == AudioFormat.ENCODING_PCM_16BIT || encoding == AudioFormat.ENCODING_PCM_FLOAT) { "当前音轨编码无法转换，请先导出为M4A或WAV" }
                            require(rate in 8000..192000 && channels in 1..8) { "音轨参数不受支持" }
                        }
                        else -> if (index >= 0) {
                            val buffer = requireNotNull(codec.getOutputBuffer(index)).order(ByteOrder.LITTLE_ENDIAN)
                            buffer.position(info.offset); buffer.limit(info.offset + info.size)
                            val converted = java.io.ByteArrayOutputStream()
                            val frameBytes = channels * if (encoding == AudioFormat.ENCODING_PCM_FLOAT) 4 else 2
                            while (buffer.remaining() >= frameBytes) {
                                var mono = 0L
                                repeat(channels) { mono += if (encoding == AudioFormat.ENCODING_PCM_FLOAT) (buffer.float.coerceIn(-1f, 1f) * 32767).toInt() else buffer.short.toInt() }
                                mono /= channels
                                sum += mono; samples++; phase += 16000
                                while (phase >= rate) {
                                    val value = if (samples > 0) (sum / samples).toInt() else mono.toInt()
                                    converted.write(value and 255); converted.write((value shr 8) and 255)
                                    bytes += 2; phase -= rate
                                }
                                if (samples > 0 && phase < 16000) { sum = 0; samples = 0 }
                            }
                            target.write(converted.toByteArray())
                            codec.releaseOutputBuffer(index, false)
                            require(bytes <= 3600L * 16000 * 2 + 32000) { "解码时长超过1小时" }
                            outDone = (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0
                            lastProgress = android.os.SystemClock.elapsedRealtime()
                        }
                    }
                    require(android.os.SystemClock.elapsedRealtime() - lastProgress < 30000) { "音轨解码超时，请换用M4A/MP3/WAV文件" }
                }
                require(bytes > 0) { "没有解码出可识别的声音" }
                val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
                header.put("RIFF".toByteArray()).putInt((bytes + 36).toInt()).put("WAVEfmt ".toByteArray()).putInt(16)
                    .putShort(1).putShort(1).putInt(16000).putInt(32000).putShort(2).putShort(16)
                    .put("data".toByteArray()).putInt(bytes.toInt())
                target.seek(0); target.write(header.array())
            }
            return file
        } catch (error: Exception) { file.delete(); throw error }
        finally { try { if (started) codec.stop() } finally { codec.release() } }
    }
}
