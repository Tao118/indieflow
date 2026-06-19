"""应用配置：使用 pydantic-settings 从 .env 读取配置。"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """CreatorFlow 全局配置。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 数据库
    DATABASE_URL: str = (
        "postgresql+asyncpg://creatorflow:creatorflow@localhost:5432/creatorflow"
    )

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Milvus 向量库
    MILVUS_HOST: str = "localhost"
    MILVUS_PORT: int = 19530

    # LLM API Key
    CLAUDE_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    # 安全
    SECRET_KEY: str = "change-this-in-production"
    # 用于加密博主自备 API Key
    ENCRYPTION_KEY: str = "change-this-32-byte-hex-key"

    # 飞书多维表格同步
    FEISHU_APP_ID: str = ""
    FEISHU_APP_SECRET: str = ""
    FEISHU_BASE_TOKEN: str = ""
    FEISHU_TABLE_OVERVIEW: str = ""
    FEISHU_TABLE_TRACKING: str = ""


settings = Settings()
