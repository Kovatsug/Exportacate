"""Base model with common fields and utilities."""

from datetime import datetime
from typing import Annotated

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


# Type annotations for common columns
created_at_annotation = Annotated[
    datetime,
    mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    ),
]

updated_at_annotation = Annotated[
    datetime,
    mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    ),
]


class TimestampMixin:
    """Mixin to add created_at and updated_at columns."""

    created_at: Mapped[created_at_annotation]
    updated_at: Mapped[updated_at_annotation]
