"""The Assistant: owns the microphone, the voice, the loop and the routing."""

from __future__ import annotations

import logging
import re

from . import skills
from .speech import Listener, Speaker
from .utils import extract_topic, safe_calculate

log = logging.getLogger(__name__)

_ARITHMETIC = re.compile(r"^[\d\s\+\-\*\/\(\)\.\%]+$")


class Assistant:
    """Runs JARVIS. In ``text_mode`` commands are typed instead of spoken."""

    def __init__(self, config, project_root: str, text_mode: bool = False):
        self.config = config
        self.project_root = project_root
        self.text_mode = text_mode
        self.speaker = None if text_mode else Speaker(config)
        self.listener = None if text_mode else Listener(config)

    # -- input / output ----------------------------------------------
    def say(self, text: str) -> None:
        log.info("JARVIS: %s", text)
        print(f"JARVIS: {text}")
        if self.speaker is not None:
            self.speaker.speak(text)

    def listen(self) -> str:
        if self.text_mode:
            return input("You: ").strip().lower()
        return self.listener.listen()

    def ask(self, question: str) -> str:
        self.say(question)
        return self.listen()

    # -- greeting ------------------------------------------------------
    def greet(self) -> None:
        import datetime

        hour = datetime.datetime.now().hour
        if 5 <= hour < 12:
            part = "Good morning"
        elif 12 <= hour < 17:
            part = "Good afternoon"
        else:
            part = "Good evening"
        self.say(
            f"{part}, {self.config.user_name}. "
            f"I am {self.config.assistant_name}, your personal assistant. "
            "How can I help you?"
        )

    # -- routing --------------------------------------------------------
    def handle(self, query: str) -> None:
        query = query.strip().lower()
        if not query:
            return
        log.info("Heard: %s", query)
        if "calculate" in query or self._is_arithmetic(query):
            self._calculate(query)
            return
        handler = skills.find_handler(query)
        if handler is None:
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
        self.greet()
        while True:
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
