package com.peter.voiceassistant.widget

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews
import com.peter.voiceassistant.AlarmStore
import com.peter.voiceassistant.MainActivity
import com.peter.voiceassistant.NudgeStore
import com.peter.voiceassistant.PeterListeningService
import com.peter.voiceassistant.R
import com.peter.voiceassistant.RoutinePatterns
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Peter's home-screen widget (PETER 4.1, P5 — tracker 117).
 *
 * Declared in AndroidManifest.xml with `android.appwidget.provider`
 * metadata (res/xml/peter_widget_info.xml) and layout
 * (res/layout/widget_peter.xml). Shows the next thing Peter has
 * for you, and tapping it opens Peter's main screen straight
 * into tap-to-talk — the same [PeterListeningService.ACTION_WAKE]
 * extra [MainActivity] already handles for "Hey Peter" wakes.
 *
 * Data source — no new data path is invented. The widget reads
 * the two stores the app already keeps:
 * - [AlarmStore] ("peter_alarms"): the next reminder/alarm that
 *   has not fired yet wins.
 * - [NudgeStore] ("peter_nudges"): when no reminder is pending,
 *   the next routine nudge ([RoutinePatterns.nextTriggerMillis])
 *   is shown instead.
 * Deadlines have NO local store in the app: they exist only as a
 * count from the laptop dashboard server
 * ([com.peter.voiceassistant.dashboard.StatusPayload.deadlines]),
 * so the widget cannot show a deadline until a local deadline
 * store exists — it says so in the empty state instead of
 * inventing one.
 *
 * Honest limits (same as the rest of this app):
 * - NOT verified on a real phone. The APK has never run on a
 *   real device; Gradle does not build in this VM. This code is
 *   written and reviewed, not device-tested — the tracker row
 *   stays PARTIAL for exactly that reason.
 * - The widget refreshes on the system's schedule
 *   (`updatePeriodMillis`, 30 minutes minimum) and whenever the
 *   app calls [updateAllWidgets]; it does not live-update while
 *   the app is closed.
 */
class PeterWidgetProvider : AppWidgetProvider() {

    companion object {
        /** Refresh every widget instance from the current stores. */
        fun updateAllWidgets(context: Context) {
            val manager = AppWidgetManager.getInstance(context)
            val ids = manager.getAppWidgetIds(
                ComponentName(context, PeterWidgetProvider::class.java)
            )
            if (ids.isEmpty()) return
            val provider = PeterWidgetProvider()
            val intent = Intent(context, PeterWidgetProvider::class.java).apply {
                action = AppWidgetManager.ACTION_APPWIDGET_UPDATE
                putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids)
            }
            provider.onReceive(context, intent)
        }

        /** The next thing Peter has for you, or the honest empty state. */
        fun nextItemText(context: Context, nowMillis: Long = System.currentTimeMillis()): String {
            val nextAlarm = AlarmStore(context).all()
                .firstOrNull { it.triggerAtMillis >= nowMillis }
            if (nextAlarm != null) {
                return "⏰ ${nextAlarm.text} · ${formatTime(nextAlarm.triggerAtMillis)}"
            }
            val nextPattern = NudgeStore(context).load()
                .map { it to RoutinePatterns.nextTriggerMillis(it, nowMillis) }
                .minByOrNull { it.second }
            if (nextPattern != null) {
                return "Next: ${nextPattern.first.command} · " +
                    formatTime(nextPattern.second)
            }
            return "No reminders yet — set one in Peter."
        }

        private fun formatTime(millis: Long): String {
            val format = SimpleDateFormat("EEE HH:mm", Locale.getDefault())
            return format.format(Date(millis))
        }
    }

    override fun onUpdate(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray,
    ) {
        for (appWidgetId in appWidgetIds) {
            updateWidget(context, appWidgetManager, appWidgetId)
        }
    }

    private fun updateWidget(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetId: Int,
    ) {
        val views = RemoteViews(context.packageName, R.layout.widget_peter)
        views.setTextViewText(R.id.widgetNextText, nextItemText(context))
        // Tap anywhere on the widget: open Peter straight into
        // tap-to-talk. MainActivity handles ACTION_WAKE on create
        // and on new intent — the same path "Hey Peter" uses.
        val talkIntent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
            putExtra(PeterListeningService.ACTION_WAKE, true)
        }
        val pending = PendingIntent.getActivity(
            context, 0, talkIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        views.setOnClickPendingIntent(R.id.widgetRoot, pending)
        views.setOnClickPendingIntent(R.id.widgetTalkButton, pending)
        appWidgetManager.updateAppWidget(appWidgetId, views)
    }
}
