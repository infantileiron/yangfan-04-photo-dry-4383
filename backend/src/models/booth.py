from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, new_id


class Booth(Base):
    __tablename__ = "booths"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(60))


class BoothSlot(Base):
    __tablename__ = "booth_slots"
    __table_args__ = (UniqueConstraint("booth_code", "slot_date", "starts", name="one_slot_per_start"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    booth_code: Mapped[str] = mapped_column(ForeignKey("booths.code"), index=True)
    slot_date: Mapped[date] = mapped_column(Date, index=True)
    starts: Mapped[str] = mapped_column(String(5))
    ends: Mapped[str] = mapped_column(String(5))
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)
    order_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("booking_orders.id"), nullable=True)
    sample_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
