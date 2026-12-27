# macro-report

거시경제 주간 보고 자동화 플러그인 (v2)

## 개요

한 주치 세계 뉴스와 시장 데이터로 **1·3·6개월 뒤를 예측**하고, 예측을 **채점 가능한 원장**으로 남긴 뒤, 사람이 읽을 **쉬운말 주간 보고** 한 개를 만듭니다.

- 예측 대상: 업종·지역 ETF 20개의 S&P 500 대비 확률, 비중안(자산군 + ETF), 거시 변수 11개 방향
- 채점: 매주 만기가 된 예측을 financial-data-platform 의 실제값으로 채점 (Brier 점수, 60/40 대비 초과수익, 방향 적중)
- 개별 종목 추천은 하지 않습니다 (v1 백테스트에서 S&P 500 대비 승률 약 50%)

## 아키텍처

```
[1부] /macro-report:collect
  ├── scripts/fetch_headlines.py   — 누적된 RSS 헤드라인 → 거시 관련 필터 (내부망 API)
  └── macro-scanner (Sonnet) × 5   — liquidity · regime · sector · insider · outlook
        → 분석/데이터/{날짜}/{type}.md

[2부] /macro-report:weekly
  └── macro-writer (inherit — 세션 모델) × 1
        ├── 판단.md (예측 원장 ```json)
        ├── scripts/weekly_score.py validate / score → 채점.md (성적표 + 차트 3개)
        └── {날짜} 거시경제 주간 보고.md
