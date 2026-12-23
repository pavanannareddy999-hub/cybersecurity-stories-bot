"""Tiny Telegram Bot API client. Errors never include the URL (it contains the token)."""
import json
import time
from pathlib import Path

import requests


class TelegramError(RuntimeError):
    pass


class Telegram:
    def __init__(self, token: str):
        if not token:
            raise TelegramError("TELEGRAM_BOT_TOKEN is not set")
        self._base = f"https://api.telegram.org/bot{token}/"

    def _call(self, method: str, data: dict, files: dict | None = None, retries: int = 3) -> dict:
        for attempt in range(retries):
            try:
                r = requests.post(self._base + method, data=data, files=files, timeout=60)
            except requests.RequestException as ex:
                if attempt == retries - 1:
                    raise TelegramError(f"{method}: network error {type(ex).__name__}") from None
                time.sleep(3 * (attempt + 1))
                continue
            try:
                body = r.json()
            except ValueError:
                body = {}
            if body.get("ok"):
                return body["result"]
            params = body.get("parameters") or {}
            if r.status_code == 429 and attempt < retries - 1:
                time.sleep(min(int(params.get("retry_after", 5)) + 1, 60))
                continue
            if r.status_code >= 500 and attempt < retries - 1:
                time.sleep(3 * (attempt + 1))
                continue
            raise TelegramError(f"{method}: {r.status_code} {body.get('description', 'unknown error')}")
        raise TelegramError(f"{method}: failed")

    @staticmethod
    def _reply(reply_to: int | None) -> dict:
        if not reply_to:
            return {}
        return {"reply_parameters": json.dumps({"message_id": reply_to, "allow_sending_without_reply": True})}

    def send_message(self, chat_id, text: str, reply_to: int | None = None) -> int:
        data = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                "link_preview_options": json.dumps({"is_disabled": True}), **self._reply(reply_to)}
        return self._call("sendMessage", data)["message_id"]

    def pin(self, chat_id, message_id: int) -> None:
        self._call("pinChatMessage", {"chat_id": chat_id, "message_id": message_id, "disable_notification": "true"})

    def send_photo(self, chat_id, png: bytes, caption: str, reply_to: int | None = None) -> int:
        data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML", **self._reply(reply_to)}
        return self._call("sendPhoto", data, files={"photo": ("card.png", png, "image/png")})["message_id"]

    def send_video(self, chat_id, mp4: bytes, caption: str) -> int:
        data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML", "supports_streaming": "true",
                "width": "1080", "height": "1920"}
        return self._call("sendVideo", data, files={"video": ("weekly.mp4", mp4, "video/mp4")}, retries=2)["message_id"]

    def send_quiz(self, chat_id, question: str, options: list[str], correct: int, explanation: str) -> int:
        data = {"chat_id": chat_id, "question": question[:300], "options": json.dumps([o[:100] for o in options]),
                "type": "quiz", "correct_option_id": correct, "is_anonymous": "true",
                "explanation": explanation[:200]}
        return self._call("sendPoll", data)["message_id"]


class DryRunTelegram:
    """Writes what would be posted to ./out instead of calling Telegram."""

    def __init__(self, out_dir: Path):
        self.out = Path(out_dir)
        self.out.mkdir(parents=True, exist_ok=True)
        self.n = 0
        self.sent: list[dict] = []

    def _next(self) -> int:
        self.n += 1
        return 1000 + self.n

    def send_message(self, chat_id, text, reply_to=None) -> int:
        i = self._next()
        (self.out / f"{i}_message.html").write_text(text, encoding="utf-8")
        self.sent.append({"kind": "message", "id": i, "text": text, "reply_to": reply_to})
        return i

    def pin(self, chat_id, message_id) -> None:
        self.sent.append({"kind": "pin", "id": message_id})

    def send_photo(self, chat_id, png, caption, reply_to=None) -> int:
        i = self._next()
        (self.out / f"{i}_card.png").write_bytes(png)
        (self.out / f"{i}_caption.html").write_text(caption, encoding="utf-8")
        self.sent.append({"kind": "photo", "id": i, "caption": caption, "reply_to": reply_to})
        return i

    def send_video(self, chat_id, mp4, caption) -> int:
        i = self._next()
        (self.out / f"{i}_video.mp4").write_bytes(mp4)
        (self.out / f"{i}_caption.html").write_text(caption, encoding="utf-8")
        self.sent.append({"kind": "video", "id": i, "caption": caption})
        return i

    def send_quiz(self, chat_id, question, options, correct, explanation) -> int:
        i = self._next()
        (self.out / f"{i}_quiz.json").write_text(json.dumps(
            {"q": question, "options": options, "correct": correct, "why": explanation}, indent=1), encoding="utf-8")
        self.sent.append({"kind": "quiz", "id": i, "question": question})
        return i
