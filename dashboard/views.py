"""네 페이지 화면: 한눈에 보기 · 콘텐츠 분석 · 게시물 상세 · 태그 입력."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import pandas as pd
import streamlit as st

from dashboard import charts
from dashboard import data as D

NOT_YET = "새 수집 코드가 들어간 뒤부터 쌓이는 값이에요."


@dataclass
class Context:
    posts_all: pd.DataFrame
    posts: pd.DataFrame  # 사이드바 필터를 적용한 게시물
    history: pd.DataFrame
    daily: pd.DataFrame
    today: date
    is_sample: bool


def _num(value, digits: int = 0, suffix: str = "") -> str:
    if value is None or pd.isna(value):
        return "–"
    return f"{value:,.{digits}f}{suffix}"


def _pct_delta(change: float | None) -> str | None:
    return None if change is None else f"{change:+.0f}%"


def _metric(column, label: str, value: str, **kwargs) -> None:
    with column:
        st.metric(label, value, border=True, **kwargs)


# ── 1. 한눈에 보기 ─────────────────────────────────────────────────


def overview(ctx: Context) -> None:
    st.title("한눈에 보기")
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
    compare = f"이전 {days}일 대비 (하루 평균)"

    cols = st.columns(5)
    growth = kpi["팔로워 증가"]
    _metric(
        cols[0],
        "팔로워",
        _num(kpi["팔로워"].value),
        delta=None if growth.value is None else f"{growth.value:+,.0f}명",
        delta_description=f"{growth.since:%m/%d} 이후" if growth.since else f"최근 {days}일",
        chart_data=current["followers_count"].dropna().tolist() or None,
    )
    for col, label, column, digits in (
        (cols[1], "일평균 도달", "account_reach", 0),
        (cols[2], "조회수", "account_views", 0),
        (cols[3], "저장", "account_saves", 0),
        (cols[4], "공유", "account_shares", 0),
    ):
        item = kpi[label]
        _metric(
            col,
            label,
            _num(item.value, digits),
            delta=_pct_delta(item.change_pct),
            delta_description=compare if item.change_pct is not None else None,
            chart_data=current[column].dropna().tolist() or None,
            chart_type="bar",
            help=None if item.value is not None else NOT_YET,
        )
    note = (
        "계정 전체 기준이에요. 도달·조회수 등은 API가 집계한 하루(미국 태평양 시간) 값을 "
        "그날에 한 번씩만 더하거나 평균 냈어요. 가장 최근 2~3일은 아직 집계 전이라 비어 있어요."
    )
    if covered < days:
        note += f" 이 기간 {days}일 중 수집된 날은 {covered}일이에요."
    if not (D.comparable(covered, days) and D.comparable(covered_before, days)):
        note += " 빠진 날이 많아 이전 기간과 비교하지 않았어요."
    st.caption(note)

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("일별 조회수와 도달")
        series = {"account_views": "조회수", "account_reach": "도달"}
        if current[list(series)].notna().any().any():
            st.altair_chart(charts.daily_lines(current, series), width="stretch")
        else:
            st.info("이 기간에 계정 기록이 없어요.")
    with right:
        st.subheader("팔로워 추이")
        if current["followers_count"].notna().any():
            st.altair_chart(charts.followers_line(current), width="stretch")
        else:
            st.info("이 기간에 팔로워 기록이 없어요.")

    st.subheader(f"최근 {days}일에 올린 게시물")
    recent = D.filter_posts(ctx.posts, D.PostFilter(days=days), ctx.today)
    if recent.empty:
        st.info("이 기간에 올린 게시물이 없어요. 사이드바 필터도 확인해 보세요.")
        return
    _post_table(recent.sort_values("조회수", ascending=False))


def _post_table(posts: pd.DataFrame) -> None:
    table = posts.assign(게시날짜=posts["게시시각"].dt.strftime("%m/%d"))
    columns = ["게시날짜", "형식", "콘텐츠명", "조회수", "도달", "저장", "공유", "저장률", "참여율"]
    config = {
        "게시날짜": st.column_config.TextColumn("게시일", width="small"),
        "형식": st.column_config.TextColumn(width="small"),
        "콘텐츠명": st.column_config.TextColumn(width="large"),
        "저장률": st.column_config.NumberColumn(format="%.1f%%"),
        "참여율": st.column_config.NumberColumn(format="%.1f%%"),
    }
    for column in ("조회수", "도달", "저장", "공유"):
        config[column] = st.column_config.NumberColumn(format="localized")
    if table["게시물URL"].str.len().gt(0).any():
        columns.append("게시물URL")
        config["게시물URL"] = st.column_config.LinkColumn("링크", display_text="열기")
    st.dataframe(table[columns], hide_index=True, column_config=config, width="stretch")


# ── 2. 콘텐츠 분석 ─────────────────────────────────────────────────


def content(ctx: Context) -> None:
    st.title("콘텐츠 분석")
    if ctx.posts.empty:
        st.info("필터에 맞는 게시물이 없어요.")
        return

    st.subheader("릴스와 피드 평균")
    summary = D.format_summary(ctx.posts)
    for column in ("평균 조회수", "평균 도달"):
        summary[column] = summary[column].round().astype("Int64")
    st.dataframe(
        summary,
        hide_index=True,
        width="stretch",
        column_config={
            "평균 조회수": st.column_config.NumberColumn(format="localized"),
            "평균 도달": st.column_config.NumberColumn(format="localized"),
            "저장률": st.column_config.NumberColumn("평균 저장률", format="%.1f%%"),
            "공유율": st.column_config.NumberColumn("평균 공유율", format="%.1f%%"),
            "참여율": st.column_config.NumberColumn("평균 참여율", format="%.1f%%"),
        },
    )
    st.caption("릴스와 피드는 도달 규모가 달라서, 아래 비교는 형식을 골라서 봐요.")

    fmt = st.segmented_control(
        "형식", [D.REELS, D.FEED, "전체"], default=D.REELS, required=True, key="content_fmt"
    )
    posts = ctx.posts if fmt == "전체" else ctx.posts[ctx.posts["형식"] == fmt]
    if posts.empty:
        st.info(f"필터에 맞는 {fmt} 게시물이 없어요.")
        return

    st.subheader("도달과 반응")
    pick, _ = st.columns([1, 3])
    y_label = pick.selectbox("반응 지표", list(D.RATE_METRICS), key="scatter_y")
    y = D.RATE_METRICS[y_label]
    median_x, median_y = D.medians(posts, "도달", y)
    st.altair_chart(charts.reach_scatter(posts, y, median_x, median_y), width="stretch")
    st.caption(
        f"점선은 {fmt} 게시물의 중앙값이에요. 오른쪽 위에 있을수록 많이 퍼지고 반응도 좋았던 "
        "게시물이에요. 점에 마우스를 올리면 이름이 보여요."
    )

    st.subheader("그룹별 비교")
    pick_by, pick_metric, _ = st.columns([1, 1, 2])
    by_label = pick_by.selectbox("기준", list(D.GROUP_BY), key="group_by")
    metric_label = pick_metric.selectbox("지표", list(D.GROUP_METRICS), key="group_metric")
    metric = D.GROUP_METRICS[metric_label]
    groups = D.group_compare(posts, D.GROUP_BY[by_label], metric)
    if groups.empty:
        st.info("이 지표가 측정된 게시물이 없어요.")
        return
    is_rate = metric in D.RATE_METRICS.values()
    title = f"평균 {metric_label}" if is_rate else metric_label
    st.altair_chart(charts.group_bars(groups, title, is_rate, fmt), width="stretch")
    st.caption(f"괄호 안은 게시물 수예요. {D.SMALL_SAMPLE}개 미만인 그룹은 흐리게 표시했어요.")


# ── 3. 게시물 상세 ─────────────────────────────────────────────────


def post_detail(ctx: Context) -> None:
    st.title("게시물 상세")
    if ctx.posts.empty:
        st.info("필터에 맞는 게시물이 없어요.")
        return

    posts = ctx.posts.set_index("media_id")
    labels = {
        media_id: f"{row['게시시각']:%Y-%m-%d} · {row['형식']} · {row['콘텐츠명']}"
        for media_id, row in posts.iterrows()
    }
    media_id = st.selectbox(
        "게시물", list(labels), format_func=labels.get, key="post_id", label_visibility="collapsed"
    )
    row = posts.loc[media_id]
    fmt = row["형식"]

    st.subheader(row["콘텐츠명"])
    with st.container(horizontal=True, gap="small"):
        st.badge(fmt, color="orange" if fmt == D.REELS else "primary")
        st.badge(f"{row['게시시각']:%Y-%m-%d %H:%M} 게시", color="gray")
        for column in ("지역", "음식종류", "콘텐츠기획유형", "협찬여부"):
            st.badge(row[column], color="gray")

    def versus(column: str):
        change = D.compare_to_format(ctx.posts_all, fmt, column, row[column])
        return _pct_delta(change)

    # 카드 8개를 4개씩 두 줄로 둔다. 한 줄에 6개를 두면 창이 좁을 때 숫자가 '3…'으로 잘렸다.
    if fmt == D.REELS:
        extra = (
            ("평균 시청시간", "평균시청시간(초)", 1, "초", "normal"),
            ("스킵률", "스킵률(%)", 1, "%", "inverse"),
        )
    else:
        extra = (
            ("팔로우", "팔로우", 0, "", "normal"),
            ("프로필 방문", "프로필방문", 0, "", "normal"),
        )
    cols = [*st.columns(4), *st.columns(4)]
    for col, label, column, kind in (
        (cols[0], "조회수", "조회수", "count"),
        (cols[1], "도달", "도달", "count"),
        (cols[2], "저장", "저장", "count"),
        (cols[3], "공유", "공유", "count"),
        (cols[4], "저장률", "저장률", "rate"),
        (cols[5], "참여율", "참여율", "rate"),
    ):
        value = _num(row[column], 1, "%") if kind == "rate" else _num(row[column])
        delta = versus(column)
        _metric(
            col,
            label,
            value,
            delta=delta,
            delta_description=f"{fmt} 중앙값 대비" if delta else None,
        )

    for col, (label, column, digits, suffix, color) in zip(cols[6:], extra, strict=True):
        measured = not pd.isna(row[column])
        delta = versus(column) if measured else None
        _metric(
            col,
            label,
            _num(row[column], digits, suffix),
            delta=delta,
            delta_color=color,
            delta_description=f"{fmt} 중앙값 대비" if delta else None,
            help=None if measured else NOT_YET + " 게시 후 30일 안의 게시물만 갱신돼요.",
        )

    st.subheader("게시 후 경과일별 조회수")
    curve = D.growth_curve(ctx.history, media_id)
    if len(curve) < 2:
        st.info("기록이 2개 이상 쌓이면 그래프가 보여요.")
    else:
        st.altair_chart(charts.growth_line(curve, fmt), width="stretch")
    if row["게시물URL"]:
        st.link_button("인스타그램에서 보기", row["게시물URL"], icon=":material/open_in_new:")


# ── 4. 태그 입력 ───────────────────────────────────────────────────

TAG_EDITOR_KEY = "tag_editor"
# 편집을 시작할 때 본 표. TAG_EDITOR_KEY로 시작해서 저장·취소 때 표 상태와 함께 지워진다.
TAG_BASE_KEY = f"{TAG_EDITOR_KEY}_base"
TAG_FLASH_KEY = "tag_flash"
# 표를 새로 그릴 때마다 올리는 번호. 표 상태를 지워도 브라우저의 표는 편집을 그대로 들고 있어서,
# 키를 바꿔야 표가 처음부터 다시 그려진다. TAG_EDITOR_KEY로 시작하지 않아 초기화 때 남는다.
TAG_VERSION_KEY = "tag_version"


def _editing(editor_key: str) -> bool:
    """표에 아직 저장하지 않은 편집이 있는지. Streamlit이 행 번호별 편집을 보관한다."""
    state = st.session_state.get(editor_key)
    return bool(state and state.get("edited_rows"))


def _reset_tag_editor() -> None:
    """표 편집과 보관한 시작 값을 지운다. 다음 실행에서 시트의 최신 값으로 다시 그린다."""
    for key in [k for k in st.session_state if str(k).startswith(TAG_EDITOR_KEY)]:
        del st.session_state[key]
    st.session_state[TAG_VERSION_KEY] = st.session_state.get(TAG_VERSION_KEY, 0) + 1


def _save_message(result: D.SaveResult) -> tuple[str, str]:
    """(종류, 문구). 종류는 success 또는 warning."""
    parts = [f"{result.saved}칸을 시트에 저장했어요."]
    if result.conflicts:
        parts.append(
            f"화면을 연 뒤 시트에서 바뀐 칸 {len(result.conflicts)}개는 덮어쓰지 않았어요."
            " 새로 불러온 값을 확인해 주세요."
        )
    if result.missing:
        parts.append(f"시트에서 찾지 못한 게시물 {len(result.missing)}개는 건너뛰었어요.")
    kind = "warning" if result.conflicts or result.missing else "success"
    return kind, " ".join(parts)


def tag_editor(
    ctx: Context,
    save: Callable[[dict], D.SaveResult] | None,
    reload: Callable[[], None],
) -> None:
    st.title("태그 입력")
    st.caption(
        "여기서 고친 지역·음식종류·기획유형은 구글 시트 content_tags에 바로 저장돼요. "
        "시트에서 고친 값도 사이드바의 '새로 불러오기'를 누르면 여기에 보여요. "
        "HTML 리포트·Looker에는 다음 수집 뒤에 반영돼요. 표의 회색 None은 빈 칸이에요."
    )
    flash = st.session_state.pop(TAG_FLASH_KEY, None)
    if flash:
        getattr(st, flash[0])(flash[1])
    if save is None:
        st.info("예시 데이터에서는 저장할 수 없어요. 시트에 연결하면 쓸 수 있어요.")

    table = D.tag_table(ctx.posts_all)
    blank = D.has_blank_tag(table)
    only_blank = st.toggle(
        f"빈 칸이 있는 게시물만 보기 ({int(blank.sum())}개)", value=bool(blank.any())
    )
    shown = table[blank] if only_blank else table
    editor_key = f"{TAG_EDITOR_KEY}-{only_blank}-{st.session_state.get(TAG_VERSION_KEY, 0)}"
    base_key = f"{TAG_BASE_KEY}-{only_blank}"
    # 편집 중이면 편집을 시작할 때 본 값으로 표를 그리고 충돌을 검사한다(D.editing_base).
    base = D.editing_base(st.session_state.get(base_key), shown, _editing(editor_key))
    st.session_state[base_key] = base
    if base.empty:
        st.success("빈 칸이 있는 게시물이 없어요.")
        return
    if base is not shown and not base.equals(shown):
        st.info(
            "편집 중이라 표는 편집을 시작할 때 값 그대로예요. 그새 시트에서 바뀐 칸은 "
            "저장할 때 덮어쓰지 않고 알려 드려요. 최신 값을 보려면 '편집 취소'를 누르세요."
        )

    edited = st.data_editor(
        base,
        key=editor_key,
        hide_index=True,
        width="stretch",
        disabled=["게시시각", "형식", "콘텐츠명"],
        column_order=["게시시각", "형식", "콘텐츠명", *D.EDITABLE_TAGS],
        column_config={
            "게시시각": st.column_config.DatetimeColumn("게시일", format="MM/DD", width="small"),
            "형식": st.column_config.TextColumn("형식", width="small"),
            "콘텐츠명": st.column_config.TextColumn("콘텐츠명", width="medium"),
            "지역": st.column_config.TextColumn("지역", max_chars=30),
            "음식종류": st.column_config.SelectboxColumn(
                "음식종류", options=D.TAG_CHOICES["음식종류"]
            ),
            "콘텐츠기획유형": st.column_config.SelectboxColumn(
                "기획유형", options=D.TAG_CHOICES["콘텐츠기획유형"]
            ),
        },
    )
    changes = D.tag_changes(base, edited)
    count = sum(len(columns) for columns in changes.values())
    with st.container(horizontal=True):
        clicked = st.button(
            f"시트에 저장 ({count}칸)",
            type="primary",
            icon=":material/save:",
            disabled=save is None or not changes,
        )
        st.button(
            "편집 취소",
            icon=":material/undo:",
            disabled=not _editing(editor_key),
            on_click=_reset_tag_editor,
        )
    if not clicked:
        return

    problems = D.invalid_tag_values(changes)
    if problems:
        st.error(f"목록에 없는 값이 있어요: {', '.join(problems)}")
        return
    try:
        result = save(changes)
    except Exception as error:  # 연결 정보·시트 내용은 화면에 내보내지 않는다
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status == 403:
            st.error(
                "이 서비스 계정에는 시트를 고칠 권한이 없어요. 시트 공유에서 편집자로 바꿔 주세요."
            )
        else:
            st.error(f"저장하지 못했어요 ({type(error).__name__}). 잠시 뒤 다시 해 주세요.")
        return
    st.session_state[TAG_FLASH_KEY] = _save_message(result)
    _reset_tag_editor()
    reload()
    st.rerun()
