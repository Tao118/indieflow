"""SQLAlchemy 异步引擎与 Session 工厂。"""
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

# 异步引擎
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
)

# 异步 Session 工厂
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """声明基类，所有 ORM 模型继承此类。"""

    pass


async def get_db() -> AsyncSession:
    """FastAPI 依赖：获取数据库 Session。"""
    async with async_session_factory() as session:
        yield session
