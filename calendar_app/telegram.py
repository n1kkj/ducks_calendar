import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from django.conf import settings


def verified_user_id(init_data: str) -> int | None:
    if not init_data or len(init_data) > 8192 or not settings.TELEGRAM_BOT_TOKEN:
        return None
    try:
        pairs = parse_qsl(init_data, strict_parsing=True, max_num_fields=32, errors="strict")
        fields = dict(pairs)
        if len(fields) != len(pairs):
            return None
        if any(not key.isidentifier() or "\n" in value or "\r" in value for key, value in pairs):
            return None
        supplied_hash = fields.pop("hash")
        if len(supplied_hash) != 64 or not supplied_hash.isascii():
            return None
        check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
        secret = hmac.digest(b"WebAppData", settings.TELEGRAM_BOT_TOKEN.encode(), hashlib.sha256)
        expected_hash = hmac.digest(secret, check_string.encode(), hashlib.sha256).hex()
        if not hmac.compare_digest(supplied_hash, expected_hash):
            return None
        age = int(time.time()) - int(fields["auth_date"])
        if not 0 <= age <= settings.TELEGRAM_INIT_DATA_MAX_AGE:
            return None
        telegram_id = json.loads(fields["user"])["id"]
    except (KeyError, TypeError, ValueError):
        return None
    if type(telegram_id) is int and 0 < telegram_id <= 2**52 - 1:
        return telegram_id
    return None
