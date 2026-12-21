"""Altair 차트. 색은 dashboard/theme.py의 시안을 따른다."""

from __future__ import annotations

import math

import altair as alt
import pandas as pd

from dashboard import theme
from dashboard.data import FEED, GROWTH_BASE_MAX_GAP_DAYS, REELS, break_long_gaps
from dashboard.ranking import COMPARE_DAY, GROWTH_DAYS, Growth

PALETTE = theme.PALETTE
REELS_COLOR = PALETTE.reels
FEED_COLOR = PALETTE.feed
INK = PALETTE.text
INK_2 = PALETTE.ink_2
INK_3 = PALETTE.ink_3
FORMAT_SCALE = alt.Scale(domain=[REELS, FEED], range=[REELS_COLOR, FEED_COLOR])


def format_color(fmt: str) -> str:
    """릴스·피드는 각자의 색, 둘을 합친 '전체'는 보조 글자색."""
    return {REELS: REELS_COLOR, FEED: FEED_COLOR}.get(fmt, INK_2)


def date_axis(dates: pd.Series) -> alt.Axis:
    """날짜 축. 눈금을 하루 단위로만 둔다.

    기본 눈금은 기간이 짧으면 몇 시간 간격이라, 이틀 치 데이터에 '12/12'가 네 번 찍혔다.
    기간이 길면 눈금이 8개 안팎이 되도록 간격을 넓힌다.
    """
    days = (dates.max() - dates.min()).days + 1 if len(dates) else 1
    step = max(1, math.ceil(days / 8))
    return alt.Axis(format="%m/%d", grid=False, tickCount={"interval": "day", "step": step})


def month_axis(dates: pd.Series) -> alt.Axis:
    """두 달이 넘으면 달마다 한 번만 '9월'처럼 적는다."""
    if (dates.max() - dates.min()).days <= 62:
        return date_axis(dates)
    return alt.Axis(format="%-m월", grid=False, tickCount="month")


def daily_lines(daily: pd.DataFrame, series: dict[str, str], height: int = 260) -> alt.Chart:
    """계정 일별 지표 선 그래프. series는 {열 이름: 화면 이름}."""
    present = {col: name for col, name in series.items() if daily[col].notna().any()}
    # 지표마다 따로 공백을 끊는다. 새 지표는 기록이 시작된 날부터만 있다.
    long = pd.concat(
        [
            break_long_gaps(daily[["날짜", col]].dropna(subset=[col]))
            .rename(columns={col: "값"})
            .assign(지표=name)
            for col, name in present.items()
        ],
        ignore_index=True,
    )
    names = list(present.values())
    colors = [INK, INK_3][: len(names)]
    dashes = [[1, 0], [4, 3]][: len(names)]
    return (
        alt.Chart(long)
        .mark_line(strokeWidth=2, interpolate="monotone", invalid="break-paths-show-domains")
        .encode(
            x=alt.X("날짜:T", title=None, axis=date_axis(long["날짜"])),
            y=alt.Y("값:Q", title=None),
            color=alt.Color(
                "지표:N",
                scale=alt.Scale(domain=names, range=colors),
                legend=alt.Legend(orient="top", title=None),
            ),
            strokeDash=alt.StrokeDash(
                "지표:N", scale=alt.Scale(domain=names, range=dashes), legend=None
            ),
            tooltip=[
                alt.Tooltip("날짜:T", format="%m월 %d일"),
                alt.Tooltip("지표:N"),
                alt.Tooltip("값:Q", format=","),
            ],
        )
        .properties(height=height)
    )


