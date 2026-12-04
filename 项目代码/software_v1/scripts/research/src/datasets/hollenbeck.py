"""Hollenbeck 假评论数据集加载器（He et al., PNAS 2022）。

数据来源：`_download/public_reviews.zip` 内的 `public_reviews_dataset_cleaned.csv`
（23 列，381,734 行）。可直接从 zip 读取，也可读解压后的 csv / csv.gz。

## 标签（方案 E，见 docs/hollenbeck-data-profile.md §3）

源数据的四个标签列都是**三态**（True / False / 空），且标签定义在 **reviewer 级**：

1. `reviewer_labeled_fake`   = True  → fake（卖家招募刷评的直证）
2. `reviewer_labeled_fake`   = False → honest（经核查**不是**招募刷评者）
3. `reviewer_labeled_honest` = True  → honest
4. `reviewer_labeled_honest` = False → unlabeled（"不是诚实评论者"不足以判为刷评）
5. 以上皆空 → 用 `reviewer_classified_fake/honest` 填补
6. 仍然为空 → unlabeled（-1）

> ⚠️ 关键：`labeled_fake == False` **不是"未标注"**，而是显式非刷评。
> 早先把 False 当空值，把可用标签低估了 2.4 倍。

## 协议约束（experiments.md §1 G0）

- 未知布尔值必须**报错**，不得静默映射为"空"或"False"；
- 不得静默丢数据：坏行抛 `LoadError`（strict）或显式计入 `report.dropped`；
- 稳定行键 = CSV 记录序号（表头不算），保证可追溯。

## 明确不作标签的列

- `review_is_removed_by_amazon`：Amazon 自身判定，用作标签会与任务目标循环论证，
  仅作辅助分析（本加载器读入 metadata 但不参与 label）；
- `fake_review_product`：本文件里 100% 为真，商品维度无区分力。
"""
from __future__ import annotations

import csv
import gzip
import io
import math
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Iterator

from ..data import Review
from ..history_features import Event

FAKE, HONEST, UNLABELED = 1, 0, -1
LABEL_NAMES = {FAKE: "fake", HONEST: "honest", UNLABELED: "unlabeled"}

#: zip 内的默认成员名
ZIP_MEMBER = "public_reviews_dataset_cleaned.csv"

#: 参与标签构造的四列
LABEL_COLUMNS = (
    "reviewer_labeled_fake",
    "reviewer_labeled_honest",
    "reviewer_classified_fake",
    "reviewer_classified_honest",
)

#: 只作辅助分析、不进标签的列
AUX_COLUMNS = (
    "review_is_removed_by_amazon",
    "fake_review_product",
    "fake_review_campaign_start_date",
)

REQUIRED_COLUMNS = (
    "asin",
    "reviewer_id",
    "review_text",
    "review_rating",
    "review_date",
) + LABEL_COLUMNS

_TRUE = {"true", "1", "1.0"}
_FALSE = {"false", "0", "0.0"}


class LoadError(ValueError):
    """致命数据错误：应中止而非静默跳过。"""


@dataclass
class LoadReport:
    """加载审计记录（G0 报告用）。"""

    total_rows: int = 0
    loaded: int = 0
    dropped_rows: list[tuple[int, str]] = field(default_factory=list)  # (行键, 原因)
    label_counts: dict[str, int] = field(default_factory=dict)
    rule_counts: dict[str, int] = field(default_factory=dict)
    reviewer_disagreement: int = 0

    def as_dict(self) -> dict:
        return {
            "total_rows": self.total_rows,
            "loaded": self.loaded,
            "dropped": len(self.dropped_rows),
            "dropped_sample": self.dropped_rows[:20],
            "label_counts": dict(self.label_counts),
            "rule_counts": dict(self.rule_counts),
            "reviewer_disagreement": self.reviewer_disagreement,
        }


def tri_state(value: str | None) -> str:
    """把源数据的布尔列归一化为 'T' / 'F' / ''（空）。

    未知取值必须抛错：协议禁止把无法识别的值当成"空"或"False"。
    """
    s = (value or "").strip().lower()
    if s == "":
        return ""
    if s in _TRUE:
        return "T"
    if s in _FALSE:
        return "F"
    raise LoadError(f"未知布尔取值 {value!r}（只接受 True/False/1/0/空）")


