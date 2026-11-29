"""The Assistant: owns the microphone, the voice, the loop and the routing."""

from __future__ import annotations

import datetime
import json
import logging
import os
import re
import threading
import time
import urllib.request
from urllib.parse import quote as url_quote

from . import skills
from .features import (
    HISTORY_FILE,
    MEMORY_FILE,
    SCHEDULES_FILE,
    answer_from_memory,
    append_history,
    contains_wake_word,
    due_schedules,
    greeting_for_hour,
    is_question,
    load_json_file,
    parse_duckduckgo_response,
    save_json_file,
    translate_hindi,
)
from .knowledge import load_knowledge, load_private_info
from .speech import Listener, Speaker
from .utils import extract_topic, safe_calculate

log = logging.getLogger(__name__)

_ARITHMETIC = re.compile(r"^[\d\s\+\-\*\/\(\)\.\%]+$")


class Assistant:
    """Runs Peter. In ``text_mode`` commands are typed instead of spoken."""

    def __init__(self, config, project_root: str, text_mode: bool = False):
        self.config = config
        self.project_root = project_root
        self.text_mode = text_mode
        self.speaker = None if text_mode else Speaker(config)
        self.listener = None if text_mode else Listener(config)
        self.knowledge = load_knowledge(project_root)
        self.private_info = load_private_info(project_root)
        self.last_command = ""
        self.stop_requested = False
        # Set by CLI flags: --wake-word, --conversation.
        self.wake_word = False
        self.conversation_mode = False
        self.history_path = os.path.join(project_root, HISTORY_FILE)
        self.memory_path = os.path.join(project_root, MEMORY_FILE)
        self.schedules_path = os.path.join(project_root, SCHEDULES_FILE)
        self._schedule_thread = None

    # -- input / output ----------------------------------------------
    def say(self, text: str) -> None:
        log.info("%s: %s", self.config.assistant_name, text)
        print(f"{self.config.assistant_name}: {text}")
        if self.speaker is not None:
            self.speaker.speak(text)

    def listen(self) -> str:
        if self.text_mode:
            return input("You: ").strip().lower()
        return self.listener.listen()

    def listen_short(self, timeout: int = 8) -> str:
        """Listen briefly for a follow-up (conversation mode).

        In text mode there is no timeout — it just reads the next line.
        """
        if self.text_mode or self.listener is None:
            return self.listen()
        return self.listener.listen_short(timeout=timeout)

    def ask(self, question: str) -> str:
        self.say(question)
        return self.listen()

    # -- greeting ------------------------------------------------------
    def greet(self) -> None:
        part = greeting_for_hour(datetime.datetime.now().hour)
        self.say(
            f"{part}, {self.config.user_name}. "
            f"I am {self.config.assistant_name}, your personal assistant. "
            "How can I help you?"
        )

    # -- wake word -------------------------------------------------------
    def wait_for_wake_word(self) -> None:
        """Sleep until someone says "Hey Peter" (voice mode only)."""
        if self.listener is None:
            return
        print("Waiting for 'Hey Peter'... (say 'stop' to exit)")
        while not self.stop_requested:
            try:
                text = self.listener.listen_chunk(seconds=4)
            except (KeyboardInterrupt, EOFError):
                break
            if not text:
                continue
            if "stop" in text and "peter" not in text:
                self.stop_requested = True
                break
            if contains_wake_word(text):
                return

    # -- scheduler ---------------------------------------------------------
    def _start_schedule_thread(self) -> None:
        if self._schedule_thread is not None:
            return

        def _loop() -> None:
            while not self.stop_requested:
                try:
                    self._fire_due_schedules()
                except Exception:
                    log.exception("Scheduler check failed.")
                for _ in range(60):
                    if self.stop_requested:
                        return
                    time.sleep(0.5)

        self._schedule_thread = threading.Thread(target=_loop, daemon=True)
        self._schedule_thread.start()

    def _fire_due_schedules(self) -> None:
        schedules = load_json_file(self.schedules_path)
        if not isinstance(schedules, list) or not schedules:
            return
        now = datetime.datetime.now()
        due = due_schedules(schedules, now)
        if not due:
            return
        today = now.strftime("%Y-%m-%d")
        for entry in due:
            entry["last_fired"] = today
            self.say(f"Reminder: {entry.get('task')}.")
        save_json_file(self.schedules_path, schedules)

    # -- routing --------------------------------------------------------
    def handle(self, query: str) -> None:
        query = query.strip().lower()
        if not query:
            return
        log.info("Heard: %s", query)
        self.last_command = query
        if "password" not in query:
            # Never record a password check in the history. Record what the
            # user actually said, before the Hindi translation.
            append_history(self.history_path, query)
        # Roman-Hindi words ("samay", "mausam", "kholo") map to the English
        # words the skills understand.
        query = translate_hindi(query)
        if "calculate" in query or self._is_arithmetic(query):
            self._calculate(query)
            return
        # Taught memory answers before the skill registry ("what is my
        # favourite colour" would otherwise go to Wikipedia).
        memory = load_json_file(self.memory_path)
        if isinstance(memory, dict):
            taught = answer_from_memory(query, memory)
            if taught:
                self.say(taught)
                return
        handler = skills.find_handler(query)
        if handler is None:
            if is_question(query) and self._ask_web(query):
                return
            self.say(
                "Sorry, I did not understand that. "
                "Try asking for the time, or say open YouTube."
            )
            return
        try:
            handler(self, query)
        except skills.StopAssistant:
            raise
        except Exception:
            log.exception("Handler failed for query: %s", query)
            self.say("Sorry, something went wrong. Please try again.")

    def _ask_web(self, query: str) -> bool:
        """DuckDuckGo instant answer for an unmatched question.

        Returns True when an answer was spoken. Free, no key.
        """
        try:
            url = (
                "https://api.duckduckgo.com/?q="
                f"{url_quote(query)}&format=json&no_html=1"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            answer = parse_duckduckgo_response(data)
        except Exception:
            return False
        if not answer:
            return False
        self.say(f"From the web: {answer}")
        return True

    @staticmethod
    def _is_arithmetic(query: str) -> bool:
        expr = query.replace("calculate", "").replace("what is", "").strip()
        return bool(expr) and bool(_ARITHMETIC.fullmatch(expr))

    def _calculate(self, query: str) -> None:
        expr = extract_topic(query, "calculate", "what is")
        if not expr:
            expr = self.ask("What should I calculate?")
        try:
            self.say(f"The answer is {safe_calculate(expr)}.")
        except ValueError:
            self.say("Sorry, I could not calculate that.")

    # -- main loop --------------------------------------------------------
    def run(self) -> None:
        print(f"{self.config.assistant_name} starting... (say 'stop' to exit)")
        self._start_schedule_thread()
        if self.wake_word and not self.text_mode:
            self.wait_for_wake_word()
            if self.stop_requested:
                return
        self.greet()
        while not self.stop_requested:
            try:
                query = self.listen()
            except (KeyboardInterrupt, EOFError):
                self.say(f"Goodbye, {self.config.user_name}.")
                break
            if not query:
                continue
            try:
                self.handle(query)
            except skills.StopAssistant:
                break
            except (KeyboardInterrupt, EOFError):
                self.say(f"Goodbye, {self.config.user_name}.")
                break
            if self.stop_requested:
                break
            if self.conversation_mode and not self.text_mode:
                # Stay awake briefly for a follow-up without the wake word.
                try:
                    follow_up = self.listen_short(timeout=8)
                except (KeyboardInterrupt, EOFError):
                    break
                if follow_up:
                    try:
                        self.handle(follow_up)
                    except skills.StopAssistant:
                        break
                    continue
                if self.wake_word:
                    self.wait_for_wake_word()
                    if self.stop_requested:
                        break
                    self.say("Yes, Alex?")