def reach_scatter(
    posts: pd.DataFrame, y: str, median_x: float | None, median_y: float | None
) -> alt.LayerChart:
    """도달 × 반응률. 점선은 중앙값이다. 오른쪽 위일수록 많이 퍼지고 반응도 좋았다."""
    data = posts.dropna(subset=["도달", y]).copy()
    data["게시날짜"] = data["게시시각"].dt.strftime("%Y-%m-%d")
    x_max = float(data["도달"].max() or 1) * 1.08
    y_max = float(data[y].max() or 1) * 1.15
    x_scale = alt.Scale(domain=[0, x_max], nice=False)
    y_scale = alt.Scale(domain=[0, y_max], nice=False)
    points = (
        alt.Chart(data)
        .mark_circle(size=110, opacity=0.9, stroke="white", strokeWidth=1.5)
        .encode(
            x=alt.X("도달:Q", title="도달", scale=x_scale),
            y=alt.Y(f"{y}:Q", title=f"{y}(%)", scale=y_scale),
            color=alt.Color("형식:N", scale=FORMAT_SCALE, legend=alt.Legend(orient="top")),
            tooltip=[
                alt.Tooltip("콘텐츠명:N"),
                alt.Tooltip("게시날짜:N", title="게시일"),
                alt.Tooltip("도달:Q", format=","),
                alt.Tooltip(f"{y}:Q", format=".1f", title=f"{y}(%)"),
                alt.Tooltip("콘텐츠기획유형:N", title="기획유형"),
            ],
        )
    )
    layers = [points]
    rule = {"strokeDash": [6, 4], "color": INK_2, "strokeWidth": 1.2}
    if median_x is not None:
        layers.append(alt.Chart(pd.DataFrame({"x": [median_x]})).mark_rule(**rule).encode(x="x:Q"))
    if median_y is not None:
        layers.append(alt.Chart(pd.DataFrame({"y": [median_y]})).mark_rule(**rule).encode(y="y:Q"))
    return alt.layer(*layers).properties(height=360)


def group_bars(groups: pd.DataFrame, value_title: str, is_rate: bool, fmt: str) -> alt.LayerChart:
    """그룹별 평균. 막대는 고른 형식의 색이고, 게시물이 적은 그룹은 흐리게."""
    data = groups.copy()
    data["이름"] = data["그룹"] + " (" + data["게시물 수"].astype(str) + ")"
    data["표시"] = data["값"].map(lambda v: f"{v:.1f}%" if is_rate else f"{v:,.0f}")
    order = data["이름"].tolist()
    base = alt.Chart(data).encode(
        y=alt.Y("이름:N", sort=order, title=None, axis=alt.Axis(labelLimit=180)),
        x=alt.X("값:Q", title=value_title, axis=alt.Axis(grid=True)),
    )
    bars = base.mark_bar(cornerRadiusEnd=4, height={"band": 0.62}, color=format_color(fmt)).encode(
        opacity=alt.condition("datum['표본 적음']", alt.value(0.35), alt.value(1)),
        tooltip=[
            alt.Tooltip("그룹:N"),
            alt.Tooltip("게시물 수:Q"),
            alt.Tooltip("표시:N", title=value_title),
        ],
    )
    labels = base.mark_text(align="left", dx=4, color=INK).encode(text="표시:N")
    return alt.layer(bars, labels).properties(height=max(160, 34 * len(data) + 30))


def _follower_domain(values: pd.Series) -> tuple[float, float, float]:
    """팔로워 축의 (맨 아래, 눈금 시작, 맨 위). 아래쪽에 게시물 표시 두 줄을 놓을 자리를 둔다."""
    low, high = float(values.min()), float(values.max())
    start = 0.0 if low < high * 0.5 else low - (high - low or 1) * 0.1
    span = (high - start) or 1
    return start - span * 0.22, start, high + span * 0.12


