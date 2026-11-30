# 채용공고 데이터

`korean_it_recruit_dedup.parquet`: 한국 IT 채용공고 39,571건 (34.8 MB)

- 출처: Hugging Face [young-cc/korean-it-recruit-dataset](https://huggingface.co/datasets/young-cc/korean-it-recruit-dataset)
- 원본 201,740행에서 같은 공고(`source` + `job_id`)를 하나만 남기고, zstd로 압축
- 다시 만들기: `python data/build_recruit_dataset.py`

```python
import pandas as pd
df = pd.read_parquet("data/korean_it_recruit_dedup.parquet")
```

## 출처별 공고 수

| source | 공고 수 |
|---|---|
| saramin | 25,950 |
| jobkorea | 9,842 |
| wanted | 3,779 |

## 열

| 열 | 내용 |
|---|---|
| source, job_id | 출처 사이트, 공고 ID |
| company, title, location, experience_level | 회사, 제목, 지역, 경력 (**saramin은 전부 비어 있음**) |
| raw_text | 공고 원문 |
| final_techs | IT 기술 스택 (이름 통일됨) |
| hard_skills | 직무 역량·기술 (공고 표현 그대로) |
| soft_skills | 태도·대인 역량 |
| preferences | 우대사항 |
| culture_keywords | 복지·근무형태·문화 |
| urgency_score, urgency_reason | 채용 시급성 1~5점과 이유 |

## 주의

- jobkorea는 스킬 관련 열(`final_techs`, `hard_skills`, `preferences` 등)의 약 60%가 비어 있음
- saramin에는 영업 등 비IT 공고도 일부 섞여 있음
- 서비스디자인 직무(UX/UI, 기획, PM)는 수백 건 수준으로 적음

# 학과·직무·표준역량·스킬 연결

`학과_직무_역량_스킬_코드포함.csv`: 3,445행, 한 행 = 학과 > 직무 > 표준역량 안의 스킬 하나

| 열 | 내용 |
|---|---|
| dept | 학과 (학과가 둘인 직무는 학과별로 행을 나눔) |
| job_id, job_name | 직무 코드(J001~J066)와 이름 |
| comp_rank | 그 직무 안에서 표준역량의 순위 (공고에서 많이 요구될수록 1에 가까움). 자기평가 질문 역량을 고를 때 사용 |
| comp_code, comp_category, comp_name | 표준역량 코드(A01, D01 …), 대분류, 이름 |
| skill_id, skill_name | 스킬 코드(S001~)와 이름. 비어 있으면 근거 있는 스킬이 없는 역량 |

- 직무별 표준역량: 사람인·원티드 공고의 주요업무·자격요건·우대사항 문장을 표준역량으로 분류해 요구 비율이 높은 순으로 선정
- 역량 안의 스킬: 그 역량으로 분류된 공고 문장 안에 직접 나온 스킬만 연결
- 공고가 부족한 7개 직무(서비스 디자이너 등)는 직무 설명을 근거로 역량을 지정
- 다른 데이터(강좌 등)와는 이름이 아니라 `comp_code`, `skill_id`로 연결

`학과_직무_역량_스킬_코드없음.csv`: 위 파일에서 코드 열(job_id, comp_code, skill_id)을 뺀 보기용 버전 (dept, job_name, comp_category, comp_name, skill_name). 다른 데이터와 연결할 때는 코드포함 버전을 사용
