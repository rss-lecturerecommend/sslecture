# 직무 · 역량 · 스킬 · 강좌 매칭 데이터

추천에 필요한 매칭 파일만 모아 둔 폴더입니다.

| 파일 | 내용 | 연결 키 |
|---|---|---|
| `dept_job_competency_skill.csv` | 학과 → 직무 → 표준역량(순위) → 스킬 | job_id, comp_code, skill_id |
| `competencies.csv` | 표준역량 사전 140개 (코드·분야·이름·정의·NCS 대응) | comp_code |
| `kmooc_course_competency_basic.csv` | K-MOOC 강좌 역량 태그 | course_id, comp_code |
| `kmooc_course_skill.csv` | K-MOOC 강좌 스킬 태그 | course_id, skill_id |
| `course_competency_basic.csv` | 교내 강좌 196개(전공·교양·로드맵 내 타학과) 역량 태그 | course_code, comp_code |
| `course_skill.csv` | 교내 강좌 스킬 태그 | course_code, skill_id |
| `course_dept_matching.csv` | 교내 강좌 ↔ 학과 매핑. basis: 트랙(과목이 속한 트랙의 학과) → 개설 학과(트랙에 없는 과목) → 로드맵(교양) 순 | course_code, dept, track_id |
| `dept_course_competency.csv` | 학과 → 강좌 → 역량 (course_dept_matching × course_competency_basic) | dept, course_code, comp_code |
| `dept_course_skill.csv` | 학과 → 강좌 → 스킬 (course_dept_matching × course_skill) | dept, course_code, skill_id |

- K-MOOC `course_id`는 `../kmooc_courses.csv`, 교내 강좌 `course_code`는 `../courses.csv`와 연결됩니다.
- 강좌 역량 태그(2026-12 재태깅): 직무 역량 재추출에 맞춰 교내 196개·K-MOOC 276개 강좌 전체를 새 역량 사전(140개)으로 다시 태그했습니다. LLM이 강좌마다 교내는 과목 해설·수업계획서(개요·목표·주차계획), K-MOOC는 소개·목표·주차계획을 읽고, 그 강좌가 주로 **가르치는** 역량만 1~4개 붙였습니다(쓰기만 하는 기술은 제외). 전공기초 Z01~Z04는 그 기초 자체가 주 학습내용인 과목(프로그래밍 언어, 자료구조·알고리즘·이산수학, 운영체제·컴퓨터구조·네트워크, 수학·통계)에만 붙였습니다. 텍스트가 없는 과목은 과목명으로 최대 2개만 붙였고, 맞는 역량이 없는 교양·특강은 태그 없이 두었습니다. 근거 문장은 `../reference/course_competency_evidence.csv`에 있습니다.
- 교내 강좌 태그는 `courses.csv`의 과목 해설과 수업계획서(개요·목표·주차계획)를 근거로 했고, 해설이 없는 과목은 과목명으로 판단했습니다.
- 역량 코드 A01~X02는 채용공고 기반 표준역량, Z01~Z04는 전공기초 역량(프로그래밍 기초, 자료구조·알고리즘, 컴퓨터 시스템 기초, 수학·통계 기초)입니다.
- 직무 역량(2026-12 갱신): 직무마다 원티드·사람인 공고를 최대 20건 LLM이 끝까지 읽고 역량을 뽑았습니다. 읽은 공고의 15% 이상(최소 2건)에서 나온 역량만 남기고 비율 순으로 상위 10개를 순위로 매겼습니다. 기존 사전에 없는 역량은 신규 코드(`competencies.csv`의 ncs_match = `신규(공고 원문 판독)`)로 추가했습니다. 역량별 스킬은 공고에서 그 역량과 함께 나온 스킬 중 2건 이상(읽은 공고가 10건 미만이면 1건 이상)을 194개 스킬 목록에 맞춰 최대 8개까지 붙였습니다. Z(전공기초)는 공고에 나온 경우 그대로, 아니면 기존 규칙으로 붙였습니다. 근거는 `../reference/job_competency_evidence.csv` 참고.
- 역량-스킬 계층은 직무 파일에만 있고, 강좌는 역량과 스킬을 각각 태그합니다. 추천할 때 직무 파일의 역량-스킬 짝에 맞춰 강좌 태그를 결합합니다.
- 같은 스킬이 한 직무의 여러 역량에 걸려 있으므로, 스킬 가산점은 강좌의 역량 태그와 겹치는 역량에서만 주고, 겹치지 않으면 강좌당 한 번만 줍니다.
- 교내 강좌 196개 모두 학과에 매핑됩니다. 스킬 태그(`course_skill.csv`, `kmooc_course_skill.csv`, `dept_course_skill.csv`)도 2026-12에 194개 스킬 목록으로 다시 태그했습니다. 강좌 텍스트(또는 과목명)에 이름이 적혀 있고 실제로 배우거나 실습하는 스킬만 붙였고(지나가며 언급·선수과목·참고도서는 제외), 적혀 있지 않은 스킬은 추정하지 않았습니다. 근거는 `../reference/course_skill_evidence.csv`에 있습니다.
