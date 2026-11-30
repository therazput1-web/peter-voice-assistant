package com.peter.voiceassistant

import android.content.Context

/**
 * Fetches Peter's learned routine patterns over the dashboard and
 * schedules nudges for them (v3.8.0, APK v3).
 *
 * The only channel the APK has to Peter is POST /command, so sync
 * asks with the existing skill trigger — no new dashboard endpoint,
 * no Python change. Call from a background thread (network on the
 * main thread would crash): MainActivity runs this off the UI thread
 * and toasts the outcome.
 *
 * Outcomes are honest about what happened: SYNCED (N nudges set),
 * NONE (Peter has no patterns yet — learning is opt-in, "learn my
 * routine" turns it on), NOT_CONNECTED (Peter is not running with
 * --dashboard), UNAUTHORISED (the dashboard token is wrong or
 * missing — HTTP 401). A failed sync never clears the previously
 * scheduled nudges: the old ones keep firing until a sync succeeds.
 */
object NudgeSync {

    enum class Kind { SYNCED, NONE, NOT_CONNECTED, UNAUTHORISED }

    data class Outcome(val kind: Kind, val count: Int = 0)

    fun syncNow(context: Context, serverUrl: String, token: String?): Outcome {
        val client = PeterClient(serverUrl, token)
        val reply = client.sendCommand(RoutinePatterns.SYNC_COMMAND)
        if (reply == null) {
            return if (client.lastHttpCode == 401) {
                Outcome(Kind.UNAUTHORISED)
            } else {
                Outcome(Kind.NOT_CONNECTED)
            }
        }
        val patterns = RoutinePatterns.parseReply(reply)
        if (patterns.isEmpty()) return Outcome(Kind.NONE)
        val count = NudgeScheduler.sync(context, patterns)
        return Outcome(Kind.SYNCED, count)
    }
}
