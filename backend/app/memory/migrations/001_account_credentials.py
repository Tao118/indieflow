"""迁移脚本：Account 模型扩展字段。

Task 1：扩展 Account 模型与数据库迁移。

新增字段：
- credentials_encrypted: JSON 格式多字段凭证加密存储（替代 access_token_encrypted）
- auth_type: 接入方式（oauth / cookies / qrcode / manual）
- refresh_token_encrypted: OAuth 刷新令牌加密存储
- token_expires_at: Token 过期时间
- account_status: 账号状态（active / expired / needs_reauth / error）

数据迁移：
- 将旧 access_token_encrypted 的值转为 credentials_encrypted
  格式：{"access_token": "旧值"}（仅做 JSON 包装，不做加密，加密由上层处理）
- 设置默认值：auth_type='manual', account_status='active'

执行：
    python -m app.memory.migrations.001_account_credentials

或在 backend 目录下：
    python -m app.memory.migrations.001_account_credentials

注意：保留旧 access_token_encrypted 字段不删除（向后兼容）。
"""
from __future__ import annotations

import json
import logging
import sys

from sqlalchemy import create_engine, inspect, text

from app.config import settings

logger = logging.getLogger(__name__)

TABLE_NAME = "accounts"

# 待新增字段定义：(字段名, DDL 类型字符串, 是否可为 NULL)
NEW_COLUMNS: list[tuple[str, str, bool]] = [
    ("credentials_encrypted", "TEXT", True),
    ("auth_type", "VARCHAR(16)", False),
    ("refresh_token_encrypted", "TEXT", True),
    ("token_expires_at", "TIMESTAMP WITH TIME ZONE", True),
    ("account_status", "VARCHAR(16)", False),
]

# 字段默认值（用于 NOT NULL 字段的回填与 server_default）
COLUMN_DEFAULTS: dict[str, str] = {
    "auth_type": "manual",
    "account_status": "active",
}


def _get_sync_url(async_url: str) -> str:
    """将异步 DATABASE_URL 转为同步 URL（asyncpg -> psycopg2）。"""
    if "+asyncpg" in async_url:
        return async_url.replace("+asyncpg", "+psycopg2")
    if "+psycopg" in async_url and "+psycopg2" not in async_url:
        return async_url.replace("+psycopg", "+psycopg2")
    return async_url


def _existing_columns(inspector: inspect, table_name: str) -> set[str]:
    """获取表中已存在的字段名集合。"""
    if not inspector.has_table(table_name):
        return set()
    return {col["name"] for col in inspector.get_columns(table_name)}


def _add_columns(conn, existing: set[str]) -> list[str]:
    """新增缺失字段，返回实际新增的字段名列表。"""
    added: list[str] = []
    for col_name, col_type, nullable in NEW_COLUMNS:
        if col_name in existing:
            logger.info("字段 %s.%s 已存在，跳过", TABLE_NAME, col_name)
            continue
        null_clause = "" if nullable else " NOT NULL"
        default_value = COLUMN_DEFAULTS.get(col_name)
        default_clause = ""
        if not nullable and default_value is not None:
            default_clause = f" DEFAULT '{default_value}'"
        ddl = f"ALTER TABLE {TABLE_NAME} ADD COLUMN {col_name} {col_type}{null_clause}{default_clause}"
        logger.info("执行: %s", ddl)
        conn.execute(text(ddl))
        added.append(col_name)
    return added


def _migrate_data(conn) -> int:
    """将旧 access_token_encrypted 的值加密后写入 credentials_encrypted。

    使用 CredentialManager Fernet 加密，确保迁移后格式与新数据一致。
    仅处理 credentials_encrypted 为空且 access_token_encrypted 非空的记录。
    返回迁移的记录数。
    """
    # 检查 access_token_encrypted 字段是否存在
    inspector = inspect(conn)
    existing = _existing_columns(inspector, TABLE_NAME)
    if "access_token_encrypted" not in existing or "credentials_encrypted" not in existing:
        logger.info("缺少 access_token_encrypted 或 credentials_encrypted 字段，跳过数据迁移")
        return 0

    # 使用 CredentialManager 加密迁移数据
    from app.services.credential_manager import get_credential_manager
    cred_manager = get_credential_manager()

    # 逐行迁移：JSON 包装 + Fernet 加密
    select_sql = text(
        f"SELECT id, access_token_encrypted FROM {TABLE_NAME} "
        f"WHERE credentials_encrypted IS NULL "
        f"AND access_token_encrypted IS NOT NULL "
        f"AND access_token_encrypted <> ''"
    )
    update_sql = text(
        f"UPDATE {TABLE_NAME} SET credentials_encrypted = :cred WHERE id = :id"
    )

    rows = conn.execute(select_sql).fetchall()
    migrated = 0
    for row in rows:
        row_id = row[0]
        old_token = row[1]
        # JSON 包装后 Fernet 加密，格式与新数据一致
        encrypted = cred_manager.encrypt_credentials({"access_token": old_token})
        conn.execute(update_sql, {"cred": encrypted, "id": row_id})
        migrated += 1
    logger.info("数据迁移完成：共迁移 %d 条记录（已 Fernet 加密）", migrated)
    return migrated


def _set_server_defaults(conn) -> None:
    """为 NOT NULL 字段设置 server_default，确保后续插入有默认值。"""
    for col_name, default_value in COLUMN_DEFAULTS.items():
        ddl = (
            f"ALTER TABLE {TABLE_NAME} "
            f"ALTER COLUMN {col_name} SET DEFAULT '{default_value}'"
        )
        logger.info("执行: %s", ddl)
        conn.execute(text(ddl))


def upgrade() -> None:
    """执行迁移：新增字段 + 数据迁移 + 设置默认值。"""
    sync_url = _get_sync_url(settings.DATABASE_URL)
    logger.info("连接数据库: %s", sync_url)
    engine = create_engine(sync_url, echo=False)

    with engine.begin() as conn:
        inspector = inspect(conn)
        if not inspector.has_table(TABLE_NAME):
            logger.error("表 %s 不存在，请先执行初始迁移", TABLE_NAME)
            sys.exit(1)

        existing = _existing_columns(inspector, TABLE_NAME)
        logger.info("当前字段: %s", sorted(existing))

        # 1. 新增字段
        added = _add_columns(conn, existing)

        # 2. 数据迁移：旧 access_token_encrypted -> credentials_encrypted
        if "credentials_encrypted" in (existing | set(added)):
            _migrate_data(conn)

        # 3. 设置 server_default
        _set_server_defaults(conn)

    engine.dispose()
    logger.info("迁移完成")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    upgrade()
