import base64
import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import get_settings


AAD = b"lottery-prize:v1"


def _key() -> bytes:
    secret = get_settings().prize_encryption_key
    if not secret:
        raise RuntimeError("PRIZE_ENCRYPTION_KEY 未配置")
    return hashlib.sha256(secret.encode("utf-8")).digest()


def encrypt_prize(value: dict[str, Any]) -> str:
    nonce = os.urandom(12)
    plaintext = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ciphertext = AESGCM(_key()).encrypt(nonce, plaintext, AAD)
    return "v1." + base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def decrypt_prize(value: str) -> dict[str, Any]:
    version, separator, encoded = value.partition(".")
    if version != "v1" or not separator:
        raise ValueError("不支持的奖品密文格式")
    raw = base64.urlsafe_b64decode(encoded.encode("ascii"))
    plaintext = AESGCM(_key()).decrypt(raw[:12], raw[12:], AAD)
    result = json.loads(plaintext)
    if not isinstance(result, dict):
        raise ValueError("奖品解密结果格式错误")
    return result


def prize_payload(prize: Any) -> dict[str, Any] | None:
    if prize is None:
        return None
    return decrypt_prize(prize.encrypted_data)
