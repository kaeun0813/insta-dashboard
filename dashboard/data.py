"""대시보드 데이터: 시트 읽기·태그 저장과 화면용 가공.

시트는 읽기 전용 권한으로 읽는다. src.sheets_storage.SheetsStorage는 쓰기 권한으로 열고
ensure_worksheets가 헤더를 고칠 수 있어서, 대시보드는 그 코드를 거치지 않는다.
쓰기 권한은 태그 저장(save_tags) 한 곳에서만 쓰고, content_tags의 사람 입력 세 칸만 고친다.
연결 정보가 없으면 예시 데이터(sample_data)를 쓴다.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pandas as pd

from src.tag_options import CONTENT_PLAN_TYPES, FOOD_TYPES, HUMAN_INPUT_COLUMNS

READONLY_SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
WRITE_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TAG_SHEET = "content_tags"
SHEETS = (
    "dashboard_dataset",
    "dashboard_history_dataset",
    "account_insight_snapshots",
    TAG_SHEET,
)
# 대시보드에서 고칠 수 있는 칸. 수집기가 덮어쓰지 않는 사람 입력 칸과 같다.
EDITABLE_TAGS = tuple(HUMAN_INPUT_COLUMNS)
# 시트 드롭다운과 같은 선택지. 지역은 자유 입력이다.
TAG_CHOICES = {"음식종류": FOOD_TYPES, "콘텐츠기획유형": CONTENT_PLAN_TYPES}
KST_ZONE = "Asia/Seoul"
# 계정 인사이트의 하루 경계. API end_time이 태평양 시간 자정이다.
PT_ZONE = "America/Los_Angeles"

REELS = "릴스"
FEED = "피드"
UNTAGGED = "미분류"
TAG_COLUMNS = ("지역", "음식종류", "콘텐츠기획유형", "협찬여부")
POST_TEXT = (
    "media_id",
    "콘텐츠명",
    "게시일",
    "게시물형식",
    *TAG_COLUMNS,
    "마지막수집시각",
    "게시물URL",
    "썸네일URL",
)
POST_NUMBERS = (
    "조회수",
    "도달",
    "좋아요",
    "댓글",
    "저장",
    "공유",
    "총상호작용",
    "저장률",
    "공유율",
    "참여율",
    "평균시청시간(초)",
    "스킵률(%)",
    "팔로우",
    "프로필방문",
)
HISTORY_NUMBERS = ("게시후경과일", "조회수", "도달", "저장", "공유")
ACCOUNT_NUMBERS = (
    "followers_count",
    "account_reach",
    "account_views",
    "account_saves",
    "account_shares",
    "account_engaged",
    "account_profile_views",
    "account_follows",
    "account_unfollows",
)

# 사이드바 '게시일' 필터. None은 전체.
PERIODS = {"전체": None, "최근 30일": 30, "최근 90일": 90, "최근 180일": 180}
GROUP_BY = {
    "기획유형": "콘텐츠기획유형",
    "지역": "지역",
    "음식종류": "음식종류",
    "협찬 여부": "협찬여부",
}
RATE_METRICS = {"저장률": "저장률", "공유율": "공유율", "참여율": "참여율"}
GROUP_METRICS = {**RATE_METRICS, "평균 조회수": "조회수", "평균 도달": "도달"}
# 표본이 이보다 적은 그룹은 화면에서 흐리게 보여 준다.
SMALL_SAMPLE = 3


# ── 연결 ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Connection:
    sheet_id: str
    info: dict | None = None
    file: str | None = None


def find_connection(
    secrets: Mapping | None = None, env: Mapping | None = None
) -> Connection | None:
    """Streamlit secrets → 환경 변수 순으로 시트 연결 정보를 찾는다. 없으면 None."""
    env = os.environ if env is None else env
    if secrets:
        info = secrets.get("gcp_service_account")
        sheet_id = secrets.get("sheet_id")
        if info and sheet_id:
            return Connection(str(sheet_id), info=dict(info))
    sheet_id = env.get("GOOGLE_SHEETS_ID", "")
    if not sheet_id:
        return None
    raw = env.get("GOOGLE_SERVICE_ACCOUNT_JSON", "")
    if raw:
        return Connection(sheet_id, info=json.loads(raw))
    path = env.get("GOOGLE_SERVICE_ACCOUNT_FILE", "service_account.json")
    if path and os.path.exists(path):
        return Connection(sheet_id, file=path)
    return None


def _open(conn: Connection, scopes: list[str]):
    import gspread
    from google.oauth2.service_account import Credentials

    if conn.info is not None:
        creds = Credentials.from_service_account_info(conn.info, scopes=scopes)
    else:
        creds = Credentials.from_service_account_file(conn.file, scopes=scopes)
    return gspread.authorize(creds).open_by_key(conn.sheet_id)


def read_sheets(conn: Connection) -> dict[str, list[dict]]:
    """화면에 쓰는 시트를 읽기 전용 권한으로 읽는다."""
    sh = _open(conn, READONLY_SCOPES)
    return {name: sh.worksheet(name).get_all_records() for name in SHEETS}


def merge_tags(dataset_rows: list[dict], tag_rows: list[dict]) -> list[dict]:
    """dashboard_dataset의 사람 입력 태그를 content_tags의 지금 값으로 바꾼다.

    dashboard_dataset은 수집 때만 다시 만들어진다. 대시보드나 시트에서 고친 태그를
    다음 수집 전에도 보여 주려고 원본(content_tags)을 직접 읽어 덮어쓴다.
    """
    latest = {str(row.get("media_id", "")).strip(): row for row in tag_rows}
    merged = []
    for row in dataset_rows:
        tag = latest.get(str(row.get("media_id", "")).strip())
        if tag is None:
            merged.append(row)
        else:
            merged.append({**row, **{column: tag.get(column, "") for column in EDITABLE_TAGS}})
    return merged


# ── 가공 ────────────────────────────────────────────────────────────


def format_label(value) -> str:
    """API 형식 값(REELS, FEED, VIDEO …)을 릴스/피드로 묶는다. 리포트와 같은 규칙이다."""
    return REELS if str(value).strip().upper().startswith("REEL") else FEED


def _numbers(df: pd.DataFrame, columns) -> None:
    """빈 값은 NaN으로 둔다. 0으로 채우면 평균이 실제보다 낮아진다."""
    for column in columns:
        if column in df:
            text = df[column].astype(str).str.replace(",", "", regex=False)
            df[column] = pd.to_numeric(text, errors="coerce")
        else:
            df[column] = float("nan")


def _texts(df: pd.DataFrame, columns) -> None:
    for column in columns:
        if column in df:
            df[column] = df[column].fillna("").astype(str).str.strip()
        else:
            df[column] = ""


def prepare_posts(rows: list[dict]) -> pd.DataFrame:
    """dashboard_dataset → 게시물 1행. 콘텐츠명이 빈 행은 리포트처럼 뺀다."""
    df = pd.DataFrame(rows)
    _texts(df, POST_TEXT)
    df = df[df["콘텐츠명"] != ""].copy()
    df["게시시각"] = pd.to_datetime(df["게시일"], format="%Y-%m-%d %H:%M", errors="coerce")
    df["형식"] = df["게시물형식"].map(format_label)
    for column in TAG_COLUMNS:
        df[column] = df[column].replace("", UNTAGGED)
    _numbers(df, POST_NUMBERS)
    df = df.sort_values("게시시각", ascending=False, na_position="last")
    return df.reset_index(drop=True)


def usable_thumbnail(url, now: datetime | None = None) -> str:
    """화면에 띄울 수 있는 썸네일 주소. 비었거나 만료됐으면 빈 문자열.

    Instagram 이미지 주소는 받은 지 4~5일 뒤 만료되고 403을 돌려줘, 그대로 띄우면 깨진
    그림이 보인다. 만료 시각은 주소의 oe 값(16진수 유닉스 시각)에 들어 있다. oe가 없거나
    읽을 수 없으면 만료를 알 수 없으니 띄운다. https 주소만 쓴다.
    """
    text = "" if url is None or pd.isna(url) else str(url).strip()
    if not text.startswith("https://"):
        return ""
    oe = parse_qs(urlparse(text).query).get("oe")
    if not oe:
        return text
    try:
        expires = datetime.fromtimestamp(int(oe[0], 16), UTC)
    except (ValueError, OverflowError, OSError):
        return text
    return text if expires > (now or datetime.now(UTC)) else ""


def prepare_history(rows: list[dict]) -> pd.DataFrame:
    """dashboard_history_dataset → 게시물별 경과일 기록."""
    df = pd.DataFrame(rows)
    _texts(df, ("media_id", "수집시각"))
    _numbers(df, HISTORY_NUMBERS)
    df = df.dropna(subset=["게시후경과일"])
    return df.sort_values(["media_id", "게시후경과일", "수집시각"]).reset_index(drop=True)


def _pt_date(when: pd.Series, days_before: int) -> pd.Series:
    """UTC 시각을 태평양 시간 날짜로 바꾸고 days_before일 앞당긴다(달력 날짜로 뺀다)."""
    local = when.dt.tz_convert(PT_ZONE).dt.tz_localize(None).dt.normalize()
    return (local - pd.Timedelta(days=days_before)).dt.date


def _insight_day(df: pd.DataFrame) -> pd.Series:
    """각 행의 계정 지표(도달 등)가 덮는 하루(태평양 시간 날짜).

    account_day_end(그 하루가 끝나는 태평양 자정)가 있으면 그 전날이다.
    account_day_end가 없는 행(2026-12 이전)은 수집 코드가 API 기본 응답의 첫 값을
    저장했다. 그 값의 end_time은 수집 시각 기준 태평양 '어제' 자정이므로(2026-12-14 실제
    응답으로 확인), 덮는 하루는 수집 시각의 태평양 날짜보다 이틀 전이다.
    """
    day_end = pd.to_datetime(
        df.get("account_day_end", pd.Series("", index=df.index)).astype(str),
        utc=True,
        errors="coerce",
        format="ISO8601",
    )
    from_end = _pt_date(day_end.fillna(df["_when"]), 1)
    legacy = _pt_date(df["_when"], 2)
    return from_end.where(day_end.notna(), legacy)


def prepare_account_daily(rows: list[dict]) -> pd.DataFrame:
    """account_insight_snapshots → 날짜별 계정 기록.

    - 팔로워 수(프로필 값)는 수집한 날(KST)의 마지막 값이다.
    - 도달·조회수 등 계정 지표는 API가 집계한 하루(_insight_day)에 한 번만 둔다.
      수집일로 묶으면 같은 하루를 받은 두 수집이 서로 다른 날로 들어가 합계가 두 번 더해진다.
    - 같은 날을 여러 번 받았으면 비어 있지 않은 마지막 값을 쓴다.
    """
    columns = ["날짜", *ACCOUNT_NUMBERS]
    df = pd.DataFrame(rows)
    if df.empty or "collected_at" not in df:
        return pd.DataFrame(columns=columns)
    when = pd.to_datetime(df["collected_at"], utc=True, errors="coerce", format="ISO8601")
    df = df.assign(_when=when).dropna(subset=["_when"]).sort_values("_when")
    if df.empty:
        return pd.DataFrame(columns=columns)
    _numbers(df, ACCOUNT_NUMBERS)
    day_metrics = [column for column in ACCOUNT_NUMBERS if column != "followers_count"]
    followers = df.groupby(df["_when"].dt.tz_convert(KST_ZONE).dt.date)[["followers_count"]].last()
    insights = df.groupby(_insight_day(df))[day_metrics].last()
    daily = followers.join(insights, how="outer")
    daily.index.name = "날짜"
    return daily.reset_index()[columns]


def last_collected(posts: pd.DataFrame, account_rows: list[dict]) -> pd.Timestamp | None:
    """수집기가 마지막으로 돈 시각(KST, 시간대 표시 없음). 기록이 없으면 None.

    게시물 행은 게시 후 30일 안인 게시물만 갱신되므로, 그런 게시물이 없는 동안에는
    게시물 행만 보면 값이 멈춘다. 수집마다 한 행씩 쌓이는 계정 기록의 시각도 함께 본다.
    """
    times = [posts["마지막수집시각"]] if "마지막수집시각" in posts else []
    account = pd.DataFrame(account_rows)
    if "collected_at" in account:
        times.append(account["collected_at"])
    if not times:
        return None
    when = pd.to_datetime(
        pd.concat(times, ignore_index=True).astype(str),
        utc=True,
        errors="coerce",
        format="ISO8601",
    ).max()
    return None if pd.isna(when) else when.tz_convert(KST_ZONE).tz_localize(None)


# ── 필터 ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PostFilter:
    days: int | None = None
    regions: tuple[str, ...] = ()
    foods: tuple[str, ...] = ()
    plans: tuple[str, ...] = ()


def filter_posts(posts: pd.DataFrame, f: PostFilter, today: date) -> pd.DataFrame:
    mask = pd.Series(True, index=posts.index)
    if f.days:
        start = pd.Timestamp(today - timedelta(days=f.days - 1))
        mask &= posts["게시시각"] >= start
    if f.regions:
        mask &= posts["지역"].isin(f.regions)
    if f.foods:
        mask &= posts["음식종류"].isin(f.foods)
    if f.plans:
        mask &= posts["콘텐츠기획유형"].isin(f.plans)
    return posts[mask]


def tag_options(posts: pd.DataFrame, column: str) -> list[str]:
    values = sorted(set(posts[column]) - {UNTAGGED})
    return [*values, UNTAGGED] if UNTAGGED in set(posts[column]) else values


# ── 한눈에 보기 ─────────────────────────────────────────────────────


def _clean(value) -> float | None:
    return None if value is None or pd.isna(value) else float(value)


# 이전 기간과 비교하려면 두 기간 모두 이만큼 이상의 날에 값이 있어야 한다.
# 수집이 오래 끊겨 빠진 날이 많으면 이틀과 나흘을 비교하게 된다.
MIN_COVERAGE = 0.5
# 팔로워 증가의 기준값으로 직전 기간 마지막 값을 쓸 수 있는, 기간 시작 전 최대 일수.
# 하루 수집을 한 번 놓친 정도는 허용한다.
GROWTH_BASE_MAX_GAP_DAYS = 2


@dataclass(frozen=True)
class Kpi:
    value: float | None
    change_pct: float | None = None
    # 팔로워 증가를 기간 시작 전 값이 아니라 기간 안 첫 값부터 셌다면 그 날짜.
    since: date | None = None


def account_window(
    daily: pd.DataFrame, days: int, today: date
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """최근 days일과 그 직전 days일."""
    start = today - timedelta(days=days - 1)
    previous_start = start - timedelta(days=days)
    current = daily[(daily["날짜"] >= start) & (daily["날짜"] <= today)]
    previous = daily[(daily["날짜"] >= previous_start) & (daily["날짜"] < start)]
    return current, previous


def _total(df: pd.DataFrame, column: str) -> float | None:
    values = df[column].dropna()
    return float(values.sum()) if len(values) else None


def _average(df: pd.DataFrame, column: str) -> float | None:
    values = df[column].dropna()
    return float(values.mean()) if len(values) else None


def break_long_gaps(df: pd.DataFrame, max_gap_days: int = GROWTH_BASE_MAX_GAP_DAYS) -> pd.DataFrame:
    """수집이 max_gap_days일 넘게 끊긴 자리에 값이 빈 행을 하나 넣는다.

    선 그래프는 빈 값에서 끊긴다. 빈 행이 없으면 공백 전후를 곧게 이어
    그 사이에도 기록이 있는 것처럼 보인다(10/19 → 12/12).
    """
    if df.empty:
        return df
    dates = pd.to_datetime(df["날짜"])
    before_gap = dates.diff().dt.days.shift(-1) > max_gap_days
    filler = pd.DataFrame({"날짜": dates[before_gap] + pd.Timedelta(days=1)})
    return pd.concat([df.assign(날짜=dates), filler], ignore_index=True).sort_values("날짜")


def account_coverage(daily: pd.DataFrame, days: int, today: date) -> tuple[int, int]:
    """최근 days일과 직전 days일 중 수집한 날 수.

    팔로워 수는 수집할 때마다 받으므로 그 값이 있는 날을 센다. 도달 등은 집계일에 놓여
    수집일과 날짜가 달라서, 행 수를 세면 한 번 수집이 이틀로 세어진다.
    """
    current, previous = account_window(daily, days, today)
    return int(current["followers_count"].notna().sum()), int(
        previous["followers_count"].notna().sum()
    )


def comparable(covered_days: int, days: int) -> bool:
    return covered_days >= days * MIN_COVERAGE


def _daily_change(
    current: pd.DataFrame, previous: pd.DataFrame, column: str, days: int
) -> float | None:
    """하루 평균끼리 비교한 변화율. 어느 기간이든 빠진 날이 많으면 비교하지 않는다.

    합계끼리 비교하면 빠진 날 수만큼 차이가 생기므로, 합계 지표도 하루 평균으로 비교한다.
    """
    now = current[column].dropna()
    before = previous[column].dropna()
    if not (comparable(len(now), days) and comparable(len(before), days)):
        return None
    base = float(before.mean())
    if not base:
        return None
    return (float(now.mean()) - base) / base * 100


def _follower_growth(
    current: pd.DataFrame, previous: pd.DataFrame, start: date
) -> tuple[float | None, date | None]:
    """기간 동안 늘어난 팔로워 수와, 기간 안 첫 값부터 셌다면 그 날짜.

    직전 기간 마지막 값이 기간 시작 바로 전이 아니면(수집 공백) 기준으로 쓰지 않는다.
    그 값과 비교하면 '최근 N일'이 아니라 공백까지 포함한 증가가 되기 때문이다.
    """
    now = current.dropna(subset=["followers_count"])
    if now.empty:
        return None, None
    last = float(now["followers_count"].iloc[-1])
    before = previous.dropna(subset=["followers_count"])
    if not before.empty:
        gap = (start - before["날짜"].iloc[-1]).days
        if gap <= GROWTH_BASE_MAX_GAP_DAYS:
            return last - float(before["followers_count"].iloc[-1]), None
    first_day = now["날짜"].iloc[0]
    since = first_day if first_day > start else None
    return last - float(now["followers_count"].iloc[0]), since


def account_kpis(daily: pd.DataFrame, days: int, today: date) -> dict[str, Kpi]:
    """계정 지표 카드. 조회수·저장·공유는 계정 전체 일별 합계다(값이 없으면 None)."""
    current, previous = account_window(daily, days, today)
    start = today - timedelta(days=days - 1)
    followers_now = current["followers_count"].dropna()
    growth, since = _follower_growth(current, previous, start)

    def kpi(value, column):
        return Kpi(value, _daily_change(current, previous, column, days))

    return {
        "팔로워": Kpi(_clean(followers_now.iloc[-1]) if len(followers_now) else None),
        "팔로워 증가": Kpi(growth, since=since),
        "일평균 도달": kpi(_average(current, "account_reach"), "account_reach"),
        "조회수": kpi(_total(current, "account_views"), "account_views"),
        "저장": kpi(_total(current, "account_saves"), "account_saves"),
        "공유": kpi(_total(current, "account_shares"), "account_shares"),
    }


# ── 콘텐츠 분석 ─────────────────────────────────────────────────────


def format_summary(posts: pd.DataFrame) -> pd.DataFrame:
    """릴스·피드별 게시물 수와 평균. 평균은 측정된 값만으로 낸다."""
    rows = []
    for name in (REELS, FEED):
        part = posts[posts["형식"] == name]
        rows.append(
            {
                "형식": name,
                "게시물 수": len(part),
                "평균 조회수": _clean(part["조회수"].mean()),
                "평균 도달": _clean(part["도달"].mean()),
                "저장률": _clean(part["저장률"].mean()),
                "공유율": _clean(part["공유율"].mean()),
                "참여율": _clean(part["참여율"].mean()),
            }
        )
    return pd.DataFrame(rows)


def medians(posts: pd.DataFrame, x: str, y: str) -> tuple[float | None, float | None]:
    return _clean(posts[x].median()), _clean(posts[y].median())


def group_compare(posts: pd.DataFrame, by: str, metric: str) -> pd.DataFrame:
    """그룹별 평균과 게시물 수. 값이 없는 게시물은 그 지표의 평균과 수에서 뺀다."""
    measured = posts.dropna(subset=[metric])
    if measured.empty:
        return pd.DataFrame(columns=["그룹", "값", "게시물 수", "표본 적음"])
    grouped = measured.groupby(by)[metric].agg(["mean", "count"]).reset_index()
    grouped.columns = ["그룹", "값", "게시물 수"]
    grouped["표본 적음"] = grouped["게시물 수"] < SMALL_SAMPLE
    return grouped.sort_values("값", ascending=False).reset_index(drop=True)


# ── 게시물 상세 ─────────────────────────────────────────────────────


def compare_to_format(posts: pd.DataFrame, fmt: str, column: str, value) -> float | None:
    """같은 형식 게시물의 중앙값 대비 몇 % 높거나 낮은지."""
    value = _clean(value)
    baseline = _clean(posts.loc[posts["형식"] == fmt, column].median())
    if value is None or not baseline:
        return None
    return (value - baseline) / baseline * 100


def growth_curve(history: pd.DataFrame, media_id: str) -> pd.DataFrame:
    """게시 후 경과일별 마지막 기록."""
    rows = history[history["media_id"] == str(media_id)]
    if rows.empty:
        return pd.DataFrame(columns=["게시후경과일", "조회수", "도달"])
    last = rows.groupby("게시후경과일")[["조회수", "도달"]].last().reset_index()
    return last.dropna(subset=["조회수"])


# ── 태그 입력 ───────────────────────────────────────────────────────


def _tag_text(value) -> str:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    return str(value).strip()


def tag_table(posts: pd.DataFrame) -> pd.DataFrame:
    """태그 입력 표. media_id가 인덱스이고, 미분류는 빈 문자열로 둔다.

    None/NaN으로 두면 표에 회색 'None'이 찍혀 값처럼 보인다.
    """
    table = posts.set_index("media_id")[["게시시각", "형식", "콘텐츠명", *EDITABLE_TAGS]].copy()
    for column in EDITABLE_TAGS:
        table[column] = table[column].replace(UNTAGGED, "")
    return table


def has_blank_tag(table: pd.DataFrame) -> pd.Series:
    return table[list(EDITABLE_TAGS)].fillna("").eq("").any(axis=1)


def editing_base(kept: pd.DataFrame | None, fresh: pd.DataFrame, editing: bool) -> pd.DataFrame:
    """태그 입력 표의 기준 값. 편집 중이면 편집을 시작할 때 본 표(kept)를 그대로 쓴다.

    Streamlit 표는 데이터가 바뀌어도 편집 내용을 몇 번째 행인지로 기억해 새 데이터에 얹는다.
    편집 중에 새로 불러온 값(캐시 만료·'새로 불러오기')을 기준으로 삼으면
    (1) 그새 시트에서 바뀐 값을 사용자가 처음 본 값으로 여겨 충돌 검사가 빠지고
    (2) 행이 늘거나 줄면 편집이 다른 게시물에 얹힌다.
    """
    if editing and kept is not None:
        return kept
    return fresh


def tag_changes(original: pd.DataFrame, edited: pd.DataFrame) -> dict[str, dict]:
    """바뀐 칸만 {media_id: {열: (전 값, 새 값)}}. 전 값은 저장할 때 충돌 확인에 쓴다."""
    changes: dict[str, dict] = {}
    for media_id in edited.index:
        for column in EDITABLE_TAGS:
            old = _tag_text(original.at[media_id, column])
            new = _tag_text(edited.at[media_id, column])
            if old != new:
                changes.setdefault(str(media_id), {})[column] = (old, new)
    return changes


def invalid_tag_values(changes: dict[str, dict]) -> list[str]:
    """드롭다운 목록에 없는 값. 시트 드롭다운은 API로 쓰는 값을 막지 않아서 여기서 막는다."""
    problems = []
    for columns in changes.values():
        for column, (_, new) in columns.items():
            if column not in EDITABLE_TAGS:
                problems.append(f"{column}(고칠 수 없는 칸)")
            elif new and column in TAG_CHOICES and new not in TAG_CHOICES[column]:
                problems.append(f"{column} '{new}'")
    return problems


@dataclass
class SaveResult:
    saved: int = 0
    conflicts: list[str] = field(default_factory=list)  # "media_id/열"
    missing: list[str] = field(default_factory=list)  # 시트에서 찾지 못한 media_id


def write_tag_changes(ws, changes: dict[str, dict]) -> SaveResult:
    """content_tags 워크시트에서 바뀐 칸만 고친다.

    - 열은 헤더 이름으로, 행은 media_id로 찾는다. 헤더가 다르면 아무것도 쓰지 않는다.
    - 화면을 연 뒤 시트에서 같은 칸이 바뀌었으면(전 값과 다르면) 덮어쓰지 않고 알린다.
    """
    from gspread.utils import rowcol_to_a1

    problems = invalid_tag_values(changes)
    if problems:
        raise ValueError(f"저장할 수 없는 값: {', '.join(problems)}")
    values = ws.get_all_values()
    headers = values[0] if values else []
    absent = [name for name in ("media_id", *EDITABLE_TAGS) if name not in headers]
    if absent:
        raise ValueError(f"{TAG_SHEET} 헤더에 {', '.join(absent)} 열이 없어요.")

    id_index = headers.index("media_id")
    row_numbers = {
        row[id_index].strip(): number
        for number, row in enumerate(values[1:], start=2)
        if len(row) > id_index and row[id_index].strip()
    }
    result = SaveResult()
    updates = []
    for media_id, columns in changes.items():
        number = row_numbers.get(str(media_id).strip())
        if number is None:
            result.missing.append(media_id)
            continue
        row = values[number - 1]
        for column, (old, new) in columns.items():
            index = headers.index(column)
            current = row[index].strip() if index < len(row) else ""
            if current != old:
                result.conflicts.append(f"{media_id}/{column}")
                continue
            updates.append({"range": rowcol_to_a1(number, index + 1), "values": [[new]]})
    if updates:
        ws.batch_update(updates, value_input_option="RAW")
    result.saved = len(updates)
    return result


def save_tags(conn: Connection, changes: dict[str, dict]) -> SaveResult:
    """태그 저장. 대시보드에서 쓰기 권한으로 시트를 여는 곳은 여기뿐이다."""
    return write_tag_changes(_open(conn, WRITE_SCOPES).worksheet(TAG_SHEET), changes)
