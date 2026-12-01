package com.peter.voiceassistant.tile

import android.app.ActivityManager
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import com.peter.voiceassistant.MainActivity
import com.peter.voiceassistant.PeterListeningService
import com.peter.voiceassistant.R

/**
 * Peter's Quick Settings tile (PETER 4.1, P5 — tracker 118).
 *
 * Declared in AndroidManifest.xml with
 * `android:permission="android.permission.BIND_QUICK_SETTINGS_TILE"`
 * and the `android.service.quicksettings.action.QS_TILE` action.
 * The user adds it from the Quick Settings edit screen; the app
 * cannot add its own tile.
 *
 * Behaviour:
 * - Tap: toggles "Hey Peter" listening. Turning it ON starts
 *   [PeterListeningService] and opens Peter's main screen straight
 *   into tap-to-talk (the same ACTION_WAKE extra "Hey Peter"
 *   wakes use). Turning it OFF stops the service. The tile state
 *   (ACTIVE / INACTIVE) mirrors whether the service is actually
 *   running — checked from [ActivityManager] each time the tile
 *   becomes visible, so a service that stopped itself (1-hour
 *   session cap, low battery, missing mic permission) never
 *   shows a stale "on".
 * - Long-press: handled by the system, not by this class —
 *   TileService has no long-press callback, and Android opens
 *   the app's info page. The tap path above is the way to open
 *   Peter from the tile.
 *
 * Icon: no new art is invented. There is no drawable for the
 * Peter logo in res/ — assets/peter-logo.svg (green rounded
 * square, white "P") exists only as the source file; the app's
 * rendered form of it is the launcher icon, so the tile reuses
 * `@mipmap/ic_launcher`.
 *
 * Honest limits (same as the rest of this app):
 * - NOT verified on a real phone. The APK has never run on a
 *   real device; Gradle does not build in this VM. This code is
 *   written and reviewed, not device-tested — the tracker row
 *   stays PARTIAL for exactly that reason.
 */
class PeterTileService : TileService() {

    override fun onStartListening() {
        super.onStartListening()
        updateTileState()
    }

    override fun onTileAdded() {
        super.onTileAdded()
        updateTileState()
    }

    override fun onClick() {
        super.onClick()
        if (isListeningRunning()) {
            PeterListeningService.stop(this)
            updateTileState()
            return
        }
        PeterListeningService.start(this)
        // Open Peter straight into tap-to-talk. unlockAndRun is
        // the tile-safe way to start an activity from Quick
        // Settings (the panel may be showing over the lock screen).
        unlockAndRun {
            val intent = Intent(this, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
                putExtra(PeterListeningService.ACTION_WAKE, true)
            }
            startActivity(intent)
        }
        // The service may refuse to start (mic permission, battery
        // saver, model missing) — re-read the real state instead
        // of assuming the tap worked.
        updateTileState()
    }

    /** Mirror the real service state onto the tile. Never throws. */
    private fun updateTileState() {
        val tile = qsTile ?: return
        val listening = isListeningRunning()
        tile.state = if (listening) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        tile.label = "Peter"
        tile.icon = Icon.createWithResource(this, R.mipmap.ic_launcher)
        tile.contentDescription = if (listening) {
            "Peter is listening — tap to stop"
        } else {
            "Peter is not listening — tap to talk"
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            tile.subtitle = if (listening) "Listening" else "Off"
        }
        tile.updateTile()
    }

    /**
     * True when Peter's listening service is actually running.
     * getRunningServices is deprecated in API 26+ but still
     * returns the app's OWN services, which is all this needs —
     * and the tile must report the truth, not a flag it set
     * itself and never re-checked.
     */
    @Suppress("DEPRECATION")
    private fun isListeningRunning(): Boolean {
        val manager = getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
        return manager.getRunningServices(Int.MAX_VALUE).any {
            it.service.className == PeterListeningService::class.java.name
        }
    }
}