def follower_story(
    daily: pd.DataFrame, posts: pd.DataFrame, highlights: list[Growth]
) -> alt.LayerChart:
    """팔로워 추이와 게시물을 올린 날. highlights는 게시 후 7일을 띠로 표시한다.

    수집이 끊긴 구간은 선을 잇지 않고 '수집 기록 없음'으로 칠한다.
    """
    known = daily[["날짜", "followers_count"]].dropna(subset=["followers_count"]).copy()
    known["날짜"] = pd.to_datetime(known["날짜"])
    first, last = known["날짜"].iloc[0], known["날짜"].iloc[-1]
    floor, start, top = _follower_domain(known["followers_count"])
    x = alt.X(
        "날짜:T",
        title=None,
        axis=month_axis(known["날짜"]),
        scale=alt.Scale(domain=[str(first.date()), str((last + pd.Timedelta(days=2)).date())]),
    )
    y_scale = alt.Scale(domain=[floor, top], nice=False)
    y_axis = alt.Axis(
        tickCount=4, labelExpr=f"datum.value < {start} ? '' : format(datum.value, ',')"
    )
    y = alt.Y("followers_count:Q", title=None, scale=y_scale, axis=y_axis)
    layers = []

    gap_after = known["날짜"].shift(-1)
    gaps = pd.DataFrame(
        {"시작": known["날짜"] + pd.Timedelta(days=1), "끝": gap_after - pd.Timedelta(days=1)}
    )[(gap_after - known["날짜"]).dt.days > GROWTH_BASE_MAX_GAP_DAYS]
    bands = pd.DataFrame(
        [
            {
                "시작": pd.Timestamp(item.published),
                "끝": pd.Timestamp(item.published) + pd.Timedelta(days=COMPARE_DAY),
            }
            for item in highlights
        ],
        columns=["시작", "끝"],
    )
    # 공백에 마우스를 올렸을 때 가까운 날의 값 대신 기록이 없다고 알린다.
    no_record = {"tooltip": alt.value("이 기간은 수집 기록이 없어요")}
    for data, color, opacity, tip in (
        (gaps, PALETTE.surface, 1, no_record),
        (bands, REELS_COLOR, 0.18, {}),
    ):
        if len(data):
            layers.append(
                alt.Chart(data.assign(아래=start, 위=top))
                .mark_rect(color=color, opacity=opacity)
                .encode(
                    **tip,
                    x=alt.X("시작:T", title=None),
                    x2="끝:T",
                    y=alt.Y("아래:Q", title=None, scale=y_scale, axis=y_axis),
                    y2="위:Q",
                )
            )
    wide = gaps[(gaps["끝"] - gaps["시작"]).dt.days >= 14]
    if len(wide):
        middle = wide["시작"] + (wide["끝"] - wide["시작"]) / 2
        layers.append(
            alt.Chart(
                pd.DataFrame({"날짜": middle, "y": (start + top) / 2, "글": "수집 기록 없음"})
            )
            .mark_text(color=INK_2, fontSize=12)
            .encode(x=x, y=alt.Y("y:Q", scale=y_scale, axis=y_axis), text="글:N", **no_record)
        )

    layers.append(
        alt.Chart(break_long_gaps(known))
        .mark_line(color=PALETTE.primary, strokeWidth=2, invalid="break-paths-show-domains")
        .encode(x=x, y=y)
    )
    # 선이 가늘어 마우스를 맞추기 어려워서, 하루마다 투명한 세로 띠로 값을 보여 준다.
    layers.append(
        alt.Chart(known)
        .mark_rule(opacity=0, strokeWidth=8)
        .encode(
            x=x,
            tooltip=[
                alt.Tooltip("날짜:T", format="%m월 %d일"),
                alt.Tooltip("followers_count:Q", title="팔로워", format=","),
            ],
        )
    )

    counts = dict(zip(known["날짜"], known["followers_count"], strict=True))
    notes = [
        {
            "날짜": pd.Timestamp(item.published),
            "y": counts[pd.Timestamp(item.published) + pd.Timedelta(days=COMPARE_DAY)],
            "글": f"{item.published:%-m/%-d}  +{item.followers:,}명",
        }
        for item in highlights
    ]
    end = pd.DataFrame([{"날짜": last, "y": counts[last], "글": f"{counts[last]:,.0f}명"}])
    for data, dx, dy in ((pd.DataFrame(notes), -6, 0), (end, 0, -12)):
        if len(data):
            layers.append(
                alt.Chart(data)
                .mark_text(align="right", dx=dx, dy=dy, color=INK, fontSize=13, fontWeight=600)
                .encode(x=x, y=alt.Y("y:Q", scale=y_scale, axis=y_axis), text="글:N")
            )

    marks = posts.dropna(subset=["게시시각"]).copy()
    marks["날짜"] = marks["게시시각"].dt.normalize()
    marks = marks[marks["날짜"] >= first]
    if len(marks):
        row = {REELS: start - (start - floor) * 0.38, FEED: start - (start - floor) * 0.8}
        marks["y"] = marks["형식"].map(row)
        layers.append(
            alt.Chart(marks)
            .mark_point(size=70, filled=True, opacity=1)
            .encode(
                x=x,
                y=alt.Y("y:Q", scale=y_scale, axis=y_axis),
                color=alt.Color(
                    "형식:N",
                    scale=FORMAT_SCALE,
                    legend=alt.Legend(orient="top", title=None),
                ),
                shape=alt.Shape(
                    "형식:N",
                    scale=alt.Scale(domain=[REELS, FEED], range=["circle", "square"]),
                    legend=alt.Legend(orient="top", title=None),
                ),
                tooltip=[
                    alt.Tooltip("날짜:T", format="%m월 %d일", title="게시일"),
                    alt.Tooltip("형식:N"),
                    alt.Tooltip("콘텐츠명:N"),
                ],
            )
        )
    return alt.layer(*layers).properties(height=280)


