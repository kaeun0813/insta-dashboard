"""대시보드 로그인 검사.

호스팅의 공개 범위 설정에만 기대지 않고, 앱이 직접 구글 로그인과 허용 목록을 확인한다.
통과한 사람에게만 시트를 읽어 주고, 확인할 수 없으면 늘 막는 쪽으로 정한다.

Secrets에 넣는 값:
    allowed_emails = ["볼 수 있는 이메일", ...]
    [auth]  # st.login 설정
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

import streamlit as st

LOCAL_ENV = "DASHBOARD_LOCAL"
LOCAL_ADDRESSES = ("localhost", "127.0.0.1", "::1")

OPEN, LOGIN, DENIED, SETUP = "open", "login", "denied", "setup"


@dataclass(frozen=True)
class Access:
    state: str
    email: str = ""
    reason: str = ""


class AccessDenied(Exception):
    """저장하려는 지금은 볼 수 있는 사람이 아니다."""


def _normalize(email: object) -> str:
    return email.strip().lower() if isinstance(email, str) else ""


def allowed_emails(secrets: Mapping) -> set[str]:
    """허용 목록. 이메일 모양이 아닌 값은 뺀다(도메인 전체 허용은 없다)."""
    raw = secrets.get("allowed_emails") or []
    items = raw.split(",") if isinstance(raw, str) else raw
    if not isinstance(items, list | tuple):
        return set()
    emails = {_normalize(item) for item in items}
    return {email for email in emails if email.count("@") == 1 and email[0] != "@"}


def is_local(env: Mapping[str, str], address: str | None) -> bool:
    """이 컴퓨터에서만 열리는 실행인지. 환경 변수와 주소가 모두 맞아야 한다."""
    return env.get(LOCAL_ENV) == "1" and address in LOCAL_ADDRESSES


def decide(
    secrets: Mapping,
    user: Mapping,
    *,
    has_data: bool,
    local: bool = False,
    header_identity: bool = False,
) -> Access:
    """누구에게 무엇을 보여 줄지 정한다.

    has_data: 실제 시트에 연결할 수 있는지. 예시 데이터뿐이고 로그인 설정도 없으면 연다.
    header_identity: 요청 헤더의 값을 로그인 정보로 믿는 설정이 켜져 있는지. 앱에 바로
        접속하면 헤더를 꾸며 낼 수 있으므로 켜져 있으면 막는다.
    """
    if not secrets.get("auth"):
        if local or not has_data:
            return Access(OPEN)
        return Access(SETUP, reason="로그인 설정이 없어요.")
    if header_identity:
        return Access(
            SETUP, reason="요청 헤더로 로그인하는 설정(trustedUserHeaders)이 켜져 있어요."
        )
    allowed = allowed_emails(secrets)
    if not allowed:
        return Access(SETUP, reason="볼 수 있는 이메일 목록(allowed_emails)이 비어 있어요.")
    if user.get("is_logged_in") is not True:
        return Access(LOGIN)
    email = _normalize(user.get("email"))
    if user.get("email_verified") is not True or email not in allowed:
        return Access(DENIED, email=email)
    return Access(OPEN, email=email)


def _current_access(secrets: Mapping, *, has_data: bool) -> Access:
    return decide(
        secrets,
        st.user.to_dict(),
        has_data=has_data,
        local=is_local(os.environ, st.get_option("server.address")),
        header_identity=bool(st.get_option("server.trustedUserHeaders")),
    )


def recheck_access(secrets: Mapping) -> None:
    """시트에 쓰기 직전에 부른다. 통과하지 못하면 AccessDenied를 던진다.

    버튼 콜백은 앱 스크립트보다 먼저 돈다. require_access만 믿으면 편집하는 동안 허용
    목록에서 빠지거나 로그아웃한 사람도 한 번은 저장할 수 있다.
    """
    if _current_access(secrets, has_data=True).state != OPEN:
        raise AccessDenied


def require_access(secrets: Mapping, *, has_data: bool) -> str:
    """통과한 사람의 이메일을 돌려준다. 통과하지 못하면 여기서 화면을 끝낸다."""
    access = _current_access(secrets, has_data=has_data)
    if access.state == OPEN:
        return access.email

    st.title("인스타 성과 대시보드")
    if access.state == LOGIN:
        st.write("초대받은 구글 계정으로 로그인하면 볼 수 있어요.")
        st.button("구글로 로그인", type="primary", icon=":material/login:", on_click=st.login)
    elif access.state == DENIED:
        st.error("볼 수 없는 계정이에요." + (f" `{access.email}`" if access.email else ""))
        st.write("초대받은 계정으로 다시 로그인하거나, 관리자에게 초대를 요청해 주세요.")
        st.button("다른 계정으로 로그인", icon=":material/logout:", on_click=st.logout)
    else:
        st.error(f"{access.reason} 그래서 데이터를 보여 주지 않아요.")
        st.write("관리자가 앱 설정의 Secrets를 확인해야 해요.")
    st.stop()
