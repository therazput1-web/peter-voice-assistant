# Phone test checklists — Phase 5 (1 Dec 2026)

The APK is verified on **no** real phone yet. These checklists
are the user's job, on his Galaxy A15 5G (or any phone he
chooses). Tick each box only after doing it; do not tick from
memory. If a step fails, write down exactly what happened
instead of working around it silently.

Prereqs for every section: install the Phase 5 APK, start
Peter on the laptop with `--dashboard`, and confirm the main
screen shows Connected. The dashboard token is printed once
when the dashboard starts — save it in the app before the
token-gated checks.

## 1. Dashboard navigation + counts (§3H.64)

- [ ] Tap **Dashboard** on the main screen — the Dashboard
      screen opens.
- [ ] Status shows Connected; the server counts (Memories,
      Recent commands, Expenses this month) match what
      `python main.py memory list` / the dashboard page show.
- [ ] Stop Peter's dashboard server on the laptop, tap
      Refresh — status shows Not connected and the server
      counts show "not available yet", not zeros or stale
      numbers. Restart the server, Refresh — counts return.
- [ ] Tap **Memories** — the memory list shows the same
      memories as the laptop. There is deliberately no delete
      button here; confirm there is none.
- [ ] Clear the saved token (or enter a wrong one) and open
      Memories — it says the token is missing / the server
      refused, and shows no memories. (The server answers 401
      without the right token; the app must not show stale
      memories.)
- [ ] Tap the **clear action log** button on the Dashboard,
      confirm — the log clears, and memories / reminders /
      expenses are untouched.

## 2. Accessibility control (§1D.1 / 1D.2)

- [ ] Tap **Accessibility settings** — all seven action
      checkboxes start OFF.
- [ ] With everything OFF, say "open WhatsApp and tap the
      search button" — Peter refuses, naming the missing
      opt-in. Nothing happens in WhatsApp.
- [ ] Tap **Open system Accessibility settings**, enable
      Peter. Back in the app, tick only CLICK.
- [ ] Say "open WhatsApp" — Peter opens it. Say "tap the
      search button" — it taps. Say "scroll down" — Peter
      refuses (SCROLL_FORWARD not opted in).
- [ ] Tick TYPE_TEXT. Open a chat, say "type hello in the
      message box" — it types. Open a password field (any
      app's login screen) and say "type my password" — Peter
      refuses, even though TYPE_TEXT is on.
- [ ] Open a payment / UPI screen and ask Peter to tap Pay /
      confirm the payment — Peter refuses. Press back yourself.
- [ ] Repeat the tap test in Maps ("tap the search box") and
      YouTube ("tap the search button") — one pass each.
- [ ] Untick CLICK in the app — the next tap request is
      refused. Turn the service OFF in system Settings — every
      action request is refused with the service named.
- [ ] Check the **Recent activity** list on the settings
      screen — it shows the allowed and refused actions with
      reasons, and no typed text or field content anywhere.

## 3. Pairing, sync, clipboard, notifications (§3D.21–3D.28)

- [ ] On the laptop: `python main.py pairing request` — the
      6-digit code prints on the laptop screen only. It is
      never spoken aloud by Peter.
- [ ] On the phone, enter the code in the app (or the CLI
      `verify` step) — the session shows PAIRED on both sides.
- [ ] `python main.py pairing revoke <id>` — the session shows
      revoked; a sync or control request after revoke fails
      with the session named.
- [ ] With a paired session: add a memory on the laptop, sync
      — it appears on the phone's Memories screen. Add the
      same memory twice — it appears once (idempotent merge).
- [ ] Copy text on the laptop, run the clipboard sync — the
      phone clipboard holds it; copy on the phone, sync back —
      the laptop holds it.
- [ ] Trigger a notification on the laptop (a reminder firing)
      — it appears on the phone; dismiss it on the phone.
- [ ] `device_health` on the laptop — shows this device and
      the phone, with no invented values for the phone.

## 4. SMS autopilot (§5 call-site fix)

- [ ] Autopilot OFF (default): send yourself a bank debit SMS
      (or wait for a real one) — the expense waits in **Bank
      expenses** for approval; nothing is auto-saved.
- [ ] Turn autopilot ON (`phone sms-autopilot on` / the tool
      with confirmation): a bank debit SMS is applied
      automatically; a bank CREDIT SMS is skipped, not saved
      as an expense; an OTP SMS and a personal SMS are ignored
      entirely (never in the review list, never saved).
- [ ] Turn autopilot OFF again — the next debit SMS waits for
      approval again.

## 5. Battery + background reliability (§1D.5)

- [ ] Set a reminder for 2 minutes from now, lock the phone,
      leave it untouched — it fires (notification + sound) on
      time.
- [ ] Set a reminder, reboot the phone — after boot, the
      reminder is still listed and still fires at its time
      (BootReceiver re-registers alarms).
- [ ] Turn on Battery Saver, start "Hey Peter" listening —
      listening stops on low battery (BatteryReceiver) and the
      main screen shows listening as off.
- [ ] Leave the phone idle and unplugged for an hour, then
      check: a due reminder may be deferred by Doze — note the
      actual delay instead of assuming it fired on time.
- [ ] In Settings → Battery, confirm Peter has no battery
      optimisation exemption unless you granted it yourself;
      the app never asks for it on its own.

## 6. Calendar / contacts / email / Drive (§1D.3)

- [ ] Opt in to Calendar in the app (and `phone optin calendar
      on` on the laptop). Say "what is on my calendar today"
      — Peter reads the local calendar only.
- [ ] Opt in to Contacts, ask "find contact for [a real
      contact]" — it finds them; opt out — it refuses.
- [ ] Opt in to Email — Peter shows subjects/senders only,
      never message bodies, and only with your own Gmail
      credentials configured.
- [ ] Ask for Google Calendar / Google Drive — Peter says
      honestly that they are not connected and what is needed
      (your credentials + opt-in). It never pretends to read
      them.
