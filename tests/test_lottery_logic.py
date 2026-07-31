from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.config import get_settings
from app.lottery import instant_should_win, pair_winners_and_prizes, prize_limit, timed_prize_unlock_at


def test_prize_limit_respects_config_inventory_and_participants():
    assert prize_limit(3, inventory_count=10, participant_count=8) == 3
    assert prize_limit(20, inventory_count=10, participant_count=8) == 8
    assert prize_limit(None, inventory_count=4, participant_count=9) == 4


def test_pairing_ignores_surplus_inventory():
    pairs = pair_winners_and_prizes(["winner-1", "winner-2"], ["p1", "p2", "p3"], 2)

    assert pairs == [("winner-1", "p1"), ("winner-2", "p2")]


def test_instant_probability_uses_remaining_prizes_and_slots():
    assert instant_should_win(2, 5, ticket=0)
    assert instant_should_win(2, 5, ticket=1)
    assert not instant_should_win(2, 5, ticket=2)
    assert instant_should_win(5, 5, ticket=4)
    assert not instant_should_win(0, 5, ticket=0)


def test_timed_prize_unlock_is_stable_and_inside_window(monkeypatch):
    monkeypatch.setenv("PRIZE_ENCRYPTION_KEY", "unlock-test-key")
    get_settings.cache_clear()
    published = datetime.now(timezone.utc)
    campaign = SimpleNamespace(id=7, published_at=published, end_time=published + timedelta(hours=1))

    first = timed_prize_unlock_at(campaign, 42)

    assert published <= first <= campaign.end_time
    assert timed_prize_unlock_at(campaign, 42) == first
    get_settings.cache_clear()
