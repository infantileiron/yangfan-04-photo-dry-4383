from datetime import date, datetime

from sqlalchemy import JSON, Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, new_id, utcnow


class BookingOrder(Base):
    __tablename__ = "booking_orders"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    key: Mapped[str] = mapped_column(String(36), unique=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"))
    team: Mapped[str] = mapped_column(String(20))
    slot_date: Mapped[date] = mapped_column(Date, index=True)
    actor: Mapped[str] = mapped_column(String(160))
    items: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
