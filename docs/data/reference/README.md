# Reference data

참고용 파일입니다. 사이트 추천 로직에서는 읽지 않습니다.

## `job_posting_search_counts.csv` — 직무별 검색·판독한 채용공고 수

직무별 요구 역량을 다시 추출할 때(2026-12) 채용공고를 몇 건 찾고, 몇 건을 보고, 몇 건을 썼는지 기록한 표입니다.

- 출처: Hugging Face `korean-it-recruit-dataset` 중 원티드·사람인 공고 (잡코리아는 원문에 업무 내용이 거의 없어 제외)
- 방법: 직무마다 후보를 최대 40건 모으고, LLM이 후보를 하나씩 읽어 그 직무가 맞는 공고만 골라 최대 20건을 끝까지 읽고 역량을 뽑았습니다.

| 열 | 뜻 |
|---|---|
| `candidates` | 준비한 후보 공고 수 (최대 40) |
| `candidates_fulltext` | 후보 중 본문 검색으로 찾은 공고 수. 제목 검색 후보가 40건이 안 되는 직무만 공고 본문 전체에서 직무 관련 표현을 찾아 보충 |
| `postings_screened` | LLM이 열어 직무가 맞는지 판단한 공고 수 |
| `postings_used` | 직무에 맞아 역량 추출에 쓴 공고 수 (최대 20) |
| `used_from_fulltext` | 쓴 공고 중 본문 검색으로 찾은 공고 수 |
| `note` | 20건 미만, 본문 검색 의존, 10건 미만(참고용) 등 |

## `job_competency_evidence.csv` — 직무별 역량 근거

`matching/dept_job_competency_skill.csv`의 직무-역량마다 읽은 공고 수(`n_read`), 그 역량이 나온 공고 비율(`share`), 필수 요건으로 나온 비율(`required_share`), 출처(`공고 판독` / `전공기초 규칙`), 공고 원문 발췌(`evidence`, 최대 3개)입니다.

## `posting_reading_raw.csv` — 공고별 판독 원자료

LLM이 공고 한 건씩 읽어 뽑은 역량 목록입니다. `pid`는 Hugging Face 데이터셋(중복 제거본)의 행 번호, `code`는 역량 코드(사전에 없으면 `NEW`와 `new_name`), `kind`는 필수/우대, `evidence`는 원문 발췌, `skills`는 그 역량과 함께 적힌 스킬입니다. 신규 이름은 병합 후 `matching/competencies.csv`의 신규 코드로 묶었습니다.

## `course_competency_evidence.csv` — 강좌 역량 태그 근거

교내(`source` = 교내, `id` = course_code)와 K-MOOC(`source` = K-MOOC, `id` = course_id) 강좌의 역량 태그마다 강좌 안에서의 순서(`rank`, 1이 가장 중심), 판단 근거(`basis`: syllabus / description / intro / name_only), 강좌 텍스트에서 가져온 근거 문장(`evidence`)입니다.

## `course_skill_evidence.csv` — 강좌 스킬 태그 근거

교내·K-MOOC 강좌의 스킬 태그마다 강좌 텍스트(또는 과목명)에서 가져온 근거 문장(`evidence`)입니다.

## `compare_old_new.csv` — 이전 역량 순위와 비교

직무별로 읽은 공고 수, 남은 역량 수, 새 상위 6개(`new_top`)와 이전 상위 6개(`old_top`), 이전 상위 10개와 겹치는 수(`overlap_top10`)입니다.

## 주의

`postings_used`가 10건 미만인 직무(트렌드 분석가, 악성코드 분석, 빅데이터 서비스 디자이너, 인터랙션 디자이너)는 역량 순위를 참고용으로만 봐야 합니다.
