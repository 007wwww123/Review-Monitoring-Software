from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AccountReviewDecision(Base):
    __tablename__ = "account_review_decision"

    user_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    decision: Mapped[str] = mapped_column(String(8), nullable=False)
    action: Mapped[str] = mapped_column(String(6), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
