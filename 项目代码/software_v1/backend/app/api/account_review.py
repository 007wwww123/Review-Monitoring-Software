import os
from datetime import date, datetime, time, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import DetectionResult, ModelVersion, ReviewEvent, SysUser
from app.models.account_review import AccountReviewDecision
from app.schemas.admin import RiskLevel
from app.schemas.common import Action, Probability, StrictModel
from app.security import current_user


def d3_database(db: Session = Depends(get_db)) -> Session:
    if not os.getenv("D3_DEMO_DIRECTORY") or db.get_bind().dialect.name != "sqlite":
        raise HTTPException(404, "账号复核仅在 D3 服务可用。")
    return db


router = APIRouter(prefix="/api/v1", tags=["account review"], dependencies=[Depends(d3_database)])


class DecisionInput(StrictModel):
    decision: Literal["approved", "rejected"]
    action: Action
    note: str = Field(default="", max_length=1000)


class DecisionResponse(DecisionInput):
    model_config = ConfigDict(from_attributes=True)

    reviewer_id: int
    reviewed_at: datetime


class AccountQueueItem(StrictModel):
    user_key: str
    result_id: int
    score: Probability
    risk_level: RiskLevel
    record_count: int
    created_at: datetime
    decision: DecisionResponse | None


class AccountQueuePage(StrictModel):
    items: list[AccountQueueItem]
    total: int
    candidate_accounts: int
    candidate_records: int


def d3_results():
    return (
        select(DetectionResult, ReviewEvent.user_key)
        .join(ReviewEvent, DetectionResult.review_event_id == ReviewEvent.id)
        .join(ModelVersion, DetectionResult.model_version_id == ModelVersion.id)
        .where(
            ModelVersion.version.startswith("d3-hollenbeck-"),
            DetectionResult.explanation["schema_version"].as_string() == "explanation.d3",
            ReviewEvent.user_key.is_not(None),
            ReviewEvent.user_key != "",
        )
    )


def account_groups(results):
    return (
        results.with_only_columns(
            ReviewEvent.user_key,
            func.max(DetectionResult.id).label("result_id"),
            func.count().label("record_count"),
        )
        .group_by(ReviewEvent.user_key)
        .subquery()
    )


@router.get("/review/accounts", response_model=AccountQueuePage)
def account_queue(
    keyword: str | None = Query(None, max_length=200),
    date_from: date | None = None,
    date_to: date | None = None,
    review_status: Literal["pending", "decided"] | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(d3_database),
    _: SysUser = Depends(current_user),
):
    candidates = d3_results().where(DetectionResult.recommendation == "review")
    all_groups = account_groups(candidates)
    candidate_accounts, candidate_records = db.execute(
        select(func.count(), func.coalesce(func.sum(all_groups.c.record_count), 0)).select_from(all_groups)
    ).one()

    if keyword:
        value = f"%{keyword}%"
        candidates = candidates.where(or_(
            ReviewEvent.user_key.ilike(value),
            ReviewEvent.external_review_id.ilike(value),
            ReviewEvent.product_key.ilike(value),
            ReviewEvent.review_text.ilike(value),
        ))
    if date_from:
        candidates = candidates.where(DetectionResult.created_at >= datetime.combine(date_from, time.min))
    if date_to:
        candidates = candidates.where(DetectionResult.created_at <= datetime.combine(date_to, time.max))

    groups = account_groups(candidates)
    joined = groups.outerjoin(AccountReviewDecision, AccountReviewDecision.user_key == groups.c.user_key)
    count = select(func.count()).select_from(joined)
    rows = (
        select(groups.c.user_key, groups.c.record_count, DetectionResult, AccountReviewDecision)
        .select_from(joined)
        .join(DetectionResult, DetectionResult.id == groups.c.result_id)
    )
    if review_status:
        decided = AccountReviewDecision.user_key.is_not(None)
        condition = decided if review_status == "decided" else ~decided
        count = count.where(condition)
        rows = rows.where(condition)

    items = [
        AccountQueueItem(
            user_key=key,
            result_id=result.id,
            score=result.explanation["account_risk"]["score"],
            risk_level=result.risk_level,
            record_count=record_count,
            created_at=result.created_at,
            decision=decision,
        )
        for key, record_count, result, decision in db.execute(
            rows.order_by(groups.c.result_id.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ]
    return AccountQueuePage(
        items=items,
        total=db.scalar(count),
        candidate_accounts=candidate_accounts,
        candidate_records=candidate_records,
    )


def result_account(result_id: int, db: Session) -> str:
    key = db.scalar(d3_results().with_only_columns(ReviewEvent.user_key).where(DetectionResult.id == result_id))
    if not key:
        raise HTTPException(404, "未找到可进行账号认定的检测结果。")
    return key


@router.get("/results/{result_id}/account-review", response_model=DecisionResponse | None)
def account_decision(result_id: int, db: Session = Depends(d3_database), _: SysUser = Depends(current_user)):
    return db.get(AccountReviewDecision, result_account(result_id, db))


@router.put("/results/{result_id}/account-review", response_model=DecisionResponse)
def save_account_decision(
    result_id: int,
    request: DecisionInput,
    db: Session = Depends(d3_database),
    user: SysUser = Depends(current_user),
):
    if user.role not in ("admin", "reviewer"):
        raise HTTPException(403, "需要审核员权限才能保存人工认定。")
    key = result_account(result_id, db)
    values = {
        "decision": request.decision,
        "action": request.action.value,
        "note": request.note.strip(),
        "reviewer_id": user.id,
        "reviewed_at": datetime.now(timezone.utc).replace(tzinfo=None),
    }
    db.execute(insert(AccountReviewDecision).values(user_key=key, **values).on_conflict_do_update(
        index_elements=[AccountReviewDecision.user_key],
        set_=values,
    ))
    db.commit()
    return DecisionResponse(**values)
