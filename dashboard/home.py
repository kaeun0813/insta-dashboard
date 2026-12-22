"""첫 화면 '한눈에 보기': 요약 → 눈에 띄는 것 → 게시물 목록 → 팔로워 흐름.

목적은 다음에 무엇을 만들지 이야기할 게시물을 찾는 것이다. 공통 수집 규칙은 '기록 기준'
도움말에 모으고, 게시물마다는 마지막 기록일과 주의할 상태만 보여 준다.
"""

from __future__ import annotations

from collections import Counter

import pandas as pd
import streamlit as st

from dashboard import charts
from dashboard import data as D
from dashboard import ranking as R
from dashboard.views import (
    NOT_YET,
    RETURN_TO,
    Context,
    draft_ids,
    metric_card,
    num,
    open_post,
    pct_delta,
    plain,
    scroll_to_row,
    short_name,
    thumbnail_html,
)

METRIC_TABS = {
    "조회수": "많이 본 순",
    "저장률": "저장 반응 순",
    "공유율": "공유 반응 순",
}
ALL = "전체"
TOP = 5
DEFAULTS = {
    "list_metric": "조회수",
    "list_basis": R.LATEST,
    "list_format": D.REELS,
    "list_period": ALL,
    "list_plan": ALL,
    "list_region": ALL,
    "list_hide_low": False,
    "list_all": False,
}


def overview(ctx: Context) -> None:
    for key, value in DEFAULTS.items():
        st.session_state.setdefault(key, value)
    _header(ctx)
    if ctx.posts.empty:
        st.info("아직 모은 게시물이 없어요.")
        return
    _totals(ctx)
    growth = R.follower_growth(ctx.posts, ctx.daily)
    _findings(ctx, growth)
    _post_list(ctx)
    _followers(ctx, growth)
    with st.expander("릴스 성장 비교"):
        _reels_growth(ctx)
    with st.expander("기간별 계정 지표"):
        _account_period(ctx)
    back = st.session_state.pop(RETURN_TO, None)
    if back:
        scroll_to_row(back)


# ── 머리말과 요약 ───────────────────────────────────────────────────


def _header(ctx: Context) -> None:
    blank = int(D.has_blank_tag(D.tag_table(ctx.posts)).sum()) if len(ctx.posts) else 0
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.title("한눈에 보기", width="stretch")
        if blank and st.button(f"분류 필요 {blank}개", icon=":material/edit_note:"):
            st.switch_page(ctx.pages["tags"])
        with st.popover("기록 기준", icon=":material/help:"):
            _record_help(ctx)
    when = f" · {ctx.collected:%-m/%-d %H:%M} 기준" if ctx.collected is not None else ""
    st.markdown(f"**전체 기록 회고** · 게시물 {len(ctx.posts)}개{when}")


def _record_help(ctx: Context) -> None:
    states = Counter(record.state for record in ctx.records.values())
    counted = " · ".join(
        f"{name} {states[name]}개" for name in (R.ENDED, R.COLLECTING, R.SHORT) if states[name]
    )
    st.markdown(
        f"""
게시물은 올린 뒤 **{R.COLLECT_DAYS}일까지** 하루 한 번 모아요. 그래서 게시물마다 마지막 기록일이
달라요. 같은 시점끼리 보려면 비교 시점에서 **게시 후 7일**을 고르세요.

- **{R.COLLECTING}**: 아직 기간 안이고 최근 기록이 있어요. 숫자가 더 바뀔 수 있어요.
- **{R.ENDED}**: 예정된 마지막 수집까지 기록됐어요. 처음부터 다 기록됐다는 뜻은 아니에요.
- **{R.SHORT}**: 예정보다 일찍 끝났거나 이틀 이상 연달아 빠졌어요.

지금은 {counted}예요. 첫 기록이 언제인지와 하루씩 빠진 날은 상세 화면에 적어요.

**도달 적음**은 본 계정이 {R.MIN_REACH}개보다 적다는 뜻이에요. 한두 명의 저장이나 공유로도
비율과 순위가 크게 바뀌어요. 저장률·공유율은 저장·공유 횟수를 도달로 나눈 값이에요.
"""
    )


