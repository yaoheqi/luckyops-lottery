import time
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def init_db(attempts: int = 20, delay: float = 1.5) -> None:
    from . import models  # noqa: F401

    for attempt in range(attempts):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            Base.metadata.create_all(engine)
            with engine.begin() as connection:
                connection.execute(
                    text("ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ")
                )
            return
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)
