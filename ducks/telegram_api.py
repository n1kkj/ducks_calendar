import http.client
import json
import os
import re
import sys
from urllib.parse import urlsplit

TELEGRAM_HOST = "api.telegram.org"


def get_bot_name(token: str, proxy_url: str) -> str:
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

    try:
        connection = http.client.HTTPSConnection(proxy.hostname, proxy.port, timeout=15)
        try:
            connection.set_tunnel(TELEGRAM_HOST, 443)
            connection.request("GET", f"/bot{token}/getMe", headers={"Host": TELEGRAM_HOST})
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError(f"Bot API вернул HTTP {response.status}.")
            data = json.loads(response.read(65536))
        finally:
            connection.close()
    except (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeError):
        raise ValueError("Запрос к Bot API через прокси завершился ошибкой.") from None
    if not isinstance(data, dict) or data.get("ok") is not True:
        raise ValueError("Bot API не подтвердил данные бота.")
    result = data.get("result")
    name = result.get("username") if isinstance(result, dict) else None
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise ValueError("Bot API не вернул имя пользователя бота.")
    return name


def main() -> int:
    try:
        name = get_bot_name(
            os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_PROXY_URL", ""),
        )
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Bot API через прокси доступен. Бот: @{name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
