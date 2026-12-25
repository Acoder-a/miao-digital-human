package cn.miaoban.miaoban_app

import android.content.ComponentName
import android.content.Context
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService

/**
 * 系统下拉通知栏快捷磁贴：任意界面一键触发/停止后台录音。
 */
class QuickRecordTileService : TileService() {
    companion object {
        fun requestSync(context: Context) {
            try {
                requestListeningState(
                    context,
                    ComponentName(context, QuickRecordTileService::class.java),
                )
            } catch (_: Exception) {
            }
        }
    }

    override fun onStartListening() {
        super.onStartListening()
        syncTile()
    }

    override fun onClick() {
        super.onClick()
        QuickRecordService.toggle(applicationContext)
        syncTile()
    }

    private fun syncTile() {
        val tile = qsTile ?: return
        val active = QuickRecordService.isRecording
        tile.state = if (active) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        tile.label = if (active) "录音中(点此停)" else "快捷录音"
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            tile.subtitle = if (active) "后台录制中" else "一键后台开录"
        }
        tile.updateTile()
    }
}