def growth_compare(lines: pd.DataFrame, media_id: str, fmt: str) -> alt.LayerChart:
    """게시 후 14일까지 누적 조회수. 고른 게시물만 형식 색이고 나머지는 회색이다.

    하루 넘게 빠진 자리는 구간이 나뉘어 선이 끊긴다. 점은 실제로 기록한 값이다.
    """
    x = alt.X(
        "게시후경과일:Q",
        title="게시 후",
        scale=alt.Scale(domain=[0, GROWTH_DAYS], nice=False),
        axis=alt.Axis(
            values=[0, 3, COMPARE_DAY, GROWTH_DAYS],
            labelExpr="datum.value == 0 ? '당일' : datum.value + '일'",
            grid=False,
        ),
    )
    y = alt.Y("조회수:Q", title="누적 조회수", axis=alt.Axis(tickCount=4, format=",d"))
    tooltip = [
        alt.Tooltip("콘텐츠명:N"),
        alt.Tooltip("게시후경과일:Q", title="경과일"),
        alt.Tooltip("조회수:Q", format=","),
    ]
    mine = lines["media_id"] == media_id
    layers = []
    for data, color, width, size in (
        (lines[~mine], INK_3, 1.5, 18),
        (lines[mine], format_color(fmt), 3, 50),
    ):
        if data.empty:
            continue
        base = alt.Chart(data).encode(x=x, y=y, detail=["media_id:N", "구간:N"])
        layers.append(base.mark_line(color=color, strokeWidth=width))
        layers.append(base.mark_circle(color=color, size=size, opacity=1).encode(tooltip=tooltip))
    if mine.any():
        label = lines[mine].tail(1).copy()
        label["글"] = label["조회수"].map(lambda v: f"{v:,.0f}회")
        day, views = label["게시후경과일"].iloc[0], label["조회수"].iloc[0]
        near_end = day > GROWTH_DAYS / 2
        # 바로 위에 다른 선이 지나가면 글자를 아래에 적는다. 바닥에 가까우면 축 글자와 겹쳐 위에 둔다.
        room = lines["조회수"].max() * 0.15
        above = lines.loc[~mine & (lines["게시후경과일"] == day), "조회수"] - views
        below = views > room and above.between(0, room).any()
        text = {
            "align": "right" if near_end else "left",
            "dx": 0 if near_end else 8,
            "dy": 16 if below else -14,
            "fontSize": 13,
            "fontWeight": 600,
        }
        base = alt.Chart(label).encode(x=x, y=y, text="글:N")
        # 흰 테두리를 먼저 그려, 다른 선 위에 놓여도 글자가 읽히게 한다
        layers.append(base.mark_text(**text, color="white", stroke="white", strokeWidth=5))
        layers.append(base.mark_text(**text, color=INK))
    return alt.layer(*layers).properties(height=280)