def _totals(ctx: Context) -> None:
    known = ctx.daily.dropna(subset=["followers_count"])
    cols = st.container(key="cards_total").columns(3)
    if known.empty:
        metric_card(cols[0], "현재 팔로워", "–")
    else:
        first, last = known.iloc[0], known.iloc[-1]
        change = last["followers_count"] - first["followers_count"]
        metric_card(
            cols[0],
            "현재 팔로워",
            num(last["followers_count"], suffix="명"),
            delta=f"{change:+,.0f}명",
            delta_description=f"{first['날짜']:%-m/%-d} 대비",
        )
    metric_card(cols[1], "누적 조회수", num(ctx.posts["조회수"].sum()))
    metric_card(cols[2], "누적 저장", num(ctx.posts["저장"].sum()))


# ── 눈에 띄는 것 ────────────────────────────────────────────────────


def _findings(ctx: Context, growth: list[R.Growth]) -> None:
    reels = ctx.posts[ctx.posts["형식"] == D.REELS]
    feeds = ctx.posts[ctx.posts["형식"] == D.FEED]
    formats = ctx.posts.set_index("media_id")["형식"]
    with st.container(border=True):
        st.subheader("전체 기록에서 눈에 띄는 것")
        if growth:
            items = " · ".join(
                f"{g.published:%-m/%-d} {formats[g.media_id]} **+{g.followers:,}명**"
                for g in growth
            )
            with st.container(gap="xxsmall"):
                st.markdown(f"올린 뒤 7일 동안 계정 팔로워가 가장 많이 늘었어요. {items}")
                st.caption("게시물별로 들어온 팔로워를 확인한 값은 아니에요.")
                with st.container(horizontal=True):
                    for g in growth:
                        label = f"{g.published:%-m/%-d} {formats[g.media_id]} 보기"
                        if st.button(label, key=f"growth_{g.media_id}", type="tertiary"):
                            open_post(ctx, g.media_id)
        saves, reel_saves = ctx.posts["저장"].sum(), reels["저장"].sum()
        if len(reels) and len(feeds) and saves:
            with st.container(gap="xxsmall"):
                st.markdown(f"저장 {saves:,.0f}번 중 **{reel_saves:,.0f}번**이 릴스에서 나왔어요.")
                st.caption(
                    f"본 사람 수가 크게 달라요. 릴스 {len(reels)}개 도달 "
                    f"{reels['도달'].sum():,.0f}, 피드 {len(feeds)}개 도달 "
                    f"{feeds['도달'].sum():,.0f}."
                )
                st.button(
                    "릴스끼리 저장률로 비교",
                    type="tertiary",
                    on_click=_set_list,
                    kwargs={"list_metric": "저장률"},
                )
        if len(reels):
            _plan_finding(ctx, reels)


def _plan_finding(ctx: Context, reels: pd.DataFrame) -> None:
    mix = R.plan_mix(reels)
    days = reels.set_index("media_id")["게시시각"]
    with st.container(gap="xxsmall"):
        if mix.blank_ids:
            st.markdown(
                f"조회수 상위 릴스 {mix.top}개 중 **{len(mix.blank_ids)}개**의 기획유형이 "
                "비어 있어요."
            )
            st.caption("분류하면 어떤 유형이 많았는지 함께 확인할 수 있어요.")
            with st.container(horizontal=True):
                for media_id in mix.blank_ids:
                    label = f"{days[media_id]:%-m/%-d} 릴스 분류하기"
                    if st.button(label, key=f"plan_{media_id}", type="tertiary"):
                        open_post(ctx, media_id)
            return
        st.markdown("릴스의 기획유형을 전체와 조회수 상위로 나눠 봤어요.")
        st.markdown(
            "\n".join(
                f"- {plain(name)}: 전체 {mix.total}개 중 **{count}개**, "
                f"상위 {mix.top}개 중 **{high}개**"
                for name, count, high in mix.counts
            )
        )
        left = f" 나머지 {mix.blank_total}개는 유형이 비어 있어요." if mix.blank_total else ""
        st.caption(f"많이 만든 유형은 상위에도 많이 보여요. 두 숫자를 함께 보세요.{left}")


