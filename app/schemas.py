from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


Mode = Literal["instant", "participant_count", "end_time"]


class CampaignCreate(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$")
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    mode: Mode
    participant_target: int | None = Field(default=None, gt=0)
    prize_count: int | None = Field(default=None, gt=0)
    end_time: datetime | None = None

    @field_validator("slug")
    @classmethod
    def normalize_slug(cls, value: str) -> str:
        return value.strip().lower()

    @model_validator(mode="after")
    def validate_mode_fields(self) -> "CampaignCreate":
        if self.mode == "instant":
            if (self.participant_target is None) == (self.end_time is None):
                raise ValueError("即抽即发模式必须且只能选择总参与人数或总时间")
            if self.prize_count is not None:
                raise ValueError("即抽即发模式的中奖份数由导入的奖品库存决定")
        if self.mode == "participant_count" and self.participant_target is None:
            raise ValueError("人数开奖模式必须设置目标参与人数")
        if self.mode == "end_time" and self.end_time is None:
            raise ValueError("定时开奖模式必须设置结束时间")
        if self.end_time is not None:
            if self.end_time.tzinfo is None:
                raise ValueError("结束时间必须包含时区")
            if self.end_time <= datetime.now(timezone.utc):
                raise ValueError("结束时间必须晚于当前时间")
        if self.mode != "instant" and self.prize_count is None:
            raise ValueError("统一开奖模式必须设置中奖人数")
        return self


class PrizeImportResult(BaseModel):
    detected_format: str
    valid_count: int
    imported_count: int
    preview: list[dict[str, Any]]
    errors: list[str]
