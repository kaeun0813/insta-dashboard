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

from dashboard import auth, detail, home, sample_data, views  # noqa: E402
from dashboard import data as D  # noqa: E402
from dashboard import ranking as R  # noqa: E402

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


def save_tags(changes: dict) -> D.SaveResult:
    """권한을 그 자리에서 다시 확인하고 저장한다. 설정도 새로 읽어야 바뀐 허용 목록이 걸린다."""
    auth.recheck_access(_secrets())
    return D.save_tags(conn, changes)


now = datetime.now(ZoneInfo("Asia/Seoul")).replace(tzinfo=None)
secrets = _secrets()
conn = D.find_connection(secrets)
# 시트를 읽기 전에 확인한다. 통과하지 못하면 여기서 멈춰 아래는 실행되지 않는다.
viewer = auth.require_access(secrets, has_data=conn is not None)
try:
    rows = load_rows(conn.sheet_id if conn else f"sample-{now.date()}", conn)
except Exception as error:  # 연결 정보 내용은 화면에 내보내지 않는다
    st.error(f"시트를 읽지 못했어요 ({type(error).__name__}). 연결 정보를 확인해 주세요.")
    st.stop()

# 태그는 원본(content_tags)의 지금 값으로 덮어써, 고친 태그가 다음 수집 전에도 보이게 한다.
posts = D.prepare_posts(D.merge_tags(rows["dashboard_dataset"], rows.get("content_tags", [])))
history = D.prepare_history(rows["dashboard_history_dataset"])
collected = pd.to_datetime(
    posts["마지막수집시각"], utc=True, errors="coerce", format="ISO8601"
).max()
ctx = views.Context(
    posts=posts,
    history=history,
    daily=D.prepare_account_daily(rows["account_insight_snapshots"]),
    now=now,
    collected=None if pd.isna(collected) else collected.tz_convert(D.KST_ZONE).tz_localize(None),
    save=None if conn is None else save_tags,
    reload=load_rows.clear,
    records=R.records(posts, history, now),
)

PAGES = {
    "overview": (home.overview, "한눈에 보기", ":material/space_dashboard:"),
    "post": (detail.post_detail, "게시물 상세", ":material/article:"),
    "content": (views.content, "콘텐츠 분석", ":material/scatter_plot:"),
    "tags": (views.tag_editor, "태그 입력", ":material/edit_note:"),
}


def _page(name: str) -> st.Page:
    draw, title, icon = PAGES[name]
    return st.Page(
        lambda: draw(ctx), title=title, icon=icon, url_path=name, default=name == "overview"
    )


ctx.pages = {name: _page(name) for name in PAGES}
nav = st.navigation(list(ctx.pages.values()))

with st.sidebar:
    if conn is None:
        st.caption(
            ":material/info: 예시 데이터예요. 시트 연결 정보가 없어서 지어낸 숫자를 보여 줘요."
        )
    elif ctx.collected is not None:
        st.caption(f"마지막 수집 {ctx.collected:%m/%d %H:%M}")
    if st.button("새로 불러오기", icon=":material/refresh:", width="stretch"):
        load_rows.clear()
        st.rerun()
    if viewer:
        st.divider()
        st.caption(f"`{viewer}`")
        st.button("로그아웃", icon=":material/logout:", width="stretch", on_click=st.logout)

st.html(views.STYLE)
nav.run()
