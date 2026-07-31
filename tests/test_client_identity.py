import pytest

from app.client_identity import normalize_ip, participant_id_for_ip


def test_normalize_ip_handles_ipv4_and_mapped_ipv6():
    assert normalize_ip("192.0.2.10") == "192.0.2.10"
    assert normalize_ip("2001:0db8::1") == "2001:db8::1"
    assert normalize_ip("::ffff:192.0.2.10") == "192.0.2.10"


def test_ip_identity_is_stable_secret_scoped_and_not_plaintext():
    first = participant_id_for_ip("192.0.2.10", "secret-a")
    assert first == participant_id_for_ip("192.0.2.10", "secret-a")
    assert first != participant_id_for_ip("192.0.2.11", "secret-a")
    assert first != participant_id_for_ip("192.0.2.10", "secret-b")
    assert "192.0.2.10" not in first


def test_invalid_ip_is_rejected():
    with pytest.raises(ValueError):
        normalize_ip("not-an-ip")