# ── 게시물 목록 ─────────────────────────────────────────────────────


def _set_list(**values) -> None:
    """목록을 처음 상태로 돌리고 values만 바꾼다."""
    st.session_state.update({**DEFAULTS, **values})


def _filtered(ctx: Context) -> pd.DataFrame:
    state = st.session_state
    posts = ctx.posts[ctx.posts["형식"] == state["list_format"]]
    pick = {"plans": state["list_plan"], "regions": state["list_region"]}
    tags = {key: (value,) for key, value in pick.items() if value != ALL}
    return D.filter_posts(
        posts, D.PostFilter(days=D.PERIODS[state["list_period"]], **tags), ctx.today
    )


def _post_list(ctx: Context) -> None:
    state = st.session_state
    with st.container(border=True):
        st.subheader("먼저 이야기할 게시물")
        metric = st.segmented_control(
            "순위 기준",
            list(METRIC_TABS),
            required=True,
            format_func=METRIC_TABS.get,
            key="list_metric",
            label_visibility="collapsed",
            persist_state="session",
        )
        with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
            for label, key, options in (
                ("비교 시점", "list_basis", list(R.BASES)),
                ("형식", "list_format", [D.REELS, D.FEED]),
                ("올린 기간", "list_period", list(D.PERIODS)),
                ("기획유형", "list_plan", [ALL, *D.tag_options(ctx.posts, "콘텐츠기획유형")]),
                ("지역", "list_region", [ALL, *D.tag_options(ctx.posts, "지역")]),
            ):
                if state[key] not in options:  # 태그를 고쳐 사라진 값
                    state[key] = DEFAULTS[key]
                st.selectbox(label, options, key=key, width=125, persist_state="session")
        is_rate = metric in R.COUNT_OF
        hide_low = is_rate and st.checkbox(
            f"도달 적은 게시물 제외 ({R.MIN_REACH} 미만)",
            key="list_hide_low",
            persist_state="session",
        )

        basis = state["list_basis"]
        posts = R.with_basis(_filtered(ctx), ctx.history, basis)
        missing = posts[posts[metric].isna()]
        low = posts[posts["도달 적음"] & posts[metric].notna()] if is_rate else posts.iloc[0:0]
        compared = posts.drop(low.index) if hide_low else posts
        ranked = R.rank(compared, metric)

        counts = [f"대상 {len(posts)}개", f"순위 비교 {len(ranked)}개"]
        if len(low):
            counts.append(f"도달 적음 {len(low)}개 {'제외' if hide_low else '포함'}")
        if len(missing):
            counts.append(f"{'7일 ' if basis == R.DAY7 else ''}기록 없음 {len(missing)}개")
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.caption(f"**{basis} {metric} 순** · {' · '.join(counts)}", width="content")
            if any(state[key] != value for key, value in DEFAULTS.items()):
                st.button("처음 상태로", type="tertiary", on_click=_set_list)
        if state["list_plan"] not in (ALL, D.UNTAGGED):
            same = ctx.posts[ctx.posts["형식"] == state["list_format"]]
            untagged = int((same["콘텐츠기획유형"] == D.UNTAGGED).sum())
            if untagged:
                st.caption(f"기획유형이 비어 있는 {state['list_format']} {untagged}개는 빠졌어요.")

        if posts.empty:
            st.info("고른 조건에 맞는 게시물이 없어요.")
            return
        shown = ranked if state["list_all"] else ranked.head(TOP)
        for _, post in shown.iterrows():
            _post_row(ctx, post, metric, basis)
        if len(ranked) > TOP:
            rest = len(ranked) - TOP
            st.button(
                f"{TOP}개만 보기" if state["list_all"] else f"나머지 {rest}개 더 보기",
                on_click=_toggle_all,
            )
        if len(missing):
            why = f"7일째 {metric} 기록이" if basis == R.DAY7 else f"{metric} 값이"
            with st.expander(f"{why} 없어 비교하지 못한 게시물 {len(missing)}개"):
                for _, post in missing.iterrows():
                    _post_row(ctx, post, metric, basis)


