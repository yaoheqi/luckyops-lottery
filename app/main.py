import asyncio
import csv
import io
import json
import secrets
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .config import get_settings
from .client_identity import participant_id_for_ip
from .db import SessionLocal, get_db, init_db
from .lottery import LotteryError, draw_campaign, maybe_draw_due, participate, serialize_participation
from .models import Campaign, Participation, Prize
from .prize_parser import parse_prizes
from .prize_crypto import encrypt_prize, prize_payload
from .schemas import CampaignCreate, PrizeImportResult


STATIC_DIR = Path(__file__).parent / "static"


def request_participant_id(request: Request) -> str:
    if request.client is None:
        raise HTTPException(status_code=400, detail="无法识别访问来源")
    settings = get_settings()
    host = request.client.host
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            host = forwarded.split(",", 1)[0].strip()
    secret = settings.ip_hash_secret or settings.admin_token
    try:
        return participant_id_for_ip(host, secret)
    except ValueError:
        raise HTTPException(status_code=400, detail="无法识别访问来源 IP") from None


def require_admin(authorization: str | None = Header(default=None)) -> None:
    expected = get_settings().admin_token
    provided = ""
    if authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="管理员令牌无效")


def _campaign_dict(session: Session, campaign: Campaign, detail: bool = False) -> dict:
    participant_count = session.scalar(
        select(func.count()).select_from(Participation).where(Participation.campaign_id == campaign.id)
    ) or 0
    winner_count = session.scalar(
        select(func.count()).select_from(Participation).where(
            Participation.campaign_id == campaign.id, Participation.is_winner.is_(True)
        )
    ) or 0
    inventory_count = session.scalar(
        select(func.count()).select_from(Prize).where(Prize.campaign_id == campaign.id)
    ) or 0
    assigned_count = session.scalar(
        select(func.count()).select_from(Prize).where(
            Prize.campaign_id == campaign.id, Prize.assigned_participation_id.is_not(None)
        )
    ) or 0
    data = {
        "id": campaign.id,
        "slug": campaign.slug,
        "title": campaign.title,
        "description": campaign.description,
        "mode": campaign.mode,
        "status": campaign.status,
        "participant_target": campaign.participant_target,
        "prize_count": campaign.prize_count,
        "end_time": campaign.end_time,
        "published_at": campaign.published_at,
        "created_at": campaign.created_at,
        "completed_at": campaign.completed_at,
        "stats": {
            "participants": participant_count,
            "winners": winner_count,
            "inventory": inventory_count,
            "assigned": assigned_count,
            "remaining": inventory_count - assigned_count,
        },
    }
    if detail:
        participations = list(
            session.scalars(
                select(Participation)
                .options(joinedload(Participation.prize))
                .where(Participation.campaign_id == campaign.id)
                .order_by(Participation.created_at.desc())
                .limit(500)
            ).unique()
        )
        data["participations"] = [serialize_participation(item) for item in participations]
    return data


async def draw_scanner(stop: asyncio.Event) -> None:
    interval = max(get_settings().draw_scan_seconds, 2)
    while not stop.is_set():
        try:
            with SessionLocal() as session:
                ids = list(
                    session.scalars(
                        select(Campaign.id).where(
                            Campaign.status == "open",
                            Campaign.mode == "end_time",
                            Campaign.end_time <= datetime.now(timezone.utc),
                        )
                    )
                )
            for campaign_id in ids:
                with SessionLocal() as session:
                    with suppress(LotteryError):
                        maybe_draw_due(session, campaign_id)
        except Exception as exc:
            print(f"draw scanner error: {exc}", flush=True)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            pass


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(init_db)
    stop = asyncio.Event()
    task = asyncio.create_task(draw_scanner(stop))
    yield
    stop.set()
    await task


app = FastAPI(title="抽奖管理平台", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(LotteryError)
async def lottery_error_handler(_, exc: LotteryError):
    return Response(
        content=json.dumps({"detail": str(exc)}, ensure_ascii=False),
        status_code=exc.status_code,
        media_type="application/json",
    )


@app.get("/", include_in_schema=False)
def admin_page():
    return FileResponse(STATIC_DIR / "admin.html")


@app.get("/c/{slug}", include_in_schema=False)
def campaign_page(slug: str):
    return FileResponse(STATIC_DIR / "campaign.html")


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/api/admin/campaigns", dependencies=[Depends(require_admin)])
def list_campaigns(db: Session = Depends(get_db)):
    campaigns = list(db.scalars(select(Campaign).order_by(Campaign.created_at.desc())))
    return [_campaign_dict(db, campaign) for campaign in campaigns]


@app.delete("/api/admin/data", dependencies=[Depends(require_admin)])
def clear_all_data(db: Session = Depends(get_db)):
    campaign_count = db.scalar(select(func.count()).select_from(Campaign)) or 0
    db.execute(text("TRUNCATE TABLE campaigns RESTART IDENTITY CASCADE"))
    db.commit()
    return {"deleted_campaigns": campaign_count}


@app.post("/api/admin/campaigns", status_code=201, dependencies=[Depends(require_admin)])
def create_campaign(payload: CampaignCreate, db: Session = Depends(get_db)):
    campaign = Campaign(**payload.model_dump())
    db.add(campaign)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="活动标识已存在") from None
    db.refresh(campaign)
    return _campaign_dict(db, campaign)


