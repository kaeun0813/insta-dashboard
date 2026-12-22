"""게시물 상세: 목록에서 보던 비교 시점 그대로 성과를 보고, 빈 분류를 채우고, 목록으로 돌아간다."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import charts
from dashboard import data as D
from dashboard import ranking as R
from dashboard.views import (
    DRAFTS,
    NOT_YET,
    RETURN_TO,
    Context,
    metric_card,
    num,
    pct_delta,
    plain,
    save_error,
    save_message,
    short_name,
    thumbnail_html,
)

SAVED = "tag_saved"  # 마지막 저장 결과 (media_id, 종류, 문구)
CARDS = ("조회수", "도달", "저장률", "공유율")
TAG_LABELS = {"지역": "지역", "음식종류": "음식종류", "콘텐츠기획유형": "기획유형"}


def post_detail(ctx: Context) -> None:
    if ctx.posts.empty:
        st.title("게시물 상세")
        st.info("아직 모은 게시물이 없어요.")
        return
    posts = ctx.posts.set_index("media_id", drop=False)
    labels = {
        media_id: f"{row['게시시각']:%Y-%m-%d} · {row['형식']} · {short_name(row)}"
        for media_id, row in posts.iterrows()
    }
    state = st.session_state
    if state.get("post_id") not in labels:
        state["post_id"] = next(iter(labels))
    state.setdefault("detail_basis", R.LATEST)

    with st.container(horizontal=True, vertical_alignment="center"):
        if st.button("목록으로", icon=":material/arrow_back:"):
            st.session_state[RETURN_TO] = st.session_state["post_id"]
            st.switch_page(ctx.pages["overview"])
        media_id = st.selectbox(
            "게시물",
            list(labels),
            format_func=labels.get,
            key="post_id",
            label_visibility="collapsed",
            persist_state="session",
        )
    post = posts.loc[media_id]
    fmt = post["형식"]

    # 썸네일을 띄울 수 없으면(만료·없음) 빈 칸 없이 제목만 둔다.
    has_thumb = bool(D.usable_thumbnail(post["썸네일URL"]))
    with st.container(horizontal=True, vertical_alignment="center", gap="medium", wrap=False):
        if has_thumb:
            with st.container(width="content"):
                st.html(thumbnail_html(post["썸네일URL"], "thumb-detail"))
        with st.container(gap="small"):
            st.title(plain(short_name(post)))
            with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                st.badge(fmt, color="orange" if fmt == D.REELS else "primary")
                st.caption(f"{post['게시시각']:%Y.%m.%d} 게시", width="content")
                if post["협찬여부"] == "협찬":
                    st.badge("협찬", color="gray")
                if post["게시물URL"]:
                    st.link_button(
                        "인스타그램에서 보기", post["게시물URL"], icon=":material/open_in_new:"
                    )

    _performance(ctx, post)
    _tag_form(ctx, post)
    _growth(ctx, post)


# ── 성과 ────────────────────────────────────────────────────────────


def _record_text(record: R.Record) -> str:
    """최신 누적 값의 기록 범위. 기간이 끝났어도 빠진 기록이 있으면 함께 적는다."""
    if record.last_at is None:
        return "수집 기록이 없어요."
    state = "" if record.state == R.SHORT else f" · {record.state}"  # 부족은 배지로 따로 보인다
    parts = [f"마지막 기록 {record.last_at:%-m/%-d} (게시 후 {record.last_day}일째){state}."]
    if record.first_day > 1:
        parts.append(f"첫 기록은 게시 후 {record.first_day}일째예요.")
    if record.missing_days:
        shown = ", ".join(f"{day}일째" for day in record.missing_days[:5])
        more = " 등" if len(record.missing_days) > 5 else ""
        parts.append(f"기록이 빠진 날: {shown}{more}.")
    return " ".join(parts)


def _why_empty(ctx: Context, post: pd.Series, record: R.Record, basis: str) -> str:
    """고른 비교 시점에 지표가 하나도 없는 까닭."""
    if basis == R.LATEST:
        return "이 게시물은 아직 모은 지표가 없어요."
    if (ctx.now - post["게시시각"]).days < R.COMPARE_DAY:
        why = "아직 올린 지 7일이 안 됐어요."
    elif record.first_day is not None and record.first_day > R.COMPARE_DAY:
        why = f"첫 기록이 게시 후 {record.first_day}일째예요."
    elif record.last_day is not None and record.last_day < R.COMPARE_DAY:
        why = f"게시 후 {record.last_day}일째까지만 기록됐어요."
    else:
        why = "게시 후 7일째 기록이 빠졌어요."
    return f"{why} 위에서 '{R.LATEST}'을 고르면 마지막 기록을 볼 수 있어요."


def _performance(ctx: Context, post: pd.Series) -> None:
    media_id, fmt, record = post["media_id"], post["형식"], ctx.records[post["media_id"]]
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.subheader("성과", width="stretch")
            basis = st.segmented_control(
                "비교 시점",
                [R.DAY7, R.LATEST],
                required=True,
                key="detail_basis",
                label_visibility="collapsed",
                persist_state="session",
            )
        peers = R.with_basis(ctx.posts[ctx.posts["형식"] == fmt], ctx.history, basis)
        mine = peers.loc[peers["media_id"] == media_id].iloc[0]
        blank = [name for name in CARDS if pd.isna(mine[name])]
        if len(blank) == len(CARDS):
            st.markdown("**비교 기록 없음**" if basis == R.DAY7 else "**기록 없음**")
            st.caption(_why_empty(ctx, post, record, basis))
        else:
            if basis == R.DAY7:
                st.caption(f"게시 후 7일째 기록이에요. 순위는 7일 기록이 있는 {fmt}끼리 매겨요.")
            else:
                if record.state == R.SHORT:
                    st.badge(record.state, color="orange")
                st.caption(f"{_record_text(record)} 순위는 {fmt} 전체에서 매겨요.")
            cols = st.container(key="cards_detail").columns(4)
            for col, name in zip(cols, CARDS, strict=True):
                focused = st.session_state.get("detail_focus") == name
                with col.container(
                    border=True,
                    height="stretch",
                    gap="xsmall",
                    key=f"focus_{name}" if focused else None,
                ):
                    is_rate = name in R.COUNT_OF
                    st.metric(name, num(mine[name], 1, "%") if is_rate else num(mine[name]))
                    st.caption(R.place(peers, media_id, name) or "순위 없음")
                    if is_rate and not pd.isna(mine[R.COUNT_OF[name]]):
                        count = R.COUNT_OF[name]
                        st.caption(f"{count} {num(mine[count])}번")
            if blank:
                st.caption(f"{', '.join(blank)} 값이 없어요. 나머지는 그대로 볼 수 있어요.")
            if mine["도달 적음"]:
                st.caption(
                    f":orange-badge[도달 적음] {num(mine['도달'])}개 계정이 본 결과예요. 한두 명의 "
                    "저장이나 공유로도 비율과 순위가 크게 바뀌어요."
                )
        with st.expander("다른 지표 (최신 누적)"):
            _other_metrics(ctx, post)


def _other_metrics(ctx: Context, post: pd.Series) -> None:
    """참여율과 형식별 지표. 7일째 값이 따로 없어 늘 최신 누적으로 보여 준다."""
    if post["형식"] == D.REELS:
        extra = (
            ("평균 시청시간", "평균시청시간(초)", 1, "초", "normal"),
            ("스킵률", "스킵률(%)", 1, "%", "inverse"),
        )
    else:
        extra = (
            ("팔로우", "팔로우", 0, "", "normal"),
            ("프로필 방문", "프로필방문", 0, "", "normal"),
        )
    items = (
        ("좋아요", "좋아요", 0, "", "normal"),
        ("댓글", "댓글", 0, "", "normal"),
        ("참여율", "참여율", 1, "%", "normal"),
        *extra,
    )
    for col, (label, column, digits, suffix, color) in zip(st.columns(5), items, strict=True):
        measured = not pd.isna(post[column])
        change = D.compare_to_format(ctx.posts, post["형식"], column, post[column])
        delta = pct_delta(change)
        metric_card(
            col,
            label,
            num(post[column], digits, suffix),
            delta=delta,
            delta_color=color,
            delta_description=f"{post['형식']} 중앙값 대비" if delta else None,
            help=None if measured else NOT_YET + " 게시 후 30일 안의 게시물만 갱신돼요.",
        )


# ── 분류 입력 ───────────────────────────────────────────────────────


def _key(media_id: str, column: str) -> str:
    return f"tagform_{media_id}_{column}"


def _typed(media_id: str) -> dict[str, str]:
    return {c: (st.session_state.get(_key(media_id, c)) or "").strip() for c in D.EDITABLE_TAGS}


def _keep_draft(media_id: str, base: dict[str, str]) -> None:
    """입력이 바뀔 때마다 불린다. 처음 본 값과 같아지면 초안을 지운다.

    base는 편집을 시작할 때 본 값이다. 저장할 때 그새 시트가 바뀌었는지 이 값으로 확인한다.
    """
    drafts, values = st.session_state.setdefault(DRAFTS, {}), _typed(media_id)
    st.session_state.pop(SAVED, None)
    if values == base:
        drafts.pop(media_id, None)
    else:
        drafts[media_id] = {"base": base, "values": values}


def _drop_draft(media_id: str) -> None:
    st.session_state.get(DRAFTS, {}).pop(media_id, None)
    st.session_state.pop(SAVED, None)


def _save_draft(ctx: Context, media_id: str) -> None:
    """초안을 시트에 저장한다. 실패하면 입력을 그대로 둔다.

    버튼 콜백으로 돌아서 저장이 끝난 뒤에 다음 클릭이 처리된다. 연달아 눌러도 두 번째에는
    초안이 없어 아무것도 쓰지 않는다.
    """
    draft = st.session_state.get(DRAFTS, {}).get(media_id)
    if draft is None or ctx.save is None:
        return
    changes = {media_id: _changed(draft)}
    problems = D.invalid_tag_values(changes)
    if problems:
        text = f"목록에 없는 값이 있어요: {', '.join(problems)}"
        st.session_state[SAVED] = (media_id, "error", text)
        return
    try:
        result = ctx.save(changes)
    except Exception as error:  # 연결 정보·시트 내용은 화면에 내보내지 않는다
        st.session_state[SAVED] = (media_id, "error", f"{save_error(error)} 입력은 그대로 있어요.")
        return
    _drop_draft(media_id)
    st.session_state[SAVED] = (media_id, *save_message(result))
    ctx.reload()


def _changed(draft: dict) -> dict[str, tuple[str, str]]:
    base, values = draft["base"], draft["values"]
    return {c: (base[c], values[c]) for c in D.EDITABLE_TAGS if base[c] != values[c]}


def _tag_form(ctx: Context, post: pd.Series) -> None:
    media_id, state = post["media_id"], st.session_state
    fresh = {c: "" if post[c] == D.UNTAGGED else post[c] for c in D.EDITABLE_TAGS}
    draft = state.setdefault(DRAFTS, {}).get(media_id)
    base = draft["base"] if draft else fresh
    start = draft["values"] if draft else fresh
    for column in D.EDITABLE_TAGS:
        key = _key(media_id, column)
        # 편집 중이 아니면 시트의 지금 값으로 맞춘다. 입력 중인 앞뒤 빈칸은 건드리지 않는다.
        if key not in state or (state[key] or "").strip() != start[column]:
            state[key] = start[column]

    with st.container(border=True):
        blank = sum(not value for value in fresh.values())
        with st.container(horizontal=True, vertical_alignment="center"):
            st.subheader("분류", width="stretch")
            st.caption(f"비어 있는 칸 {blank}개" if blank else "모두 입력했어요", width="content")
        watch = {"on_change": _keep_draft, "args": (media_id, base)}
        cols = st.columns(3)
        cols[0].text_input(
            TAG_LABELS["지역"],
            key=_key(media_id, "지역"),
            placeholder="예: 서울 성수",
            max_chars=30,
            live=True,
            **watch,
        )
        for col, column in zip(cols[1:], ("음식종류", "콘텐츠기획유형"), strict=True):
            options = ["", *D.TAG_CHOICES[column]]
            options += [v for v in {base[column], start[column]} if v not in options]
            col.selectbox(
                TAG_LABELS[column],
                options,
                key=_key(media_id, column),
                format_func=lambda value: value or "선택하세요",
                **watch,
            )
        saved = state.get(SAVED)
        saved = saved if saved and saved[0] == media_id else None
        with st.container(horizontal=True, vertical_alignment="center"):
            st.button(
                "저장",
                type="primary",
                icon=":material/save:",
                disabled=draft is None or ctx.save is None,
                on_click=_save_draft,
                args=(ctx, media_id),
            )
            st.button(
                "입력 취소",
                icon=":material/undo:",
                disabled=draft is None,
                on_click=_drop_draft,
                args=(media_id,),
            )
            if draft:
                st.caption(
                    f"저장하지 않은 변경 {len(_changed(draft))}칸이 있어요.", width="content"
                )
            elif saved and saved[1] == "success":
                st.caption("저장했어요.", width="content")
            else:
                st.caption("변경 사항이 없어요.", width="content")
        if saved and saved[1] != "success":
            getattr(st, saved[1])(saved[2])
        if ctx.save is None:
            st.caption("예시 데이터에서는 저장할 수 없어요.")


# ── 성장 비교 ───────────────────────────────────────────────────────


def _growth(ctx: Context, post: pd.Series) -> None:
    media_id, fmt = post["media_id"], post["형식"]
    same = ctx.posts[ctx.posts["형식"] == fmt]
    peers = R.with_basis(same, ctx.history, R.DAY7).dropna(subset=["조회수"])["media_id"]
    others = [other for other in peers if other != media_id]
    with st.container(border=True):
        st.subheader(f"다른 {fmt}와 성장 비교")
        lines = R.growth_lines(ctx.history, [media_id, *others])
        if not (lines["media_id"] == media_id).any():
            st.info(f"게시 후 {R.GROWTH_DAYS}일까지의 기록이 없어서 그릴 수 없어요.")
            return
        skipped = len(same) - 1 - len(others)
        note = f" · 7일째 기록이 없는 {skipped}개 제외" if skipped else ""
        st.caption(f"비교 가능한 다른 {fmt} {len(others)}개{note}")
        lines = lines.merge(ctx.posts[["media_id", "콘텐츠명"]], on="media_id")
        st.altair_chart(charts.growth_compare(lines, media_id, fmt), width="stretch")
        st.caption("굵은 선이 이 게시물이에요. 선이 끊긴 곳은 기록이 빠진 날이에요.")
