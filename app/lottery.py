import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from .models import Campaign, Participation, Prize
from .prize_crypto import prize_payload
from .config import get_settings


class LotteryError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def prize_limit(prize_count: int | None, inventory_count: int, participant_count: int) -> int:
    requested = inventory_count if prize_count is None else prize_count
    return min(requested, inventory_count, participant_count)


def pair_winners_and_prizes(winners: list, inventory: list, limit: int) -> list[tuple]:
    return list(zip(winners, inventory[:limit], strict=True))


def instant_should_win(remaining_prizes: int, remaining_slots: int, ticket: int | None = None) -> bool:
    if remaining_prizes <= 0 or remaining_slots <= 0:
        return False
    if remaining_prizes >= remaining_slots:
        return True
    drawn = secrets.randbelow(remaining_slots) if ticket is None else ticket
    return drawn < remaining_prizes


def timed_prize_unlock_at(campaign: Campaign, prize_id: int) -> datetime:
    if campaign.published_at is None or campaign.end_time is None:
        raise LotteryError("即时定时活动缺少发布时间或结束时间", 500)
    duration = max((campaign.end_time - campaign.published_at).total_seconds(), 0)
    secret = get_settings().prize_encryption_key.encode("utf-8")
    digest = hmac.new(secret, f"unlock:{campaign.id}:{prize_id}".encode(), hashlib.sha256).digest()
    fraction = int.from_bytes(digest, "big") / (1 << 256)
    return campaign.published_at + timedelta(seconds=duration * fraction)


def serialize_prize(prize: Prize | None) -> dict[str, Any] | None:
    return prize_payload(prize)


def serialize_participation(participation: Participation) -> dict[str, Any]:
    return {
        "participant_id": participation.participant_id,
        "name": participation.name,
        "is_winner": participation.is_winner,
        "prize": serialize_prize(participation.prize),
        "created_at": participation.created_at,
    }


def _get_campaign_locked(session: Session, *, campaign_id: int | None = None, slug: str | None = None) -> Campaign:
    query = select(Campaign).with_for_update()
    query = query.where(Campaign.id == campaign_id) if campaign_id is not None else query.where(Campaign.slug == slug)
    campaign = session.scalar(query)
    if campaign is None:
        raise LotteryError("活动不存在", 404)
    return campaign


def draw_campaign_locked(session: Session, campaign: Campaign) -> int:
    if campaign.status == "completed":
        return 0
    if campaign.mode == "instant":
        raise LotteryError("即抽即发活动不执行统一开奖")
    if campaign.status != "open":
        raise LotteryError("活动尚未发布")

    inventory = list(
        session.scalars(
            select(Prize)
            .where(Prize.campaign_id == campaign.id, Prize.assigned_participation_id.is_(None))
            .order_by(Prize.id)
            .with_for_update(skip_locked=True)
        )
    )
    participant_total = session.scalar(
        select(func.count()).select_from(Participation).where(Participation.campaign_id == campaign.id)
    ) or 0
    limit = prize_limit(campaign.prize_count, len(inventory), participant_total)
    winners = list(
        session.scalars(
            select(Participation)
            .where(Participation.campaign_id == campaign.id)
            .order_by(func.random())
            .limit(limit)
            .with_for_update()
        )
    )
    now = datetime.now(timezone.utc)
    for participation, prize in pair_winners_and_prizes(winners, inventory, limit):
        participation.is_winner = True
        prize.assigned_participation_id = participation.id
        prize.assigned_at = now
    campaign.status = "completed"
    campaign.completed_at = now
    session.flush()
    return len(winners)


def draw_campaign(session: Session, campaign_id: int) -> int:
    with session.begin():
        campaign = _get_campaign_locked(session, campaign_id=campaign_id)
        return draw_campaign_locked(session, campaign)


def maybe_draw_due(session: Session, campaign_id: int) -> bool:
    with session.begin():
        campaign = _get_campaign_locked(session, campaign_id=campaign_id)
        if campaign.status != "open" or campaign.mode == "instant":
            return False
        participant_total = session.scalar(
            select(func.count()).select_from(Participation).where(Participation.campaign_id == campaign.id)
        ) or 0
        due = (
            campaign.mode == "participant_count"
            and participant_total >= (campaign.participant_target or 0)
        ) or (
            campaign.mode == "end_time"
            and campaign.end_time is not None
            and campaign.end_time <= datetime.now(timezone.utc)
        )
        if due:
            draw_campaign_locked(session, campaign)
        return due


def participate(session: Session, slug: str, participant_id: str, name: str) -> tuple[Campaign, Participation, bool]:
    try:
        campaign = _get_campaign_locked(session, slug=slug)
        existing = session.scalar(
            select(Participation)
            .options(joinedload(Participation.prize))
            .where(
                Participation.campaign_id == campaign.id,
                Participation.participant_id == participant_id,
            )
        )
        if existing:
            session.commit()
            return campaign, existing, False
        if campaign.status != "open":
            raise LotteryError("活动未开放或已结束", 409)
        if campaign.mode == "end_time" and campaign.end_time and campaign.end_time <= datetime.now(timezone.utc):
            draw_campaign_locked(session, campaign)
            session.commit()
            raise LotteryError("活动已到结束时间，请查询开奖结果", 409)

        participation = Participation(
            campaign_id=campaign.id,
            participant_id=participant_id,
            name=name,
        )
        session.add(participation)
        session.flush()

        if campaign.mode == "instant":
            total = session.scalar(
                select(func.count()).select_from(Participation).where(
                    Participation.campaign_id == campaign.id
                )
            ) or 0
            inventory = list(
                session.scalars(
                    select(Prize)
                    .where(
                        Prize.campaign_id == campaign.id,
                        Prize.assigned_participation_id.is_(None),
                    )
                    .with_for_update(skip_locked=True)
                )
            )
            prize = None
            if campaign.participant_target is not None:
                remaining_slots = campaign.participant_target - total + 1
                if instant_should_win(len(inventory), remaining_slots):
                    prize = secrets.choice(inventory)
            elif campaign.end_time is not None:
                now = datetime.now(timezone.utc)
                unlocked = [item for item in inventory if timed_prize_unlock_at(campaign, item.id) <= now]
                if unlocked:
                    prize = secrets.choice(unlocked)
            if prize is not None:
                participation.is_winner = True
                prize.assigned_participation_id = participation.id
                prize.assigned_at = datetime.now(timezone.utc)
            remaining = len(inventory) - (1 if prize is not None else 0)
            target_reached = campaign.participant_target is not None and total >= campaign.participant_target
            if remaining == 0 or target_reached:
                campaign.status = "completed"
                campaign.completed_at = datetime.now(timezone.utc)
        elif campaign.mode == "participant_count":
            total = session.scalar(
                select(func.count()).select_from(Participation).where(Participation.campaign_id == campaign.id)
            ) or 0
            if total >= (campaign.participant_target or 0):
                draw_campaign_locked(session, campaign)

        session.flush()
        session.refresh(participation, attribute_names=["prize"])
        session.commit()
        return campaign, participation, True
    except Exception:
        if session.in_transaction():
            session.rollback()
        raise