def _toggle_all() -> None:
    st.session_state["list_all"] = not st.session_state["list_all"]


def _post_row(ctx: Context, post: pd.Series, metric: str, basis: str) -> None:
    """게시물 한 줄. 이름을 누르면 같은 비교 시점으로 상세를 연다."""
    media_id, record = post["media_id"], ctx.records[post["media_id"]]
    measured = not pd.isna(post[metric])
    with st.container(
        key=f"row_{media_id}", horizontal=True, wrap=False, vertical_alignment="center"
    ):
        rank = st.container(width=24)
        thumb = st.container(width=48, key=f"thumb_{media_id}")
        body = st.container(width="stretch", gap="xxsmall")
        value = st.container(width=175, gap="xxsmall")
        if measured:
            rank.markdown(f"**{post['순위']}**")
        with thumb:
            st.html(thumbnail_html(post["썸네일URL"], "thumb-row"))
        with body:
            if st.button(plain(short_name(post)), key=f"open_{media_id}", type="tertiary"):
                open_post(ctx, media_id, basis, metric)
            untagged = post["콘텐츠기획유형"] == D.UNTAGGED
            plan = "기획유형 미입력" if untagged else plain(post["콘텐츠기획유형"])
            st.caption(f"{post['게시시각']:%-m/%-d} 게시 · {plan}")
            warnings = []
            if metric in R.COUNT_OF and measured and post["도달 적음"]:
                warnings.append("도달 적음")
            if basis == R.LATEST and record.state == R.SHORT:
                warnings.append(record.state)
            if media_id in draft_ids():
                warnings.append("저장 전 입력 있음")
            if warnings:
                with st.container(horizontal=True, gap="xxsmall"):
                    for text in warnings:
                        st.badge(text, color="orange")
        with value:
            if not measured:
                young = (ctx.now - post["게시시각"]).days < R.COMPARE_DAY
                if basis == R.LATEST:
                    text = "기록 없음"
                else:
                    text = "아직 7일이 안 됐어요" if young else "비교 기록 없음"
                st.caption(text, text_alignment="right")
                return
            if metric in R.COUNT_OF:
                count = R.COUNT_OF[metric]
                main = num(post[metric], 1, "%")
                # 좁은 화면에서는 가운뎃점에서만 줄이 바뀌게 한다
                detail = f"{count}\u00a0{num(post[count])}번 · 도달\u00a0{num(post['도달'])}"
            else:
                main = num(post["조회수"], suffix="회")
                detail = f"도달 {num(post['도달'])}"
            st.markdown(f"**{main}**", text_alignment="right")
            st.caption(detail, text_alignment="right")
            if basis == R.LATEST and record.last_at is not None:
                st.caption(f"마지막 기록 {record.last_at:%-m/%-d}", text_alignment="right")


# ── 팔로워 흐름 · 성장 비교 · 기간별 지표 ───────────────────────────


def _followers(ctx: Context, growth: list[R.Growth]) -> None:
    with st.container(border=True):
        st.subheader("팔로워는 언제 늘었나")
        if ctx.daily["followers_count"].notna().sum() < 2:
            st.info("팔로워 기록이 2개 이상 쌓이면 그래프가 보여요.")
            return
        st.altair_chart(charts.follower_story(ctx.daily, ctx.posts, growth), width="stretch")
        if growth:
            st.caption("색 띠는 팔로워가 가장 많이 는 게시물의 게시 후 7일이에요.")


