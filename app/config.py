from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://lottery:lottery@db:5432/lottery"
    admin_token: str = "change-me"
    ip_hash_secret: str = ""
    prize_encryption_key: str = ""
    trust_proxy: bool = False
    draw_scan_seconds: int = 15

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
