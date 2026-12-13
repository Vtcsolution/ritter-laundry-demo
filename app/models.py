"""The tables. Everything here is demo data: sample orders, and what visitors book while trying the demo."""

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Message(Base):
    """One line in a visitor's chat. kind: text, booked, status, voucher, lead (the last four draw a card)."""
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    visitor: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))            # customer, ai, system
    kind: Mapped[str] = mapped_column(String(16), default="text")
    text: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[str] = mapped_column(Text, default="")      # JSON for a card
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ref: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    visitor: Mapped[str] = mapped_column(String(64), index=True, default="")   # "" = a sample order everyone sees
    source: Mapped[str] = mapped_column(String(16), default="chat")            # chat, voice, sample, seed
    name: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    area: Mapped[str] = mapped_column(String(80), default="")
    address: Mapped[str] = mapped_column(String(240), default="")
    day: Mapped[str] = mapped_column(String(10), default="")                   # YYYY-MM-DD
    slot: Mapped[str] = mapped_column(String(16), default="")                  # 10:00-12:00
    items: Mapped[str] = mapped_column(Text, default="")                       # what the customer said, in words
    express: Mapped[str] = mapped_column(String(12), default="standard")       # standard, next_day, same_day
    total: Mapped[int] = mapped_column(Integer, default=0)                     # AED, an estimate
    pickup_fee: Mapped[str] = mapped_column(String(24), default="free")        # free, AED 10, on request
    status: Mapped[str] = mapped_column(String(20), default="booked")
    loyalty: Mapped[int] = mapped_column(Integer, default=0)                   # sample orders only: orders this customer has done
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Lead(Base):
    """kind: commercial (a hotel or other business asking for a contract) or call (a request to be called)."""
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    visitor: Mapped[str] = mapped_column(String(64), index=True, default="")
    kind: Mapped[str] = mapped_column(String(16), default="commercial")
    business: Mapped[str] = mapped_column(String(160), default="")
    business_type: Mapped[str] = mapped_column(String(60), default="")
    volume: Mapped[str] = mapped_column(String(80), default="")
    pickup_days: Mapped[str] = mapped_column(String(120), default="")
    contact: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    area: Mapped[str] = mapped_column(String(80), default="")
    note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class VoiceCall(Base):
    """One browser call started: counted for the daily limit."""
    __tablename__ = "voice_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    visitor: Mapped[str] = mapped_column(String(64), index=True)
    address: Mapped[str] = mapped_column(String(64), index=True, default="")
    day: Mapped[str] = mapped_column(String(10), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Setting(Base):
    """Small stored values: the voice agent ids the setup script got back."""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