@app.get("/api/admin/campaigns/{campaign_id}", dependencies=[Depends(require_admin)])
def campaign_detail(campaign_id: int, db: Session = Depends(get_db)):
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="活动不存在")
    return _campaign_dict(db, campaign, detail=True)


@app.post("/api/admin/campaigns/{campaign_id}/publish", dependencies=[Depends(require_admin)])
def publish_campaign(campaign_id: int, db: Session = Depends(get_db)):
    with db.begin():
        campaign = db.scalar(select(Campaign).where(Campaign.id == campaign_id).with_for_update())
        if not campaign:
            raise HTTPException(status_code=404, detail="活动不存在")
        if campaign.status != "draft":
            raise HTTPException(status_code=409, detail="只有草稿活动可以发布")
        inventory = db.scalar(select(func.count()).select_from(Prize).where(Prize.campaign_id == campaign.id)) or 0
        if inventory == 0:
            raise HTTPException(status_code=409, detail="请先导入至少一份奖品")
        if campaign.mode == "instant" and campaign.participant_target is not None:
            if campaign.participant_target < inventory:
                raise HTTPException(status_code=409, detail="总参与人数不能少于奖品库存数量")
        campaign.status = "open"
        campaign.published_at = datetime.now(timezone.utc)
    return _campaign_dict(db, campaign)


@app.post("/api/admin/campaigns/{campaign_id}/draw", dependencies=[Depends(require_admin)])
def manual_draw(campaign_id: int, db: Session = Depends(get_db)):
    count = draw_campaign(db, campaign_id)
    campaign = db.get(Campaign, campaign_id)
    return {"winner_count": count, "campaign": _campaign_dict(db, campaign)}


@app.post(
    "/api/admin/campaigns/{campaign_id}/prizes/import",
    response_model=PrizeImportResult,
    dependencies=[Depends(require_admin)],
)
async def import_prizes(
    campaign_id: int,
    text_content: str = Form(default=""),
    dry_run: bool = Form(default=True),
    file: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
):
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="活动不存在")
    if campaign.status != "draft":
        raise HTTPException(status_code=409, detail="只能向草稿活动导入奖品")
    filename = None
    content = text_content
    if file and file.filename:
        filename = file.filename
        raw = await file.read()
        if len(raw) > 5 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="文件不能超过 5 MB")
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="文件必须使用 UTF-8 编码") from None
    parsed = parse_prizes(content, filename)
    imported = 0
    if not dry_run and parsed.records and not parsed.errors:
        # End the earlier read transaction, then serialize import against publish.
        db.rollback()
        with db.begin():
            campaign = db.scalar(
                select(Campaign).where(Campaign.id == campaign_id).with_for_update()
            )
            if not campaign:
                raise HTTPException(status_code=404, detail="活动不存在")
            if campaign.status != "draft":
                raise HTTPException(status_code=409, detail="只能向草稿活动导入奖品")
            db.add_all(
                Prize(campaign_id=campaign_id, encrypted_data=encrypt_prize(record))
                for record in parsed.records
            )
            imported = len(parsed.records)
    return PrizeImportResult(
        detected_format=parsed.detected_format,
        valid_count=len(parsed.records),
        imported_count=imported,
        preview=parsed.records[:10],
        errors=parsed.errors,
    )


@app.get("/api/admin/campaigns/{campaign_id}/export", dependencies=[Depends(require_admin)])
def export_results(campaign_id: int, db: Session = Depends(get_db)):
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="活动不存在")
    rows = list(
        db.scalars(
            select(Participation)
            .options(joinedload(Participation.prize))
            .where(Participation.campaign_id == campaign_id)
            .order_by(Participation.created_at)
        ).unique()
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["participant_id", "name", "is_winner", "prize_json", "created_at"])
    for row in rows:
        writer.writerow(
            [
                row.participant_id,
                row.name,
                "yes" if row.is_winner else "no",
                json.dumps(prize_payload(row.prize), ensure_ascii=False) if row.prize else "",
                row.created_at.isoformat(),
            ]
        )
    content = "\ufeff" + output.getvalue()
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{campaign.slug}-results.csv"'},
    )


@app.get("/api/public/campaigns/{slug}")
def public_campaign(slug: str, request: Request, db: Session = Depends(get_db)):
    campaign = db.scalar(select(Campaign).where(Campaign.slug == slug))
    if not campaign:
        raise HTTPException(status_code=404, detail="活动不存在")
    if campaign.mode != "instant" and campaign.status == "open":
        campaign_id = campaign.id
        db.rollback()
        maybe_draw_due(db, campaign_id)
        campaign = db.get(Campaign, campaign_id)
    data = _campaign_dict(db, campaign)
    data.pop("stats")
    entry = db.scalar(
        select(Participation)
        .options(joinedload(Participation.prize))
        .where(
            Participation.campaign_id == campaign.id,
            Participation.participant_id == request_participant_id(request),
        )
    )
    data["result"] = serialize_participation(entry) if entry else None
    return data


@app.post("/api/public/campaigns/{slug}/participate")
def join_campaign(slug: str, request: Request, db: Session = Depends(get_db)):
    participant_id = request_participant_id(request)
    campaign, entry, created = participate(db, slug, participant_id, "IP 匿名用户")
    return {
        "created": created,
        "participant_id": participant_id,
        "campaign_status": campaign.status,
        "result": serialize_participation(entry),
    }
