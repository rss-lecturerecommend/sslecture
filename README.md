# SSLecture: 직무 맞춤 강좌 추천

성신여대 IT융합대학 4개 학과(AI융합학부, 컴퓨터공학과, 융합보안공학과, 서비스디자인공학과) 학생에게
희망 직무에 맞는 교내 강좌와 K-MOOC 강좌를 **남은 학기별로** 추천하는 웹 서비스입니다.

- 사이트: https://rss-lecturerecommend.github.io/sslecture/

## 폴더 구조

```
docs/        웹 사이트 (GitHub Pages가 이 폴더를 공개)
  index.html
  data/      사이트가 불러오는 CSV
crawler/     데이터 수집·정리 코드
  crawler.py           학교 홈페이지 크롤러
  build_clean_db.py    정규화 DB와 추천용 표(course_features.csv) 생성
  sync_web_data.py     만든 데이터를 docs/data로 복사
  data/                직접 정리한 기준표(학과, 트랙, 직무, 졸업요건 등)
```

## 추천 흐름

1. 학과, 학번 입력 → 다음 학기 학년 자동 계산
2. 이수 과목 선택 (학과 교육과정 전체에서 검색)
3. 희망 직무 선택 (학과 진로 자료 기준)
4. 직무 역량 자기평가 (1~5점)
5. 남은 학기마다 한 페이지씩 강좌 추천
6. 추천 과목을 학기별 시간표로 정리·인쇄

추천 점수: `S = R(역량 보완 점수) × (0.7 + 0.3 × F(학습 적합도)) × 트랙 배수(1.3/1.1) × 스킬 배수(1.1)`

- R = 강좌 태그 중 직무 역량과 겹치는 것의 가중치 합 ÷ 강좌 태그 수만큼의 상위 역량 가중치 합 (0~1). 가중치 = 취약도(5−자기평가)/4 × 직무 역량 순위 가중치.
- R이 0이면 추천하지 않습니다. 적합도·트랙·스킬은 R에 곱해지는 배수라 순서만 조정합니다.

## 데이터

| 파일 (docs/data) | 내용 | 상태 |
|---|---|---|
| course_features.csv | 과목 1개 = 1행, 209과목 | 실제 데이터 |
| department / job / job_dept / job_track / track.csv | 학과, 직무, 트랙과 연결 | 실제 데이터 |
| example_ncs_competency.csv | NCS 역량 | **예시** |
| example_course_competency.csv | 과목별 역량 태그 | **예시** |
| example_job_competency.csv | 직무별 필요 역량 | **예시** |
| example_kmooc_courses.csv | K-MOOC 강좌 | **예시** |

예시 파일은 실제 데이터가 준비되면 **같은 열 구성으로 교체**하면 됩니다. HTML은 수정할 필요 없습니다.
시간표의 요일·시간도 아직 예시이며, 개설강좌(수강편람) 데이터가 들어오면 실제 시간으로 바뀝니다.

## 로컬에서 사이트 확인

`index.html`을 더블클릭하면 브라우저 보안 때문에 CSV를 읽지 못합니다. 아래처럼 실행하세요.

```
cd docs
python -m http.server
```

브라우저에서 http://localhost:8000 접속

## 데이터 다시 만들기

```
cd crawler
python -m venv venv
venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
playwright install chromium

python crawler.py all          # 학교 홈페이지 수집 → out/
python crawler.py export       # 정리본 → final/
python build_clean_db.py       # 정규화 DB·추천용 표 → clean/
python sync_web_data.py        # clean/ → docs/data
```

수집 결과(out/, final/, clean/)는 저장소에 올리지 않습니다(.gitignore). 사이트에 필요한 CSV만 docs/data에 올라갑니다.

## 작업 규칙

- 작업 전 `git pull`, 작업 후 `git add . → git commit -m "내용" → git push`
- 데이터 오류는 `crawler/data/`의 기준표를 고치고 `build_clean_db.py`부터 다시 실행
- 출처: 학과 홈페이지 교육과정·트랙·로드맵, 2025학년도 졸업가이드(2026.1.)
