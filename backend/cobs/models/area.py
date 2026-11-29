import enum
import uuid

from sqlalchemy import Boolean, Enum, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from cobs.models.base import Base, TimestampMixin


class AreaRoleType(str, enum.Enum):
    LEAD = "LEAD"
    TO = "TO"


class Area(TimestampMixin, Base):
    """A group of tournaments run by the same people."""

    __tablename__ = "areas"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)

    roles: Mapped[list["AreaRole"]] = relationship(
        back_populates="area", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        # At most one default area.
        Index(
            "ix_areas_single_default",
            "is_default",
            unique=True,
            postgresql_where=text("is_default"),
            sqlite_where=text("is_default"),
        ),
    )


class AreaRole(TimestampMixin, Base):
    """A user's role (LEAD or TO) in one area. One role per user and area."""

    __tablename__ = "area_roles"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    area_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("areas.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[AreaRoleType] = mapped_column(Enum(AreaRoleType))

    area: Mapped["Area"] = relationship(back_populates="roles")
    user: Mapped["User"] = relationship()

    __table_args__ = (
        UniqueConstraint("area_id", "user_id", name="uq_area_role_user"),
    )
