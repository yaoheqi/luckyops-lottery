from app.config import get_settings
from app.prize_crypto import decrypt_prize, encrypt_prize


def test_prize_encryption_round_trip(monkeypatch):
    monkeypatch.setenv("PRIZE_ENCRYPTION_KEY", "unit-test-secret")
    get_settings.cache_clear()
    prize = {"code": "SECRET-001", "name": "礼品卡", "amount": 100}

    encrypted = encrypt_prize(prize)

    assert encrypted.startswith("v1.")
    assert "SECRET-001" not in encrypted
    assert decrypt_prize(encrypted) == prize
    get_settings.cache_clear()


def test_prize_encryption_uses_random_nonce(monkeypatch):
    monkeypatch.setenv("PRIZE_ENCRYPTION_KEY", "unit-test-secret")
    get_settings.cache_clear()

    assert encrypt_prize({"code": "A"}) != encrypt_prize({"code": "A"})
    get_settings.cache_clear()
