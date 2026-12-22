"""화면이 같이 쓰는 것과 콘텐츠 분석 · 태그 입력 페이지. 첫 화면은 home.py, 상세는 detail.py."""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd
import streamlit as st

from dashboard import charts
from dashboard import data as D
from dashboard import ranking as R
from dashboard.auth import AccessDenied
from dashboard.theme import PALETTE

NOT_YET = "새 수집 코드가 들어간 뒤부터 쌓이는 값이에요."
# 상세 화면에서 저장하지 않은 분류 입력. {media_id: {"base": 처음 본 값, "values": 지금 입력}}
DRAFTS = "tag_drafts"
# 상세에서 '목록으로'를 누르면 보던 게시물 줄로 돌아간다.
RETURN_TO = "return_to"
# 수집할 때 본문 첫 줄을 30자에서 자른다. 잘린 이름에만 말줄임표를 붙인다.
NAME_LIMIT = 29


# 누를 수 있는 글자는 링크처럼, 목록은 줄을 나눠 보이게 한다. 게시물 줄은 이름 버튼의 누르는
# 자리를 줄 전체로 넓혀(::after) 어디를 눌러도 상세가 열린다.
STYLE = f"""
<style>
/* 한글이 낱말 가운데에서 끊기지 않게 한다 */
p, li, h1, h3 {{ word-break: keep-all; overflow-wrap: break-word; }}
button[kind="tertiary"] {{ color: {PALETTE.primary}; text-align: left; }}
button[kind="tertiary"] p {{ text-decoration: underline; text-underline-offset: 3px; }}
[class*="st-key-row_"] {{
  position: relative; overflow: visible; padding: 10px 4px;
  border-top: 1px solid {PALETTE.border};
}}
[class*="st-key-row_"]:hover {{ background: {PALETTE.surface}; }}
[class*="st-key-row_"] [data-testid="stElementContainer"] {{ position: static; }}
[class*="st-key-row_"] button {{ position: static; padding: 0; min-height: 0; }}
[class*="st-key-row_"] button p {{ text-decoration: none; font-weight: 600; }}
[class*="st-key-row_"] button::after {{
  content: ""; position: absolute; inset: 0; z-index: 1;
}}
[class*="st-key-focus_"] {{
  border-color: {PALETTE.primary}; box-shadow: 0 0 0 1px {PALETTE.primary};
}}
/* 썸네일. 목록은 정사각형으로 잘라 줄 높이를 맞추고, 상세는 세로 비율을 살린다 */
.thumb-row, .thumb-detail {{ display: block; object-fit: cover; }}
.thumb-row {{ width: 48px; height: 48px; border-radius: 6px; }}
.thumb-detail {{ width: 96px; height: auto; max-height: 170px; border-radius: 8px; }}
.thumb-empty {{ background: {PALETTE.surface}; border: 1px solid {PALETTE.border}; }}
@media (max-width: 640px) {{
  [class*="st-key-row_"] > div:last-child {{ width: 112px !important; flex-basis: 112px; }}
  /* 휴대폰에서는 목록 썸네일을 숨긴다. 넣으면 제목 칸이 70px 남짓으로 줄어 한 줄에 몇 글자만 남는다 */
  [data-testid="stLayoutWrapper"]:has(> [class*="st-key-thumb_"]) {{ display: none; }}
  .thumb-detail {{ width: 72px; max-height: 128px; }}
  [class*="st-key-cards_"] [data-testid="stColumn"] {{
    min-width: calc(50% - 1rem); flex: 1 1 calc(50% - 1rem);
  }}
}}
</style>
"""


@dataclass
class Context:
    posts: pd.DataFrame
    history: pd.DataFrame
    daily: pd.DataFrame
    now: datetime  # KST 시각(tz 없음)
    collected: pd.Timestamp | None  # 마지막 수집 시각(KST)
    save: Callable[[dict], D.SaveResult] | None  # 예시 데이터면 None
    reload: Callable[[], None]
    records: dict[str, R.Record] = field(default_factory=dict)
    pages: dict = field(default_factory=dict)

    @property
    def today(self) -> date:
        return self.now.date()


def num(value, digits: int = 0, suffix: str = "") -> str:
    if value is None or pd.isna(value):
        return "–"
    return f"{value:,.{digits}f}{suffix}"


def pct_delta(change: float | None) -> str | None:
    """반올림해서 0%면 보이지 않는다. '+0%'에 위쪽 화살표가 붙어 오른 것처럼 보였다."""
    return None if change is None or round(change) == 0 else f"{change:+.0f}%"


def metric_card(column, label: str, value: str, **kwargs) -> None:
    with column:
        st.metric(label, value, border=True, **kwargs)


def plain(text: str) -> str:
    """게시물 이름의 기호가 마크다운(굵게·링크·색)으로 바뀌지 않게 한다."""
    return re.sub(r"([\\`*_{}\[\]()#+!|~$:<>-])", r"\\\1", str(text))


def thumbnail_html(url, css_class: str) -> str:
    """썸네일 <img>. 주소가 비었거나 만료됐으면 같은 크기의 빈 칸을 돌려준다.

    이미지가 하나에 수백 KB라 화면에 보일 때만 불러온다(loading=lazy).
    """
    url = D.usable_thumbnail(url)
    if not url:
        return f'<div class="{css_class} thumb-empty"></div>'
    return f'<img class="{css_class}" src="{html.escape(url, quote=True)}" alt="" loading="lazy">'


def short_name(post: pd.Series) -> str:
    name = post["콘텐츠명"]
    return f"{name}…" if len(name) >= NAME_LIMIT else name


def draft_ids() -> set[str]:
    return set(st.session_state.get(DRAFTS, {}))


