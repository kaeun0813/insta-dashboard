"""시트 연결 정보가 없을 때 쓰는 예시 데이터.

실제 시트와 열 이름이 같아서 같은 가공 코드를 거친다. 게시물 이름과 숫자는 모두 지어낸 값이다.
새 지표(스킵률·팔로우·프로필방문)는 실제 수집처럼 최근 30일 안의 게시물에만 채운다.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, date, datetime, time, timedelta, timezone

KST = timezone(timedelta(hours=9))
WINDOW_DAYS = 30
ACCOUNT_DAYS = 200

# (콘텐츠명, 형식, 지역, 음식종류, 콘텐츠기획유형) — 빈 칸은 사람이 아직 태그를 안 넣은 경우
CONTENTS = [
    ("성수 파스타 맛집", "REELS", "서울", "양식", "장소소개"),
    ("을지로 노가리 골목", "REELS", "서울", "술집", "장소소개"),
    ("서울 냉면 지도", "FEED", "서울", "한식", "맛집모음추천"),
    ("부산 돼지국밥 3곳", "REELS", "부산", "한식", "맛집모음추천"),
    ("제주 흑돼지 구이", "REELS", "제주", "고기·구이", "장소소개"),
    ("망원시장 먹거리 투어", "REELS", "서울", "시장·먹거리", "맛집모음추천"),
    ("부산 해운대 카페 정리", "FEED", "부산", "카페·디저트", "맛집모음추천"),
    ("연남동 디저트 카페", "REELS", "서울", "카페·디저트", "장소소개"),
    ("편의점 신상 간편식", "REELS", "", "제품·간편식", "정보·꿀팁"),
    ("대구 막창 골목", "REELS", "대구", "고기·구이", "맛집모음추천"),
    ("줄 서는 빵집 꿀팁", "FEED", "서울", "카페·디저트", "정보·꿀팁"),
    ("수원 통닭거리", "REELS", "경기", "고기·구이", "장소소개"),
    ("광장시장 빈대떡", "REELS", "서울", "시장·먹거리", "장소소개"),
    ("부산 밀면 비교", "REELS", "부산", "한식", "정보·꿀팁"),
    ("제주 맛집 일주일 기록", "FEED", "제주", "기타", "일상·브이로그"),
    ("제주 해장국 아침", "REELS", "제주", "한식", "일상·브이로그"),
    ("강남 오마카세 입문", "REELS", "서울", "일식", "정보·꿀팁"),
    ("홍대 떡볶이 3대장", "REELS", "서울", "분식", "맛집모음추천"),
    ("성수 팝업 디저트", "FEED", "", "카페·디저트", "장소소개"),
    ("퇴근 후 혼술 브이로그", "REELS", "서울", "술집", "일상·브이로그"),
    ("판교 점심 맛집 모음", "REELS", "경기", "한식", "맛집모음추천"),
    ("인천 차이나타운 짜장면", "REELS", "경기", "중식", ""),
]
# 오늘로부터 며칠 전에 올렸는지 (CONTENTS 순서대로)
AGES = [2, 6, 11, 17, 23, 29, 36, 42, 49, 55, 63, 70, 78, 86, 95, 104, 113, 122, 133, 145, 158, 172]


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S+0000")


def _rate(part: float, reach: float) -> float | str:
    return round(part / reach * 100, 2) if reach else ""


def _post_metrics(rng: random.Random, reels: bool, grown: float) -> dict:
    quality = rng.lognormvariate(0, 0.55)
    reach = max(30, round((1800 if reels else 380) * quality * grown))
    views = round(reach * (rng.uniform(1.15, 1.35) if reels else rng.uniform(1.8, 3.0)))
    likes = round(reach * rng.uniform(3, 7 if reels else 10) / 100)
    comments = round(reach * rng.uniform(0.2, 1.2) / 100)
    saved = round(reach * (rng.uniform(1.2, 4.5) if reels else rng.uniform(5, 11)) / 100)
    shares = round(reach * (rng.uniform(0.4, 2.2) if reels else rng.uniform(1, 3)) / 100)
    total = likes + comments + saved + shares
    avg_watch = round(rng.uniform(5.5, 12.5), 1) if reels else ""
    return {
        "조회수": views,
        "도달": reach,
        "좋아요": likes,
        "댓글": comments,
        "저장": saved,
        "공유": shares,
        "총상호작용": total,
        "총상호작용출처": "Instagram API",
        "저장률": _rate(saved, reach),
        "공유율": _rate(shares, reach),
        "참여율": _rate(total, reach),
        "총시청시간(초)": round(avg_watch * views) if reels else "",
        "평균시청시간(초)": avg_watch,
    }


def _scale(metrics: dict, ratio: float) -> dict:
    keys = ("조회수", "도달", "좋아요", "댓글", "저장", "공유", "총상호작용")
    scaled = {key: max(0, round(metrics[key] * ratio)) for key in keys}
    reach = scaled["도달"]
    scaled["저장률"] = _rate(scaled["저장"], reach)
    scaled["공유율"] = _rate(scaled["공유"], reach)
    scaled["참여율"] = _rate(scaled["총상호작용"], reach)
    return scaled


def build(today: date, seed: int = 7) -> dict[str, list[dict]]:
    """대시보드가 읽는 시트와 같은 모양의 행 목록을 만든다."""
    rng = random.Random(seed)
    now = datetime.combine(today, time(9, 10), KST)
    posts, history, tag_rows = [], [], []
    post_days: dict[date, float] = {}

    for index, ((name, fmt, region, food, plan), age) in enumerate(
        zip(CONTENTS, AGES, strict=True)
    ):
        reels = fmt == "REELS"
        published = datetime.combine(today - timedelta(days=age), time(rng.randint(11, 21)), KST)
        tracked = min(age, WINDOW_DAYS)  # 수집기는 게시 후 30일까지만 갱신한다
        tau = 2.5 if reels else 1.5
        full = _post_metrics(rng, reels, 1.0)
        final_ratio = 1 - math.exp(-(tracked + 0.5) / tau)
        latest = _scale(full, final_ratio)
        recent = age <= WINDOW_DAYS
        media_id = str(17900000000000000 + index * 7919)
        tags = {
            "지역": region,
            "음식종류": food,
            "콘텐츠기획유형": plan,
            "협찬여부": "협찬" if index % 6 == 3 else "비협찬",
            "가격정보포함": "Y" if index % 3 == 0 else "N",
        }
        extra = {
            "스킵률(%)": round(rng.uniform(42, 72), 1) if reels and recent else "",
            "팔로우": rng.randint(0, 5) if not reels and recent else "",
            "프로필방문": rng.randint(3, 25) if not reels and recent else "",
        }
        tag_rows.append(
            {"media_id": media_id, "thumbnail_url": "", "permalink": "", "콘텐츠명": name, **tags}
        )
        posts.append(
            {
                "media_id": media_id,
                "썸네일URL": "",
                "콘텐츠명": name,
                "게시일": published.strftime("%Y-%m-%d %H:%M"),
                "게시물형식": fmt,
                **tags,
                **latest,
                "총상호작용출처": "Instagram API",
                "총시청시간(초)": full["총시청시간(초)"],
                "평균시청시간(초)": full["평균시청시간(초)"],
                **extra,
                "마지막수집시각": _iso(min(now, published + timedelta(days=tracked, hours=1))),
                "게시물URL": "",
            }
        )
        for elapsed in range(0, tracked + 1):
            ratio = (1 - math.exp(-(elapsed + 0.5) / tau)) / final_ratio
            snap = _scale(latest, ratio)
            history.append(
                {
                    "media_id": media_id,
                    "콘텐츠명": name,
                    "게시일": published.strftime("%Y-%m-%d %H:%M"),
                    "수집시각": _iso(published + timedelta(days=elapsed, hours=1)),
                    "게시후경과일": elapsed,
                    "게시물형식": fmt,
                    **tags,
                    **snap,
                    "총상호작용출처": "Instagram API",
                    "총시청시간(초)": "",
                    "평균시청시간(초)": full["평균시청시간(초)"],
                    "스킵률(%)": extra["스킵률(%)"],
                    "팔로우": extra["팔로우"],
                    "프로필방문": extra["프로필방문"],
                    "게시물URL": "",
                }
            )
        post_days[published.date()] = post_days.get(published.date(), 0) + full["도달"]

    return {
        "dashboard_dataset": posts,
        "dashboard_history_dataset": history,
        "account_insight_snapshots": _account_rows(rng, today, post_days),
        "content_tags": tag_rows,
    }


def _account_rows(rng: random.Random, today: date, post_days: dict[date, float]) -> list[dict]:
    rows = []
    followers = 2400
    for offset in range(ACCOUNT_DAYS, -1, -1):
        day = today - timedelta(days=offset)
        weekend = 1.2 if day.weekday() >= 5 else 1.0
        boost = sum(
            reach * 0.35 * math.exp(-(day - posted).days / 1.5)
            for posted, reach in post_days.items()
            if 0 <= (day - posted).days <= 6
        )
        reach = round(rng.uniform(180, 320) * weekend + boost)
        views = round(reach * rng.uniform(1.2, 1.5))
        follows = rng.randint(0, 5) + round(boost / 120)
        unfollows = rng.randint(0, 3)
        followers += follows - unfollows
        collected = datetime.combine(day, time(9, 10), KST)
        # 실제 API처럼 첫 값은 수집 시각 기준 태평양 '어제' 자정에 끝나는 하루다.
        day_end = datetime.combine(day - timedelta(days=2), time(8), UTC)
        rows.append(
            {
                "collected_at": _iso(collected),
                "followers_count": followers,
                "follows_count": 312,
                "account_reach": reach,
                "account_day_end": _iso(day_end),
                "account_views": views,
                "account_saves": round(views * rng.uniform(0.01, 0.03)),
                "account_shares": round(views * rng.uniform(0.004, 0.012)),
                "account_engaged": round(reach * rng.uniform(0.03, 0.06)),
                "account_profile_views": round(reach * rng.uniform(0.02, 0.04)),
                "account_follows": follows,
                "account_unfollows": unfollows,
            }
        )
    return rows
