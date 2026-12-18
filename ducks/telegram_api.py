import http.client
import json
import os
import re
import secrets
import sys
from urllib.parse import urlsplit

TELEGRAM_HOST = "api.telegram.org"


class TelegramError(ValueError):
    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class TelegramClient:
    def __init__(self, token: str, proxy_url: str) -> None:
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise ValueError("Укажите токен бота в TELEGRAM_BOT_TOKEN.")
        try:
            proxy = urlsplit(proxy_url)
            if (
                proxy.scheme != "http" or not proxy.hostname or not proxy.port
                or proxy.username is not None or proxy.path not in ("", "/")
                or proxy.query or proxy.fragment
            ):
                raise ValueError
        except ValueError:
            raise ValueError("Укажите HTTP-прокси с портом в TELEGRAM_PROXY_URL.") from None
        self.token = token
        self.proxy_host = proxy.hostname
        self.proxy_port = proxy.port

    @classmethod
    def from_environment(cls):
        return cls(os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_PROXY_URL", ""))

    def call(self, method: str, payload: dict, timeout: int = 15) -> object:
        return self._post(method, json.dumps(payload).encode(), "application/json", timeout)

    def set_avatar(self, jpeg: bytes) -> None:
        boundary = secrets.token_hex(24)
        photo = json.dumps({"type": "static", "photo": "attach://avatar"})
        body = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="photo"\r\n\r\n{photo}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="avatar"; filename="date.jpg"\r\n'
            'Content-Type: image/jpeg\r\n\r\n'
        ).encode() + jpeg + f"\r\n--{boundary}--\r\n".encode()
        if self._post("setMyProfilePhoto", body, f"multipart/form-data; boundary={boundary}", 30) is not True:
            raise TelegramError("Telegram не подтвердил смену аватарки.")

    def _post(self, method: str, body: bytes, content_type: str, timeout: int) -> object:
        connection = http.client.HTTPSConnection(self.proxy_host, self.proxy_port, timeout=timeout)
        try:
            connection.set_tunnel(TELEGRAM_HOST, 443)
            connection.request(
                "POST", f"/bot{self.token}/{method}", body=body,
                headers={"Host": TELEGRAM_HOST, "Content-Type": content_type},
            )
            response = connection.getresponse()
            if response.status != 200:
                raise TelegramError(f"Bot API вернул HTTP {response.status}.", response.status)
            data = json.loads(response.read(2_000_000))
        except (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeError):
            raise TelegramError("Запрос к Bot API через прокси завершился ошибкой.") from None
        finally:
            connection.close()
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise TelegramError("Bot API не подтвердил операцию.")
        return data.get("result")

    def send(self, chat_id: int, text: str, keyboard: list | None = None) -> None:
        payload = {"chat_id": chat_id, "text": text}
        if keyboard:
            payload["reply_markup"] = {"inline_keyboard": keyboard}
        self.call("sendMessage", payload)


def main() -> int:
    try:
        result = TelegramClient.from_environment().call("getMe", {})
        name = result.get("username") if isinstance(result, dict) else None
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_]+", name):
            raise ValueError("Bot API не вернул имя пользователя бота.")
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Bot API через прокси доступен. Бот: @{name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
