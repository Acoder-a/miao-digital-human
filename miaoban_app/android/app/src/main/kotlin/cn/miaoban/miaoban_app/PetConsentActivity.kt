package cn.miaoban.miaoban_app

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.media.projection.MediaProjectionManager
import android.media.projection.MediaProjectionConfig
import android.os.Build
import android.os.Bundle

/** Visible user action grants each projection session / foreground microphone start. */
class PetConsentActivity : Activity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        if (state != null) return
        val watching = intent.getStringExtra("feature") == "watch"
        AlertDialog.Builder(this)
            .setTitle(if (watching) "开启喵伴陪看" else "开启“你好喵伴”唤醒")
            .setMessage(if (watching) "授权后，喵伴会间隔约45–65秒读取当前屏幕的一张画面，发送给你已连接的AI服务，主动和你讨论。只理解可见画面和字幕，不采集视频原声。可在桌宠菜单或通知中随时停止，锁屏会停止本次共享。请在系统窗口选择整个屏幕，以便切换App。" else "启用后会持续使用麦克风，在本机识别“你好喵伴”；唤醒后约45秒内可继续说话，识别出的对话文字发送给AI并语音回应。待唤醒的音频不上传。可说“停止聊天”回到待唤醒，也可在桌宠菜单彻底关闭麦克风。")
            .setNegativeButton("取消") { _, _ -> finish() }
            .setPositiveButton("继续") { _, _ ->
                if (watching) {
                    val manager = getSystemService(MediaProjectionManager::class.java)
                    val capture = if (Build.VERSION.SDK_INT >= 34) manager.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay()) else manager.createScreenCaptureIntent()
                    startActivityForResult(capture, 41)
                }
                else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) startVoice()
                else requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 42)
            }.setOnCancelListener { finish() }.show()
    }
    private fun startVoice() {
        startForegroundService(Intent(this, DesktopPetService::class.java).setAction("voice_start"))
        android.os.Handler(mainLooper).postDelayed({ finish() }, 500)
    }
    override fun onRequestPermissionsResult(code: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, permissions, results)
        if (code == 42 && results.firstOrNull() == PackageManager.PERMISSION_GRANTED) startVoice() else finish()
    }
    @Deprecated("Activity result is intentionally confined to this consent activity")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        super.onActivityResult(code, result, data)
        if (code == 41 && result == RESULT_OK && data != null) {
            startForegroundService(Intent(this, DesktopPetService::class.java).setAction("watch_start").putExtra("projection_result", result).putExtra("projection_data", data))
        }
        finish()
    }
}
