#!/usr/bin/env python3
"""거시경제 주간 보고 v2 — 한 주치 뉴스 헤드라인을 뉴스·전망 scanner 입력 파일로.

데이터 플랫폼이 3시간마다 누적한 RSS 헤드라인(`/api/news/headlines`, 내부망 전용)을
받아, 거시 관련 키워드로 거른 뒤 마크다운 표로 쓴다. scanner 는 WebFetch 만 쓰는데
WebFetch 로는 연합뉴스에 접속할 수 없고 내부망 API 도 부를 수 없어서, 오케스트레이터가
Bash 로 이 스크립트를 먼저 돌린다.

데이터 플랫폼이 SAVE 앱 기사도 모으면(`/api/news/articles`·`/api/news/reports`, fdp v0.26+)
같은 파일에 더한다 — SAVE PICK(편집자가 고른 기사)은 전부, 로이터 AI 번역은 거시 키워드로
거르고, SAVE 리포트(오선 브리핑 PDF)는 날짜별로 **일간 보고** 본문을 넣는다. 일간 보고는
NAS 루틴이 브리핑마다 쓰는 `AI 리포트/일간/{날짜} 거시경제 일간 보고.md` 로, 브리핑을
흐름·숫자·지표로 소화한 것이다. 그날 일간 보고가 없으면 예전처럼 "오늘의 소식" 기사 제목만.
fdp 에 리포트가 없으면(옛 fdp) 건너뛴다.

연합뉴스 RSS·SAVE 기사는 개인 용도 자료다 — 이 파일은 공개 게시하지 않는다.

사용:
    fetch_headlines.py --since YYYY-MM-DD --out <데이터/날짜/뉴스헤드라인.md> [--daily-dir <AI 리포트/일간>]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

# 연합뉴스 경제는 하루 약 300건이라 거시 관련만 남긴다. CNBC·연준은 양이 적어 전부 둔다.
KEYWORDS = [
    "금리", "연준", "Fed", "FOMC", "파월", "물가", "CPI", "PCE", "인플레", "고용", "실업",
    "환율", "원/달러", "원·달러", "달러", "국채", "채권", "관세", "무역", "수출", "수입",
    "유가", "원유", "OPEC", "반도체", "AI", "엔비디아", "중국", "일본", "유럽", "ECB", "BOJ",
    "한은", "한국은행", "기준금리", "성장률", "GDP", "경기", "침체", "재정", "부채", "예산",
    "전쟁", "분쟁", "제재", "이란", "러시아", "우크라이나", "이스라엘", "호르무즈", "홍해",
    "트럼프", "백악관", "의회", "셧다운", "코스피", "증시", "나스닥", "S&P", "다우", "금값",
    "금 가격", "비트코인", "신용", "은행", "부도", "사모", "IMF", "OECD", "외환",
]
FULL_SOURCES = {"CNBC", "Fed"}


def fetch(base: str, since: str) -> list[list]:
    qs = urllib.parse.urlencode({"since": since, "limit": 5000})
    req = urllib.request.Request(
        f"{base}/api/news/headlines?{qs}",
        headers={"User-Agent": "macro-report-headlines/2.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["data"]


def relevant(source: str, title: str) -> bool:
    return source in FULL_SOURCES or any(k.lower() in title.lower() for k in KEYWORDS)


def get_json(base: str, path: str, **query):
    qs = urllib.parse.urlencode(query)
    req = urllib.request.Request(
        f"{base}{path}" + (f"?{qs}" if qs else ""),
        headers={"User-Agent": "macro-report-headlines/2.2", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def save_articles(base: str, since: str) -> list[dict]:
    """SAVE 기사 목록 (본문 제외). 플랫폼에 없으면 빈 목록."""
    try:
        body = get_json(base, "/api/news/articles", since=since, body="false", limit=2000)
    except Exception:  # noqa: BLE001 — 옛 fdp 거나 SAVE 수집이 없음
        return []
    return [dict(zip(body["columns"], r, strict=False)) for r in body["data"]]


def save_report_titles(base: str, since: str) -> list[tuple[str, list[str]]]:
    """기간 안 SAVE 리포트의 (날짜, "오늘의 소식" 기사 제목들). 없으면 빈 목록."""
    try:
        rows = get_json(base, "/api/news/reports", limit=60)["data"]
    except Exception:  # noqa: BLE001
        return []
    out = []
    for report_date, *_ in rows:
        if report_date < since:
            continue
        try:
            text = get_json(base, f"/api/news/reports/{report_date}").get("text") or ""
        except Exception:  # noqa: BLE001
            continue
        titles = [t for t in (ln[4:].strip() for ln in text.splitlines() if ln.startswith("### "))
                  if not NOT_NEWS.search(t)]
        out.append((report_date, titles))
    return sorted(out)


# 브리핑의 기사 아닌 절 — 「주요 일정」 은 PDF 템플릿이 7월에 멈춰 있어 틀린 날짜다(2026-12 확인)
NOT_NEWS = re.compile(r"주요 일정|^암호화폐 주요 소식|^개별 기업$")


def daily_report(daily_dir: Path | None, report_date: str) -> str | None:
    """그날 일간 보고 본문 — 앞머리·제목·안내 상자를 빼고 제목 단계를 두 칸 내린다. 없으면 None."""
    if daily_dir is None:
        return None
    path = daily_dir / f"{report_date} 거시경제 일간 보고.md"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("\n---", 1)[-1].split("\n", 1)[-1]
    body, skipping = [], False
    for ln in text.splitlines():
        if ln.startswith("# "):
            continue
        if ln.startswith("> [!"):
            skipping = True  # 「이 문서는 무엇인가」 상자
            continue
        if skipping and ln.startswith(">"):
            continue
        skipping = False
        body.append("##" + ln if ln.startswith("#") else ln)
    return "\n".join(body).strip() or None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", required=True, help="이 날짜(UTC) 이후 발행분 — 보통 지난 판단일")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--daily-dir", type=Path, default=None,
                    help="일간 보고 폴더. 기본: --out 기준 ../../../일간 (AI 리포트/분석/데이터/{날짜}/ → AI 리포트/일간)")
    ap.add_argument("--api-base", default=os.getenv("FDP_API_BASE") or "http://localhost:8000",
                    help="기본 FDP_API_BASE → localhost. 내부망 주소여야 한다 (공개 주소는 403)")
    args = ap.parse_args()

    try:
        rows = fetch(args.api_base, args.since)
    except Exception as e:  # noqa: BLE001
        print(f"헤드라인 조회 실패 ({args.api_base}): {e}", file=sys.stderr)
        return 1

    kept = [r for r in rows if relevant(r[1], r[3])]
    by_source: dict[str, int] = {}
    for r in kept:
        by_source[r[1]] = by_source.get(r[1], 0) + 1

    lines = [
        f"# 뉴스 헤드라인 ({args.since} 이후)", "",
        "> fetch_headlines.py 생성. 내부 입력 전용 — 공개 게시 금지 (연합뉴스 RSS·SAVE 기사는 개인 용도만).",
        f"> 전체 {len(rows)}건 중 거시 관련 {len(kept)}건: "
        + ", ".join(f"{k} {v}" for k, v in sorted(by_source.items())), "",
        "| 시각(UTC) | 출처 | 제목 | 링크 |", "|---|---|---|---|",
    ]
    for published, source, _feed, title, link in kept:
        title = title.replace("|", "／")
        lines.append(f"| {published} | {source} | {title} | {link} |")
    arts = save_articles(args.api_base, args.since)
    picks = [a for a in arts if a["source"] == "SAVE PICK"]
    reuters = [a for a in arts if a["source"] != "SAVE PICK" and relevant(a["source"], a["title"])]
    if arts:
        lines += [
            "", f"## SAVE 기사 — SAVE PICK {len(picks)}건 전부 · 로이터 번역 {len(reuters)}건(거시 관련만, 전체 "
            f"{len(arts) - len(picks)}건)", "",
            "> SAVE 앱(세이브티커) 기사를 데이터 플랫폼이 수집한 것. 기사 주소가 없어 링크 대신 관련 티커를 둔다.",
            "> SAVE PICK 은 편집자가 중요하다고 고른 기사다.", "",
            "| 시각(UTC) | 출처 | 분류 | 제목 | 티커 |", "|---|---|---|---|---|",
        ]
        for a in sorted(picks + reuters, key=lambda a: a["published_at"]):
            title = a["title"].replace("|", "／")
            lines.append(f"| {a['published_at'][:16]} | {a['source']} | {a.get('category') or ''} | "
                         f"{title} | {a.get('tickers') or ''} |")
    reports = save_report_titles(args.api_base, args.since)
    daily_dir = args.daily_dir or args.out.resolve().parents[3] / "일간"
    dailies = {d: daily_report(daily_dir if daily_dir.is_dir() else None, d) for d, _ in reports}
    n_daily = sum(1 for v in dailies.values() if v)
    if reports:
        lines += [
            "", f"## SAVE 리포트 — 오선 브리핑 {len(reports)}부 (일간 보고 {n_daily}부 · 제목만 {len(reports) - n_daily}부)", "",
            "> 오선(SAVE 앱 운영사)이 평일마다 흩어진 기사를 골라 정리한 브리핑 PDF. 일간 보고가 있는 날은 그 본문"
            "(브리핑을 흐름·숫자·경제지표로 다시 묶은 것, 숫자는 전날 미국장 마감 기준)을, 없는 날은 기사 제목만 둔다.",
            "> 출처 표기는 `오선 브리핑 {날짜}`.",
        ]
        for report_date, titles in reports:
            body = dailies[report_date]
            lines += ["", f"### {report_date}" + (" 일간 보고" if body else " (제목만)"), ""]
            lines.append(body if body else (" · ".join(titles) if titles else "(제목 없음 — 브리핑 본문 추출 실패)"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"저장 완료: {args.out} (RSS {len(kept)}/{len(rows)}건 · SAVE {len(picks) + len(reuters)}/{len(arts)}건"
          f" · 리포트 {len(reports)}부, 일간 보고 {n_daily}부)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
