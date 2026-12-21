"""인스타 성과 대시보드 (Streamlit).

실행: streamlit run dashboard/app.py --server.address localhost
시트 연결 정보(Streamlit secrets 또는 .env)가 없으면 예시 데이터로 뜬다. 연결 정보가 있으면
구글 로그인과 허용 목록을 통과해야 보인다(dashboard/auth.py).
"""

from __future__ import annotations

import hashlib
import sys
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

# 함께 배포되는 우리 코드. dashboard.data가 src.tag_options를 가져오므로 src도 본다.
OWN_PACKAGES = ("dashboard", "src")


def _source_digest() -> str:
    """우리 패키지 .py 파일들의 내용 지문."""
    digest = hashlib.sha256()
    for package in OWN_PACKAGES:
        for path in sorted((ROOT / package).glob("*.py")):
            digest.update(f"{package}/{path.name}".encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def _own_module_names() -> list[str]:
    return [name for name in list(sys.modules) if name.partition(".")[0] in OWN_PACKAGES]


def _forget_stale_modules(digest: str) -> None:
    """코드가 바뀌었는데 메모리에 남은 예전 모듈을 지운다.

    Streamlit은 앱을 열어 둔 사람이 있을 때 파일이 바뀌어야 예전 모듈을 지운다. 아무도
    열어 두지 않은 사이 배포되면 이 파일(app.py)만 새로 읽고 나머지는 예전 모듈을 그대로
    써서, 새로 더한 함수를 찾지 못한다(AttributeError). 이 파일은 매번 새로 읽히므로 여기서
    지문을 비교한다. 수정 시각은 파일 시스템에 따라 믿을 수 없어 내용을 본다.
    """
    loaded = getattr(sys.modules.get("dashboard"), "_source_digest", None)
    if loaded is None or loaded == digest:
        return
    for name in _own_module_names():
        sys.modules.pop(name, None)  # 이미 없어졌어도 괜찮다


@st.cache_resource(show_spinner=False)
def _reload_lock() -> threading.Lock:
    """모든 세션이 함께 쓰는 잠금. 이 파일의 변수는 실행마다 새로 생겨 나눠 쓸 수 없다."""
    return threading.Lock()


def _load_own_modules():
    """지문 확인 → 예전 모듈 지우기 → 다시 불러오기 → 지문 남기기를 한 세션씩 한다.

    두 세션이 함께 지우면 한쪽이 불러오는 중인 모듈을 다른 쪽이 지울 수 있다.
    """
    with _reload_lock():
        digest = _source_digest()
        _forget_stale_modules(digest)
        import dashboard
        from dashboard import auth, data, detail, home, ranking, sample_data, views

        dashboard._source_digest = digest  # 지금 불러온 모듈이 어떤 내용인지 남긴다
    return auth, data, detail, home, ranking, sample_data, views


# ── 우리 모듈 불러오기 (이 줄 위는 테스트가 따로 실행해 쓴다) ──
auth, D, detail, home, R, sample_data, views = _load_own_modules()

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
ctx = views.Context(
    posts=posts,
    history=history,
    daily=D.prepare_account_daily(rows["account_insight_snapshots"]),
    now=now,
    collected=D.last_collected(posts, rows["account_insight_snapshots"]),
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
