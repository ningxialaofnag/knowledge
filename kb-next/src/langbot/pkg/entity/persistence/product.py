"""Product-owned conversation records shared by the new Web/chat entry."""

from __future__ import annotations

import datetime

import sqlalchemy

from .base import Base


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class ProductConversation(Base):
    """One product conversation.

    ``uuid`` is also the ``transcript.conversation_id`` for the same
    conversation.  The table is product-owned; LangBot's own tables are not
    modified by the new Web entry.
    """

    __tablename__ = 'product_conversations'

    uuid = sqlalchemy.Column(sqlalchemy.String(255), primary_key=True, unique=True)
    workspace_uuid = sqlalchemy.Column(sqlalchemy.String(36), nullable=False, index=True)
    title = sqlalchemy.Column(sqlalchemy.String(255), nullable=False, default='')
    kind = sqlalchemy.Column(sqlalchemy.String(32), nullable=False, default='chat')
    source = sqlalchemy.Column(sqlalchemy.String(32), nullable=False, default='web')
    agent_uuid = sqlalchemy.Column(sqlalchemy.String(255), nullable=True)
    model_uuid = sqlalchemy.Column(sqlalchemy.String(255), nullable=True)
    material_sid = sqlalchemy.Column(sqlalchemy.String(255), nullable=True)
    legacy = sqlalchemy.Column(sqlalchemy.Boolean, nullable=False, default=False, server_default=sqlalchemy.false())
    read_only = sqlalchemy.Column(sqlalchemy.Boolean, nullable=False, default=False, server_default=sqlalchemy.false())
    archived = sqlalchemy.Column(sqlalchemy.Boolean, nullable=False, default=False, server_default=sqlalchemy.false())
    created_at = sqlalchemy.Column(sqlalchemy.DateTime, nullable=False, default=_utcnow)
    updated_at = sqlalchemy.Column(sqlalchemy.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    meta_json = sqlalchemy.Column(sqlalchemy.Text, nullable=True)

    __table_args__ = (
        sqlalchemy.Index('ix_product_conversations_workspace_source', 'workspace_uuid', 'source'),
        sqlalchemy.Index('ix_product_conversations_workspace_updated', 'workspace_uuid', 'updated_at'),
    )


class ProductSetting(Base):
    """产品域全局设置（字段归属矩阵的唯一主）。

    ``key`` 必须在 ``product.settings.schema.PRODUCT_SETTING_KEYS`` 白名单内；
    模型/Agent/Workflow/渠道/插件等实体不写此表。
    """

    __tablename__ = 'product_settings'

    key = sqlalchemy.Column(sqlalchemy.String(128), primary_key=True)
    value_json = sqlalchemy.Column(sqlalchemy.Text, nullable=False)
    updated_at = sqlalchemy.Column(sqlalchemy.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    updated_by = sqlalchemy.Column(sqlalchemy.String(128), nullable=False, default='local-service')
    description = sqlalchemy.Column(sqlalchemy.Text, nullable=True)


class ProductSchemaMeta(Base):
    """字段归属版本、生成物哈希等产品元数据。"""

    __tablename__ = 'product_schema_meta'

    key = sqlalchemy.Column(sqlalchemy.String(128), primary_key=True)
    value_json = sqlalchemy.Column(sqlalchemy.Text, nullable=False)
    updated_at = sqlalchemy.Column(sqlalchemy.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)


__all__ = ['ProductConversation', 'ProductSetting', 'ProductSchemaMeta']