def derive_row_label(row: dict) -> tuple[int, str]:
    """方案 E：返回 (标签, 命中的规则名)。

    规则按优先级短路；返回的规则名用于审计各条规则的贡献量。
    """
    lf = tri_state(row.get("reviewer_labeled_fake"))
    lh = tri_state(row.get("reviewer_labeled_honest"))
    cf = tri_state(row.get("reviewer_classified_fake"))
    ch = tri_state(row.get("reviewer_classified_honest"))

    if lf == "T":
        return FAKE, "labeled_fake=T"
    if lf == "F":
        return HONEST, "labeled_fake=F"
    if lh == "T":
        return HONEST, "labeled_honest=T"
    if lh == "F":
        # "不是诚实评论者" 不等于 "是招募刷评者"，不足以判 fake
        return UNLABELED, "labeled_honest=F(unlabeled)"
    if cf == "T" and ch != "T":
        return FAKE, "classified_fake=T"
    if ch == "T" and cf != "T":
        return HONEST, "classified_honest=T"
    if cf == "T" and ch == "T":
        return UNLABELED, "classified_conflict(unlabeled)"
    return UNLABELED, "no_label"


@contextmanager
def open_text_stream(path: str | Path):
    """打开 csv / csv.gz / 含单一 csv 的 zip，返回 UTF-8 文本流。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".zip":
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not names:
                raise LoadError(f"zip 内没有 csv：{path}")
            member = ZIP_MEMBER if ZIP_MEMBER in names else names[0]
            with zf.open(member) as raw:
                yield io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="")
    elif suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8-sig", errors="replace", newline="") as stream:
            yield stream
    else:
        with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as stream:
            yield stream


def iter_hollenbeck(
    path: str | Path,
    max_rows: int | None = None,
    *,
    strict: bool = True,
    report: LoadReport | None = None,
) -> Iterator[Review]:
    """逐行产出 `Review`；标签在 `metadata['label']`（1 fake / 0 honest / -1 unlabeled）。"""
    if max_rows is not None and max_rows < 0:
        raise ValueError("max_rows 必须非负")
    rep = report if report is not None else LoadReport()
    loaded_here = 0

    with open_text_stream(path) as stream:
        reader = csv.DictReader(stream)
        header = reader.fieldnames or []
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise LoadError(f"缺少必需列 {missing}；实际列头 {header}")
        if max_rows == 0:
            return

        for i, row in enumerate(reader):
            key = i + 1  # 稳定行键：CSV 记录序号（表头不算）
            rep.total_rows += 1
            try:
                review = _row_to_review(row, key, rep)
            except LoadError:
                if strict:
                    raise
                _drop(rep, key, "见上一条错误", strict=False)
                continue
            if review is None:
                continue
            rep.loaded += 1
            rep.label_counts[LABEL_NAMES[int(review.metadata["label"])]] = (
                rep.label_counts.get(LABEL_NAMES[int(review.metadata["label"])], 0) + 1
            )
            yield review
            loaded_here += 1
            if max_rows is not None and loaded_here >= max_rows:
                return


def _row_to_review(row: dict, key: int, rep: LoadReport) -> Review | None:
    asin = (row.get("asin") or "").strip()
    reviewer = (row.get("reviewer_id") or "").strip()
    text = row.get("review_text") or ""
    date_s = (row.get("review_date") or "").strip()

    if not asin or not reviewer:
        _drop(rep, key, "缺少 asin/reviewer_id", True)
        return None
    if not text.strip():
        _drop(rep, key, "review_text 为空", True)
        return None
    try:
        day = date.fromisoformat(date_s)
    except (ValueError, TypeError):
        _drop(rep, key, f"review_date 非法: {date_s!r}", True)
        return None
    try:
        rating = float(row.get("review_rating") or "")
    except (ValueError, TypeError):
        _drop(rep, key, f"review_rating 非法: {row.get('review_rating')!r}", True)
        return None
    if not math.isfinite(rating) or rating not in (1.0, 2.0, 3.0, 4.0, 5.0):
        _drop(rep, key, f"review_rating 越界: {rating}", True)
        return None

    label, rule = derive_row_label(row)
    rep.rule_counts[rule] = rep.rule_counts.get(rule, 0) + 1

    return Review(
        text=text,
        rating=rating,
        user_id=reviewer,
        product_id=asin,
        timestamp=float(day.toordinal()),
        metadata={
            "row_key": key,
            "label": label,
            "rule": rule,
            "day": day.toordinal(),
            "date": day.isoformat(),
            "title": (row.get("review_title") or "").strip(),
            "removed_by_amazon": _safe_tri(row.get("review_is_removed_by_amazon")),
            "campaign_start": (row.get("fake_review_campaign_start_date") or "").strip(),
        },
    )


def _safe_tri(value) -> str:
    """辅助列取值异常时返回 ''（不阻断加载，因为它不进标签）。"""
    try:
        return tri_state(value)
    except LoadError:
        return "?"


def _drop(rep: LoadReport, key: int, reason: str, strict: bool) -> None:
    rep.dropped_rows.append((key, reason))
    if strict:
        raise LoadError(f"第 {key} 条记录数据错误：{reason}")


def load_hollenbeck(path, max_rows=None, *, strict=True, report=None) -> list[Review]:
    return list(iter_hollenbeck(path, max_rows, strict=strict, report=report))


# --------------------------------------------------------------------------
# 实验用紧凑结构
# --------------------------------------------------------------------------


@dataclass
class HollenbeckData:
    """按日期排序的紧凑视图，供三个特征专家 + 文本专家使用。

    `texts` 始终是**正文**（S 的历史 Jaccard、G 的组内相似度都基于它，
    不能混入标题，否则会改变 S/G 的定义）。标题单独放在 `titles`。
    """

    events: list[Event]                  # 按 (day, record) 升序
    texts: dict[int, str]                # record -> 正文
    row_labels: dict[int, int]           # record -> 1/0/-1
    reviewer_labels: dict[str, int]      # reviewer -> 1/0/-1
    report: LoadReport
    titles: dict[int, str] = field(default_factory=dict)   # record -> 标题

    @property
    def n(self) -> int:
        return len(self.events)

    def labeled_records(self, label: int | None = None) -> list[int]:
        if label is None:
            return [r for r, v in self.row_labels.items() if v >= 0]
        return [r for r, v in self.row_labels.items() if v == label]


def build_data(reviews: list[Review], report: LoadReport) -> HollenbeckData:
    """把 Review 列表折叠成 HollenbeckData，并做 reviewer 级一致性检查。"""
    events: list[Event] = []
    texts: dict[int, str] = {}
    titles: dict[int, str] = {}
    row_labels: dict[int, int] = {}
    per_reviewer: dict[str, set[int]] = {}

    for r in reviews:
        rec = int(r.metadata["row_key"])
        events.append(Event(rec, int(r.metadata["day"]), r.user_id, r.product_id, r.rating))
        texts[rec] = r.text
        titles[rec] = str(r.metadata.get("title") or "")
        row_labels[rec] = int(r.metadata["label"])
        if row_labels[rec] >= 0:
            per_reviewer.setdefault(r.user_id, set()).add(row_labels[rec])

    reviewer_labels: dict[str, int] = {}
    for user, labels in per_reviewer.items():
        if len(labels) > 1:
            report.reviewer_disagreement += 1
            # 冲突时不给该 reviewer 标签（避免把矛盾信号喂进监督）
            reviewer_labels[user] = UNLABELED
        else:
            reviewer_labels[user] = labels.pop()

    events.sort(key=lambda e: (e.day, e.record))
    return HollenbeckData(events, texts, row_labels, reviewer_labels, report, titles)


def load_hollenbeck_data(path, max_rows=None, *, strict=True) -> HollenbeckData:
    report = LoadReport()
    reviews = load_hollenbeck(path, max_rows, strict=strict, report=report)
    data = build_data(reviews, report)
    if report.loaded != len(data.events):
        raise LoadError("加载行数与事件数不一致")
    return data
