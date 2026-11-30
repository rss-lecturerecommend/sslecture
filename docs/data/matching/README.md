# 직무 · 역량 · 스킬 · 강좌 매칭 데이터

| 파일 | 내용 | 연결 키 |
|---|---|---|
| `dept_job_competency_skill.csv` | 학과 → 직무 → 표준역량(순위) → 스킬 | job_id, comp_code, skill_id |
| `skills_curated.csv` | 스킬 목록 194개 (유형, 합친 표기) | skill_id |
| `kmooc_course_competency_full.csv` | K-MOOC 강좌 역량 태그 + weight(주/부)·evidence(근거)·confidence | course_id, comp_code |
| `kmooc_course_competency_basic.csv` | K-MOOC 강좌 역량 태그 (코드·이름만) | course_id, comp_code |
| `kmooc_course_skill.csv` | K-MOOC 강좌 스킬 태그 | course_id, skill_id |
| `syllabus_course_competency_full.csv` | 교내 강좌(강의계획서) 역량 태그 + weight·evidence·confidence | course_code, comp_code |
| `syllabus_course_competency_basic.csv` | 교내 강좌 역량 태그 (코드·이름만) | course_code, comp_code |
| `syllabus_course_skill.csv` | 교내 강좌 스킬 태그 | course_code, skill_id |

- K-MOOC `course_id`는 `../kmooc_courses.csv`와 연결됩니다.
- 역량 코드 A01~X01은 채용공고 기반 표준역량, Z01~Z04는 전공기초 역량(프로그래밍 기초, 자료구조·알고리즘, 컴퓨터 시스템 기초, 수학·통계 기초)입니다.
- 역량-스킬 계층은 직무 파일에만 있고, 강좌는 역량과 스킬을 각각 태그합니다. 추천 시 직무 파일의 역량-스킬 짝에 맞춰 강좌 태그를 결합합니다.
