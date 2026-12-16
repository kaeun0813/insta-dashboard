"""인스타 성과 대시보드 (Streamlit).

실행: streamlit run dashboard/app.py --server.address localhost
시트 연결 정보(Streamlit secrets 또는 .env)가 없으면 예시 데이터로 뜬다. 연결 정보가 있으면
구글 로그인과 허용 목록을 통과해야 보인다(dashboard/auth.py).
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

from dashboard import auth, sample_data, views  # noqa: E402
from dashboard import data as D  # noqa: E402

st.set_page_config(
    page_title="인스타 성과 대시보드", page_icon=":material/insights:", layout="wide"
)
load_dotenv()


def _secrets() -> dict:
    """secrets.toml이 없으면 빈 dict. 없을 때 st.secrets를 읽으면 예외가 난다."""
    try:
        return {key: st.secrets[key] for key in st.secrets}
    except Exception:
        return {}


@st.cache_data(ttl=600, show_spinner="시트를 불러오는 중이에요")
def load_rows(key: str, _conn: D.Connection | None) -> dict[str, list[dict]]:
    """key가 같으면 10분 동안 다시 읽지 않는다."""
    if _conn is None:
        return sample_data.build(datetime.now(ZoneInfo("Asia/Seoul")).date())
    return D.read_sheets(_conn)


today = datetime.now(ZoneInfo("Asia/Seoul")).date()
secrets = _secrets()
conn = D.find_connection(secrets)
# 시트를 읽기 전에 확인한다. 통과하지 못하면 여기서 멈춰 아래는 실행되지 않는다.
viewer = auth.require_access(secrets, has_data=conn is not None)
try:
    rows = load_rows(conn.sheet_id if conn else f"sample-{today}", conn)
except Exception as error:  # 연결 정보 내용은 화면에 내보내지 않는다
    st.error(f"시트를 읽지 못했어요 ({type(error).__name__}). 연결 정보를 확인해 주세요.")
    st.stop()

# 태그는 원본(content_tags)의 지금 값으로 덮어써, 고친 태그가 다음 수집 전에도 보이게 한다.
posts_all = D.prepare_posts(D.merge_tags(rows["dashboard_dataset"], rows.get("content_tags", [])))
ctx = views.Context(
    posts_all=posts_all,
    posts=posts_all,
    history=D.prepare_history(rows["dashboard_history_dataset"]),
    daily=D.prepare_account_daily(rows["account_insight_snapshots"]),
    today=today,
    is_sample=conn is None,
)

nav = st.navigation(
    [
        st.Page(
            lambda: views.overview(ctx),
            title="한눈에 보기",
            icon=":material/space_dashboard:",
            url_path="overview",
            default=True,
        ),
        st.Page(
            lambda: views.content(ctx),
            title="콘텐츠 분석",
            icon=":material/scatter_plot:",
            url_path="content",
        ),
        st.Page(
            lambda: views.post_detail(ctx),
            title="게시물 상세",
            icon=":material/article:",
            url_path="post",
        ),
        st.Page(
            lambda: views.tag_editor(
                ctx,
                save=None if conn is None else (lambda changes: D.save_tags(conn, changes)),
                reload=load_rows.clear,
            ),
            title="태그 입력",
            icon=":material/edit_note:",
            url_path="tags",
        ),
    ]
)

with st.sidebar:
    st.caption("게시물 필터")
    period = st.selectbox("게시일", list(D.PERIODS), key="period")
    regions = st.multiselect(
        "지역", D.tag_options(posts_all, "지역"), placeholder="전체", key="regions"
    )
    foods = st.multiselect(
        "음식종류", D.tag_options(posts_all, "음식종류"), placeholder="전체", key="foods"
    )
    plans = st.multiselect(
        "기획유형", D.tag_options(posts_all, "콘텐츠기획유형"), placeholder="전체", key="plans"
    )
    st.divider()
    if ctx.is_sample:
        st.caption(
            ":material/info: 예시 데이터예요. 시트 연결 정보가 없어서 지어낸 숫자를 보여 줘요."
        )
    else:
        collected = pd.to_datetime(
            posts_all["마지막수집시각"], utc=True, errors="coerce", format="ISO8601"
        ).max()
        if not pd.isna(collected):
            st.caption(f"마지막 수집 {collected.tz_convert('Asia/Seoul'):%m/%d %H:%M}")
    if st.button("새로 불러오기", icon=":material/refresh:", width="stretch"):
        load_rows.clear()
        st.rerun()
    if viewer:
        st.divider()
        st.caption(f"`{viewer}`")
        st.button("로그아웃", icon=":material/logout:", width="stretch", on_click=st.logout)

ctx.posts = D.filter_posts(
    posts_all,
    D.PostFilter(
        days=D.PERIODS[period], regions=tuple(regions), foods=tuple(foods), plans=tuple(plans)
    ),
    today,
)
nav.run()
