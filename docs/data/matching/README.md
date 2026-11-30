# 직무 · 역량 · 스킬 · 강좌 매칭 데이터

추천에 필요한 매칭 파일만 모아 둔 폴더입니다.

| 파일 | 내용 | 연결 키 |
|---|---|---|
| `dept_job_competency_skill.csv` | 학과 → 직무 → 표준역량(순위) → 스킬 | job_id, comp_code, skill_id |
| `kmooc_course_competency_basic.csv` | K-MOOC 강좌 역량 태그 | course_id, comp_code |
| `kmooc_course_skill.csv` | K-MOOC 강좌 스킬 태그 | course_id, skill_id |
| `course_competency_basic.csv` | 교내 강좌 196개(전공·교양·로드맵 내 타학과) 역량 태그 | course_code, comp_code |
| `course_skill.csv` | 교내 강좌 스킬 태그 | course_code, skill_id |
| `course_dept_matching.csv` | 교내 강좌 ↔ 학과 매칭. basis: 소속(개설 학과) / 공통 인정(courses.csv rec_ 표시) / 트랙(학과 트랙 이수 과목) / 로드맵(학과 교육과정 로드맵), tracks: 근거 트랙 | course_code, dept |

- K-MOOC `course_id`는 `../kmooc_courses.csv`, 교내 강좌 `course_code`는 `../courses.csv`와 연결됩니다.
- 교내 강좌 태그는 `courses.csv`의 과목 해설과 수업계획서(개요·목표·주차계획)를 근거로 했고, 해설이 없는 과목은 과목명으로 판단했습니다.
- 역량 코드 A01~X01은 채용공고 기반 표준역량, Z01~Z04는 전공기초 역량(프로그래밍 기초, 자료구조·알고리즘, 컴퓨터 시스템 기초, 수학·통계 기초)입니다.
- 역량-스킬 계층은 직무 파일에만 있고, 강좌는 역량과 스킬을 각각 태그합니다. 추천할 때 직무 파일의 역량-스킬 짝에 맞춰 강좌 태그를 결합합니다.
- 같은 스킬이 한 직무의 여러 역량에 걸려 있으므로, 스킬 가산점은 강좌의 역량 태그와 겹치는 역량에서만 주고, 겹치지 않으면 강좌당 한 번만 줍니다.
- 같은 과목이 학과별 코드로 따로 열리는 경우(예: 자료구조 LH·LC·LB·LA)가 있으므로, 추천 화면에서는 `../courses.csv`의 `equivalent_codes`로 묶어 한 번만 보여주는 것이 좋습니다.
