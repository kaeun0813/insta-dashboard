"""대시보드 색: 네이비 + 앰버 (2026-12-13 A안으로 결정).

릴스는 운영 로고의 앰버, 피드와 버튼은 네이비다. 화면 테마 값은 .streamlit/config.toml에도
같게 적혀 있다(Streamlit이 그 파일을 읽는다). 둘이 어긋나면 tests/test_dashboard_data.py가 잡는다.
"""

from __future__ import annotations

from dataclasses import dataclass

LOGO_AMBER = "#FDA80A"


@dataclass(frozen=True)
class Palette:
    primary: str  # 선택된 버튼·링크, 피드 배지
    text: str
    surface: str  # 사이드바·입력창·표 머리
    border: str
    feed: str
    ink_2: str  # 보조 글자·차트 보조선
    ink_3: str  # 흐린 선
    reels: str = LOGO_AMBER

    def streamlit_theme(self) -> dict[str, dict[str, str]]:
        """config.toml의 [theme]·[theme.sidebar]에 들어갈 색."""
        return {
            "theme": {
                "primaryColor": self.primary,
                "backgroundColor": "#FFFFFF",
                "secondaryBackgroundColor": self.surface,
                "textColor": self.text,
                "borderColor": self.border,
                "orangeColor": self.reels,
                "orangeTextColor": "#8A5300",
            },
            "theme.sidebar": {
                "backgroundColor": self.surface,
                "secondaryBackgroundColor": "#FFFFFF",
                "borderColor": self.border,
            },
        }


PALETTE = Palette(
    primary="#2B4C7E",
    text="#17212F",
    surface="#F2F5F9",
    border="#DDE3EC",
    feed="#2B4C7E",
    ink_2="#5A6778",
    ink_3="#A3AEBD",
)
