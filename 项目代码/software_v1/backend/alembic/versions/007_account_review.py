"""Store the current human decision per D3 account."""

from alembic import op
import sqlalchemy as sa

revision = "007_account_review"
down_revision = "006_review_history_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_context().dialect.name != "sqlite":
        return
    op.create_table(
        "account_review_decision",
        sa.Column("user_key", sa.String(64), primary_key=True),
        sa.Column("decision", sa.String(8), nullable=False),
        sa.Column("action", sa.String(6), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("decision IN ('approved', 'rejected')", name="ck_account_review_decision"),
        sa.CheckConstraint("action IN ('keep', 'review', 'block')", name="ck_account_review_action"),
    )


def downgrade() -> None:
    if op.get_context().dialect.name == "sqlite":
        op.drop_table("account_review_decision")