def _reels_growth(ctx: Context) -> None:
    reels = ctx.posts[ctx.posts["형식"] == D.REELS]
    values = R.rank(R.with_basis(reels, ctx.history, R.DAY7), "조회수")
    if len(values) < 2:
        st.info("7일째 기록이 있는 릴스가 2개 이상 쌓이면 비교할 수 있어요.")
        return
    labels = {
        post["media_id"]: f"{post['게시시각']:%-m/%-d} · {short_name(post)}"
        for _, post in values.iterrows()
    }
    if st.session_state.get("growth_pick") not in labels:
        st.session_state["growth_pick"] = next(iter(labels))
    with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
        media_id = st.selectbox(
            "강조할 릴스",
            list(labels),
            format_func=labels.get,
            key="growth_pick",
            width=420,
            persist_state="session",
        )
        if st.button("상세 보기", icon=":material/article:", key="growth_open"):
            open_post(ctx, media_id, R.DAY7)
        url = values.set_index("media_id")["게시물URL"][media_id]
        if url:
            st.link_button("인스타그램에서 보기", url, icon=":material/open_in_new:")
    skipped = len(reels) - len(values)
    note = f" · 7일째 기록이 없는 {skipped}개 제외" if skipped else ""
    st.caption(f"비교 가능한 릴스 {len(values)}개{note}")
    lines = R.growth_lines(ctx.history, list(labels)).merge(
        ctx.posts[["media_id", "콘텐츠명"]], on="media_id"
    )
    st.altair_chart(charts.growth_compare(lines, media_id, D.REELS), width="stretch")
    st.caption(
        f"게시 후 {R.GROWTH_DAYS}일까지의 누적 조회수예요. 선이 끊긴 곳은 기록이 빠진 날이에요."
    )


def _account_period(ctx: Context) -> None:
    days = st.segmented_control(
        "기간",
        [7, 14, 30, 90],
        default=30,
        required=True,
        format_func=lambda d: f"최근 {d}일",
        key="overview_days",
        label_visibility="collapsed",
    )
    kpi = D.account_kpis(ctx.daily, days, ctx.today)
    current, _ = D.account_window(ctx.daily, days, ctx.today)
    covered, covered_before = D.account_coverage(ctx.daily, days, ctx.today)
    cols = st.columns([1.4, 1, 1, 1, 1])
    growth = kpi["팔로워 증가"]
    metric_card(
        cols[0],
        "팔로워",
        num(kpi["팔로워"].value),
        delta=None if growth.value is None else f"{growth.value:+,.0f}명",
        delta_description=f"{growth.since:%m/%d} 이후" if growth.since else f"최근 {days}일",
    )
    for col, label, column in (
        (cols[1], "일평균 도달", "account_reach"),
        (cols[2], "조회수", "account_views"),
        (cols[3], "저장", "account_saves"),
        (cols[4], "공유", "account_shares"),
    ):
        item = kpi[label]
        metric_card(
            col,
            label,
            num(item.value),
            delta=pct_delta(item.change_pct),
            delta_description=f"이전 {days}일 대비" if item.change_pct is not None else None,
            chart_data=current[column].dropna().tolist() or None,
            chart_type="bar",
            help=None if item.value is not None else NOT_YET,
        )
    note = (
        "계정 전체 기준이에요. 도달·조회수 등은 API가 집계한 하루(미국 태평양 시간) 값이고, "
        "가장 최근 2~3일은 아직 집계 전이라 비어 있어요. 증감은 하루 평균끼리 비교해요."
    )
    if covered < days:
        note += f" 이 기간 {days}일 중 수집된 날은 {covered}일이에요."
    if not (D.comparable(covered, days) and D.comparable(covered_before, days)):
        note += " 빠진 날이 많아 이전 기간과 비교하지 않았어요."
    st.caption(note)
    series = {"account_views": "조회수", "account_reach": "도달"}
    if current[list(series)].notna().any().any():
        st.altair_chart(charts.daily_lines(current, series), width="stretch")
    else:
        st.info("이 기간에 계정 기록이 없어요.")
