"""게시물끼리 견주는 계산: 비교 시점 · 순위 · 수집 상태 · 눈에 띄는 것.

비율은 시트의 반올림된 값 대신 횟수 ÷ 도달로 다시 계산한다. 반올림한 값으로 줄을 세우면
4.618%와 4.6%가 같아져 순서가 바뀐다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd

from dashboard.data import KST_ZONE, UNTAGGED

LATEST = "최신 누적"
DAY7 = "게시 후 7일"
BASES = (LATEST, DAY7)
COMPARE_DAY = 7

METRICS = ("조회수", "저장률", "공유율")
# 비율 지표 → 분자가 되는 횟수
COUNT_OF = {"저장률": "저장", "공유율": "공유"}
# 이보다 적게 본 게시물은 비율에 '도달 적음'을 붙인다. 순위에서 빼지는 않는다.
# 한두 명의 저장으로 비율이 크게 바뀐다는 주의 표시일 뿐, 믿을 수 있는 기준선은 아니다.
MIN_REACH = 300

# 수집기는 게시 후 이만큼 안의 게시물만 하루 한 번 모은다. 수집 설정과 같은 값이어야 한다.
COLLECT_DAYS = 30
# 다음 수집까지 기다려 주는 시간. 하루 한 번이지만 예약 실행이 밀려 30시간을 넘기도 한다.
COLLECT_CYCLE = timedelta(hours=36)
# 기록 사이가 이보다 벌어지면 이틀 이상 연달아 빠진 것이다. 하루 빠진 날은 상태로 알리지 않고
# missing_days로만 남긴다. 거의 모든 게시물에 하루쯤 있어서 다 표시하면 구별이 안 된다.
LONG_GAP = timedelta(days=2, hours=12)

COLLECTING = "수집 중"
ENDED = "수집 기간 종료"
SHORT = "수집 기록 부족"


# ── 비교 시점과 순위 ────────────────────────────────────────────────


def day_records(history: pd.DataFrame, day: int = COMPARE_DAY) -> pd.DataFrame:
    """게시 후 day일째의 마지막 기록. media_id가 인덱스다."""
    rows = history[history["게시후경과일"] == day]
    return rows.groupby("media_id")[["조회수", "도달", "저장", "공유"]].last()


def with_basis(posts: pd.DataFrame, history: pd.DataFrame, basis: str) -> pd.DataFrame:
    """조회수·도달·저장·공유를 비교 시점의 값으로 바꾸고 비율을 다시 계산한다.

    그 시점 기록이 없는 게시물은 값이 NaN이다. 가까운 날 값으로 대신하지 않는다.
    """
    out = posts.copy()
    if basis == DAY7:
        records = day_records(history)
        for column in ("조회수", "도달", "저장", "공유"):
            out[column] = out["media_id"].map(records[column]).astype(float)
    reach = out["도달"].where(out["도달"] > 0)
    for rate, count in COUNT_OF.items():
        out[rate] = out[count] / reach * 100
    out["도달 적음"] = out["도달"] < MIN_REACH
    return out


def rank(posts: pd.DataFrame, metric: str) -> pd.DataFrame:
    """metric이 높은 순서. 값이 없으면 뺀다. 값이 같으면 공동 순위다."""
    ranked = posts.dropna(subset=[metric]).copy()
    ranked["순위"] = ranked[metric].rank(method="min", ascending=False).astype(int)
    ranked["공동"] = ranked[metric].duplicated(keep=False)
    return ranked.sort_values([metric, "게시시각"], ascending=False)


def place(posts: pd.DataFrame, media_id: str, metric: str) -> str | None:
    """'9개 중 2위'. posts는 견줄 게시물 전체이고, 값이 없는 게시물은 세지 않는다."""
    ranked = rank(posts, metric)
    mine = ranked[ranked["media_id"] == media_id]
    if mine.empty:
        return None
    tie = "공동 " if mine["공동"].iloc[0] else ""
    return f"{len(ranked)}개 중 {tie}{mine['순위'].iloc[0]}위"


# ── 수집 상태 ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class Record:
    state: str
    last_at: pd.Timestamp | None = None  # 마지막 기록 시각(KST)
    first_day: int | None = None  # 첫 기록이 게시 후 며칠째인지
    last_day: int | None = None
    missing_days: tuple[int, ...] = ()  # 첫 기록과 마지막 기록 사이에 빠진 날


def _kst(values: pd.Series) -> pd.Series:
    when = pd.to_datetime(values, utc=True, errors="coerce", format="ISO8601")
    return when.dt.tz_convert(KST_ZONE).dt.tz_localize(None)


def record_of(published: pd.Timestamp, rows: pd.DataFrame, now: datetime) -> Record:
    """한 게시물의 수집 상태. rows는 그 게시물의 경과일 기록, now는 KST 시각(tz 없음).

    '30일째 기록이 있는가'로 보지 않는다. 하루 한 번 모으므로 정상이어도 마지막 기록이
    29일째일 수 있다. 기간이 끝나기 전 한 주기(COLLECT_CYCLE) 안에 기록이 있는지 본다.
    수집 기간이 끝났다는 말은 처음부터 다 기록됐다는 뜻이 아니다(first_day로 따로 알린다).
    """
    times = _kst(rows["수집시각"]).dropna().sort_values() if len(rows) else pd.Series(dtype=object)
    if pd.isna(published) or times.empty:
        return Record(SHORT)
    days = sorted({int(day) for day in rows["게시후경과일"]})
    missing = tuple(day for day in range(days[0], days[-1]) if day not in days)
    end = published + timedelta(days=COLLECT_DAYS)
    last = times.iloc[-1]
    if times.diff().max() > LONG_GAP:
        state = SHORT
    elif last >= end - COLLECT_CYCLE:
        state = ENDED
    elif now <= end and now - last <= COLLECT_CYCLE:
        state = COLLECTING
    else:
        state = SHORT
    return Record(state, last, days[0], days[-1], missing)


def records(posts: pd.DataFrame, history: pd.DataFrame, now: datetime) -> dict[str, Record]:
    groups = dict(list(history.groupby("media_id")))
    empty = history.iloc[0:0]
    return {
        media_id: record_of(published, groups.get(media_id, empty), now)
        for media_id, published in zip(posts["media_id"], posts["게시시각"], strict=True)
    }


# ── 전체 기록에서 눈에 띄는 것 ──────────────────────────────────────


@dataclass(frozen=True)
class Growth:
    media_id: str
    published: date
    followers: int


def follower_growth(
    posts: pd.DataFrame, daily: pd.DataFrame, days: int = COMPARE_DAY, top: int = 2
) -> list[Growth]:
    """올린 날부터 days일 동안 계정 팔로워가 많이 는 게시물. 올린 날짜순으로 돌려준다.

    두 날 모두 팔로워 기록이 있을 때만 센다. 기간이 겹치는 게시물은 같은 증가를 두 번
    세게 되므로 더 많이 는 쪽만 남긴다. 그 게시물 때문에 늘었다는 뜻은 아니다.
    """
    known = daily.dropna(subset=["followers_count"])
    counts = dict(zip(known["날짜"], known["followers_count"], strict=True))
    found = []
    for media_id, when in zip(posts["media_id"], posts["게시시각"], strict=True):
        if pd.isna(when):
            continue
        day = when.date()
        before, after = counts.get(day), counts.get(day + timedelta(days=days))
        if before is not None and after is not None and after > before:
            found.append(Growth(media_id, day, int(after - before)))
    picked: list[Growth] = []
    for item in sorted(found, key=lambda g: (-g.followers, g.published)):
        if all(abs((item.published - other.published).days) >= days for other in picked):
            picked.append(item)
        if len(picked) == top:
            break
    return sorted(picked, key=lambda g: g.published)


@dataclass(frozen=True)
class PlanMix:
    total: int
    top: int
    blank_ids: tuple[str, ...]  # 조회수 상위 중 기획유형이 빈 게시물
    blank_total: int
    counts: tuple[tuple[str, int, int], ...]  # (유형, 전체 개수, 상위 개수)


def plan_mix(posts: pd.DataFrame, top: int = 5) -> PlanMix:
    """기획유형별 개수를 전체와 조회수 상위에서 나란히 센다.

    상위에 많은 유형은 원래 많이 만든 유형일 수 있어서 두 숫자를 함께 보여 준다.
    """
    best = rank(posts, "조회수").head(top)
    column = "콘텐츠기획유형"
    total, high = posts[column].value_counts(), best[column].value_counts()
    return PlanMix(
        total=len(posts),
        top=len(best),
        blank_ids=tuple(best.loc[best[column] == UNTAGGED, "media_id"]),
        blank_total=int(total.get(UNTAGGED, 0)),
        counts=tuple(
            (name, int(count), int(high.get(name, 0)))
            for name, count in total.items()
            if name != UNTAGGED
        ),
    )


# ── 성장 비교 ───────────────────────────────────────────────────────

GROWTH_DAYS = 14


def growth_lines(history: pd.DataFrame, media_ids: list[str]) -> pd.DataFrame:
    """게시 후 GROWTH_DAYS일까지의 누적 조회수. 하루 이상 빠진 자리는 구간 번호로 나눈다."""
    rows = history[
        history["media_id"].isin(media_ids) & (history["게시후경과일"] <= GROWTH_DAYS)
    ].dropna(subset=["조회수"])
    last = rows.groupby(["media_id", "게시후경과일"], as_index=False)["조회수"].last()
    gap = last.groupby("media_id")["게시후경과일"].diff() > 1
    last["구간"] = gap.groupby(last["media_id"]).cumsum().astype(int)
    return last