def open_post(ctx: Context, media_id: str, basis: str = R.LATEST, focus: str | None = None) -> None:
    """상세로 간다. 목록에서 보던 비교 시점과 지표를 그대로 가져간다."""
    st.session_state["post_id"] = media_id
    st.session_state["detail_basis"] = basis
    st.session_state["detail_focus"] = focus
    st.switch_page(ctx.pages["post"])


def scroll_to_row(media_id: str) -> None:
    """목록에서 그 게시물 줄이 보이게 내린다. Streamlit은 페이지를 옮기면 맨 위로 간다."""
    if not media_id.isdigit():  # 스크립트에 넣는 값이라 숫자만 받는다
        return
    st.html(
        f"<script>document.querySelector('.st-key-row_{media_id}')"
        "?.scrollIntoView({block: 'center'});</script>",
        unsafe_allow_javascript=True,
    )


def save_message(result: D.SaveResult) -> tuple[str, str]:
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


def save_error(error: Exception) -> str:
    """저장 실패 문구. 연결 정보와 시트 내용은 넣지 않는다."""
    if isinstance(error, AccessDenied):
        return "지금 계정으로는 저장할 수 없어요. 로그인 상태를 확인해 주세요."
    status = getattr(getattr(error, "response", None), "status_code", None)
    if status == 403:
        return "이 서비스 계정에는 시트를 고칠 권한이 없어요. 시트 공유에서 편집자로 바꿔 주세요."
    return f"저장하지 못했어요 ({type(error).__name__}). 잠시 뒤 다시 해 주세요."


# ── 콘텐츠 분석 ─────────────────────────────────────────────────


def _clear_content_filters() -> None:
    st.session_state.update(period="전체", regions=[], foods=[], plans=[])


def _content_posts(ctx: Context) -> pd.DataFrame:
    """이 화면에만 쓰는 필터. 화면을 옮겨 다녀도 고른 값이 남는다."""
    keep = {"persist_state": "session"}
    with st.container(horizontal=True, gap="small"):
        period = st.selectbox("게시일", list(D.PERIODS), key="period", width=160, **keep)
        picked = [
            tuple(
                st.multiselect(
                    label,
                    D.tag_options(ctx.posts, column),
                    placeholder="전체",
                    key=key,
                    width=160,
                    **keep,
                )
            )
            for label, column, key in (
                ("지역", "지역", "regions"),
                ("음식종류", "음식종류", "foods"),
                ("기획유형", "콘텐츠기획유형", "plans"),
            )
        ]
    posts = D.filter_posts(ctx.posts, D.PostFilter(D.PERIODS[period], *picked), ctx.today)
    chosen = [plain(", ".join(values)) for values in picked if values]
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.caption(
            " · ".join([f"게시일 {period}", *chosen, f"게시물 {len(posts)}개"]), width="content"
        )
        if chosen or period != "전체":
            st.button("전체 해제", type="tertiary", on_click=_clear_content_filters)
    return posts


def content(ctx: Context) -> None:
    st.title("콘텐츠 분석")
    filtered = _content_posts(ctx)
    if filtered.empty:
        st.info("필터에 맞는 게시물이 없어요.")
        return

    st.subheader("릴스와 피드 평균")
    summary = D.format_summary(filtered)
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
    posts = filtered if fmt == "전체" else filtered[filtered["형식"] == fmt]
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


# ── 태그 입력 ───────────────────────────────────────────────────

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


def tag_editor(ctx: Context) -> None:
    st.title("태그 입력")
    st.caption(
        "여기서 고친 지역·음식종류·기획유형은 구글 시트 content_tags에 바로 저장돼요. "
        "시트에서 고친 값도 사이드바의 '새로 불러오기'를 누르면 여기에 보여요. "
        "HTML 리포트·Looker에는 다음 수집 뒤에 반영돼요. 표의 회색 None은 빈 칸이에요."
    )
    flash = st.session_state.pop(TAG_FLASH_KEY, None)
    if flash:
        getattr(st, flash[0])(flash[1])
    if ctx.save is None:
        st.info("예시 데이터에서는 저장할 수 없어요. 시트에 연결하면 쓸 수 있어요.")

    table = D.tag_table(ctx.posts)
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

    # 썸네일은 보기만 하는 칸이라 기준 값(base)에 넣지 않는다. 그래서 충돌 검사와 무관하다.
    # 자료형은 문자열로 못 박는다. Streamlit은 키가 있는 편집 표를 열 자료형으로 알아봐서,
    # 주소가 모두 비었을 때(null 형)와 하나라도 있을 때(문자열 형)가 다르면 다른 표로 보고
    # 저장 전 편집을 지운다. 주소가 만료되거나 수집으로 새로 들어올 때 그렇게 된다.
    urls = ctx.posts.set_index("media_id")["썸네일URL"]
    thumbs = pd.Series(
        [D.usable_thumbnail(urls.get(media_id)) or None for media_id in base.index],
        index=base.index,
        dtype="string",
    )
    edited = st.data_editor(
        base.assign(썸네일=thumbs),
        key=editor_key,
        hide_index=True,
        width="stretch",
        row_height=48,
        disabled=["썸네일", "게시시각", "형식", "콘텐츠명"],
        column_order=["썸네일", "게시시각", "형식", "콘텐츠명", *D.EDITABLE_TAGS],
        column_config={
            "썸네일": st.column_config.ImageColumn("", width=48),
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
            disabled=ctx.save is None or not changes,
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
        result = ctx.save(changes)
    except Exception as error:  # 연결 정보·시트 내용은 화면에 내보내지 않는다
        st.error(save_error(error))
        return
    st.session_state[TAG_FLASH_KEY] = save_message(result)
    _reset_tag_editor()
    ctx.reload()
    st.rerun()