```

## 커맨드

| 커맨드 | 용도 | 사용법 |
|--------|------|--------|
| `collect` | 1부: 헤드라인 + 데이터 파일 5종 | `/macro-report:collect [YYYY-MM-DD] [--no-api] [--api-base=URL]` |
| `weekly` | 2부: 판단 + 채점 + 주간 보고 | `/macro-report:weekly [YYYY-MM-DD] [--api-base=URL]` |

## 에이전트

| 에이전트 | 모델 | 역할 |
|----------|------|------|
| `macro-scanner` | Sonnet | 데이터 수집 (판단 없음), 유형별 데이터 파일 |
| `macro-writer` | inherit (세션 모델) | 판단 파일 → 검증·채점 → 주간 보고 |

## 스크립트 (표준 라이브러리만)

| 스크립트 | 용도 |
|---|---|
| `scripts/fetch_headlines.py` | `/api/news/headlines` + SAVE `/api/news/articles`·`/api/news/reports` (내부망 전용) → 거시 키워드 필터 + 오선 브리핑 날짜별 일간 보고 본문(`AI 리포트/일간/`, 없으면 제목) → `데이터/{날짜}/뉴스헤드라인.md` |
| `scripts/weekly_score.py validate <판단.md>` | 판단 파일 스키마 검증 |
| `scripts/weekly_score.py score --data-root <데이터> --date <날짜>` | 모든 판단 파일의 만기 예측 채점 + 차트 → `채점.md` |

## 환경 / 의존

| 항목 | 용도 |
|---|---|
| `OBSIDIAN_VAULT` | Vault 루트. 출력: `$OBSIDIAN_VAULT/02_Areas/생활/재정관리/투자전략/투자 계획/AI 리포트/분석/` |
| financial-data-platform ≥ v0.6.0 | 가격·FRED·FedWatch(`/api/fed-expectations/*`)·뉴스 헤드라인(`/api/news/headlines`, 내부망 전용). 기간 수익률·상관계수(`/api/analysis/returns`·`correlations`)는 fdp #157 이후 |
| `FDP_API_BASE` | 데이터 플랫폼 주소 (선택). 미설정 시 `http://localhost:8000`(응답하면) → `https://findata.xhhan.com` — stock-analysis 와 같은 규칙. scanner(WebFetch)는 localhost 를 못 불러 내부 주소일 때 공개 주소를 쓰고, 헤드라인은 내부망 전용이라 공개 주소면 403 |
| `FDP_API_KEY` / `FDP_REPORTER_API_KEY` | (선택) scanner 데이터 갭을 `POST /api/meta/data-gaps` 로 전송 (앞의 것 우선) |
| `--no-api` / `MACRO_SKIP_API=1` | scanner 를 WebSearch-only 로 |

## 출력 파일

| 파일 | 대상 |
|---|---|
| `분석/데이터/{날짜}/{liquidity,regime,sector,insider,outlook}.md` | LLM 입력 (영구 보관, 게시 안 함) |
| `분석/데이터/{날짜}/뉴스헤드라인.md` | LLM 입력 — 연합뉴스 RSS·SAVE 기사·Finnhub 뉴스는 개인 용도만, **게시 금지** |
| `분석/데이터/{날짜}/판단.md` | 예측 원장 — 게시 후 수정 금지 |
| `분석/데이터/{날짜}/채점.md` | 성적표 + 차트 |
| `분석/{날짜} 거시경제 주간 보고.md` | 사람이 읽는 유일한 문서 (게시 여부는 실행 루틴이 정함) |

## Version History

- **2.5.0** (2026-12-27): 뉴스 헤드라인 파일에 종목 뉴스(fdp `/api/news/company`, Finnhub — 거시·업종 낱말이 있는 사실 기사만, 비슷한 제목은 접고 하루 최대 25건)와 SEC 공시(`/api/filings` — 실적·인수·파산·상장폐지·손상차손 항목) 추가. SAVE 기사가 없는 주에도 미국 쪽 사건 재료가 남는다. fdp 에 없으면 건너뛴다. Finnhub 는 개인 용도만이라 공개 게시물에 싣지 않는다.
- **2.4.0** (2026-12-20): 뉴스 헤드라인 파일의 SAVE 리포트 절이 오선 브리핑의 기사 제목 대신 그날 **일간 보고** 본문(`AI 리포트/일간/{날짜} 거시경제 일간 보고.md` — 브리핑을 흐름·시장 숫자·경제지표로 다시 묶은 것)을 넣는다. 일간 보고가 없는 날은 기사 제목만(7월에 멈춘 「주요 일정」 절 제목 등 기사 아닌 절은 뺌). 폴더는 `--daily-dir`, 기본은 `--out` 기준 `AI 리포트/일간`.
- **2.3.0** (2026-11-16): 차트 ① ETF 전망을 Mermaid 가로 막대로 바꾸고(높이를 항목 수에 맞춰 종목명이 숨지 않게), 차트 ③ 시장 점수 흐름(Mermaid 선, 40점 경계선)을 더했다. 기존 Plotly 막대는 축이 ±50 이라 막대가 거의 안 보였다. 차트 ② 주별 비중 변화는 누적 면적을 누적 막대(배경 투명, 칸마다 비중 숫자)로 바꾸고, 제목의 "최근 12주" 를 실제 주 수로 고쳤다.
- **2.2.0** (2026-10-16): 뉴스 헤드라인 파일에 SAVE 앱 기사 추가 — fdp `/api/news/articles`(SAVE PICK 전부·로이터 번역 거시 관련)·`/api/news/reports`(날짜별 "오늘의 소식" 제목), fdp 에 없으면 건너뜀. "SAVE 쓰지 않음" 문구 철회(사용자 결정). 보고서 공개 게시를 전제하지 않고 게시 여부는 실행 루틴이 정한다.
- **2.1.1** (2026-10-06): 공매도 잔고·일별 공매도 비율은 fdp `/api/short/{ticker}` (fdp #161) — scanner 경로 표·insider 템플릿.
- **2.1.0** (2026-10-06): fdp 에 있는 데이터를 웹으로 찾지 않게 — scanner 에 자주 놓치던 항목의 fdp 경로 표(FOMC·지표 발표일·GDPNow·FedWatch·마진 부채·기간 수익률/YTD·상관계수·워치리스트 내부자)를 두고, 수익률·상관은 계산 API(`/api/analysis/returns`·`correlations`, fdp #157)로만 구한다. insider 도 B 모드(워치리스트는 fdp, 시장 전체 상위 15 는 웹). 질문 템플릿 5종에 `fdp:` 출처 힌트. FRED 19→40종 등 낡은 수치 정정.
- **2.0.4** (2026-09-30): 데이터 플랫폼 주소 규칙을 하나로 — collect·헤드라인·채점·갭 전송 모두 `--api-base` → `FDP_API_BASE` → localhost(응답하면) → 공개 주소. `FDP_INTERNAL_BASE` 제거. 갭 전송이 NAS 에서 localhost 로 간다. scanner 만 WebFetch 제약으로 내부 주소일 때 공개 주소.
- **2.0.3** (2026-09-30): collect 의 데이터 갭 전송에 `X-Client: macro-report` 헤더 — fdp 사용량 집계(`/api/meta/usage`)에 `curl` 대신 이름으로 남는다.
- **2.0.2** (2026-09-30): 데이터 플랫폼 공개 주소 기본값을 `stock.xhhan.com` → `findata.xhhan.com` 으로 이전 (fdp ADR 0004, claude-bridge #14). 대상: collect `--api-base`, scanner `api_base_url`, `weekly_score.py` 대체 주소.
- **2.0.0** (2026-09-28): 전면 개편 — 과거 데이터 요약 + 종목 추천(v1)을 **뉴스 기반 1·3·6개월 예측 + 채점**으로 교체. 개별 보고서 5종·종합·쉬운말 6종 → 데이터 파일 5종 + 판단 파일 + 주간 보고 1개. 애널리스트 목표가 보고서 제거, 뉴스·전망(`outlook`) 신설. 판단 파일 JSON 을 예측 원장으로 쓰고 `weekly_score.py` 가 매주 채점. 커맨드 `generate`/`report`/`synthesize`/`plain`/`backtest` 를 `collect`/`weekly` 로 교체 (v1 은 태그 `macro-report-v1.7.0`). 데이터 갭 전송 키에 `FDP_REPORTER_API_KEY` 대체 추가. 첫 실행(2026-09-28) 에이전트 토큰 547만 — v1(09-21) 2,102만 대비 약 74% 감소.
- **1.7.0** (2026-09-20): `OBSIDIAN_VAULT` 환경변수 지원.
- **1.6.0** (2026-07-27): 쉬운말 버전(평이판) 생성 기능 추가.
- **1.5.1** (2026-04-27): data_gaps POST 의 Windows cp949 결함 수정 ([#5](https://github.com/elhaz/claude-plugin/issues/5)).
- **1.5.0** (2026-04-27): data_gaps 짝꿍 활성화.
- **1.4.0** (2026-04-26): financial-data-platform capabilities 우선 경로 시범 도입.
- **1.3.0** (2026-04-25): 토큰 최적화 — 파일 기반 핸드오프, 경로 참조, 요약 우선 읽기.
- **1.0.0** (2026-03-29): 초기 릴리즈.
