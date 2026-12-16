"""Altair 차트. 색은 dashboard/theme.py의 시안을 따른다."""

from __future__ import annotations

import math

import altair as alt
import pandas as pd

from dashboard import theme
from dashboard.data import FEED, REELS, break_long_gaps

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


def followers_line(daily: pd.DataFrame, height: int = 260) -> alt.Chart:
    data = break_long_gaps(daily[["날짜", "followers_count"]].dropna(subset=["followers_count"]))
    return (
        alt.Chart(data)
        .mark_area(
            color=PALETTE.primary,
            opacity=0.08,
            line={"color": PALETTE.primary, "strokeWidth": 2},
            interpolate="monotone",
            invalid="break-paths-show-domains",
        )
        .encode(
            x=alt.X("날짜:T", title=None, axis=date_axis(data["날짜"])),
            y=alt.Y("followers_count:Q", title=None, scale=alt.Scale(zero=False)),
            tooltip=[
                alt.Tooltip("날짜:T", format="%m월 %d일"),
                alt.Tooltip("followers_count:Q", title="팔로워", format=","),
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


def growth_line(curve: pd.DataFrame, fmt: str) -> alt.Chart:
    color = format_color(fmt)
    return (
        alt.Chart(curve)
        .mark_line(color=color, strokeWidth=2, interpolate="monotone", point={"color": color})
        .encode(
            x=alt.X("게시후경과일:Q", title="게시 후 경과일", axis=alt.Axis(tickMinStep=1)),
            y=alt.Y("조회수:Q", title="누적 조회수"),
            tooltip=[
                alt.Tooltip("게시후경과일:Q", title="경과일"),
                alt.Tooltip("조회수:Q", format=","),
                alt.Tooltip("도달:Q", format=","),
            ],
        )
        .properties(height=280)
    )
