"""
정규화된 교과 DB 만들기
  입력: final/  (python crawler.py export 결과)
        data/   (직접 정리한 기준표: 학과·전공·트랙·직무·외부 과목·AI융합학부 로드맵·졸업요건)
  출력: clean/  sungshin_clean.db (SQLite, PK/FK 포함), 테이블별 CSV, 엑셀 정리본

원칙
  - 과목은 어디서든 course_code(교과목번호)로만 참조한다. 과목명은 course 테이블에만 둔다.
  - 학과·전공·트랙·직무도 각각 ID(dept_id, major_id, track_id, job_id)로 참조한다.
  - 교육과정 데이터에 번호가 없는 과목(교양·타학과·미확인)은 data/external_courses.csv 에서
    GE/EX/XX로 시작하는 임의 번호를 부여한다(is_official_code=0).

실행: python build_clean_db.py
"""
import re
import sqlite3
from pathlib import Path

import pandas as pd

FINAL, DATA, CLEAN = Path("final"), Path("data"), Path("clean")
issues: list[tuple[str, str, str]] = []          # (대상, 내용, 조치)


# ------------------------------------------------------------------ 공통 도구
def ns(s) -> str:
    """띄어쓰기·구분기호를 무시한 비교용 키"""
    return re.sub(r"[\s∙·•ㆍ*]", "", str(s)).upper()


FIX_PHRASES = [
    ("제품 - 서비스 - 시스템", "제품-서비스-시스템"),
    ("설계 - 개발 - 디자인 - 제공", "설계-개발-디자인-제공"),
    ("설계 - 디자인 - 구현 - 평가", "설계-디자인-구현-평가"),
    ("LG 전자등의", "LG전자 등의"), ("구글등의", "구글 등의"), ("클라우드내", "클라우드 내"),
    ("제품 - 서비스 작동", "제품-서비스 작동"),
    ("아키텍쳐", "아키텍처"), ("프리젠테이션", "프레젠테이션"), ("IT관련", "IT 관련"),
    ("응용소프트웨어", "응용 소프트웨어"), ("시스템소프트웨어", "시스템 소프트웨어"),
    ("사용성평가", "사용성 평가"),
    ("디자이너은", "디자이너는"), ("LG 전자", "LG전자"), ("UX리서치", "UX 리서치"),
    ("세분화 됩니다", "세분화됩니다"), ("유형화 시켜 상품화 하는", "유형화시켜 상품화하는"),
    ("Android/IOS", "Android/iOS"), ("∙", "·"),
]
SPACING_RULES = [                                   # 직무명·역량명 띄어쓰기 통일
    (r"(?<=[가-힣A-Za-z])디자이너", " 디자이너"),       # UX디자이너 → UX 디자이너
    (r"(?<=[가-힣])기획자", " 기획자"),                # 상품기획자 → 상품 기획자
    (r"(?<=[가-힣])전문성", " 전문성"),                # 보안전문성 → 보안 전문성
    (r"(?<=[가-힣])전문가", " 전문가"),
    (r"IoT(?=[가-힣])", "IoT "),                      # IoT연계 → IoT 연계
]


def fix_text(t):
    """자유 서술 텍스트의 띄어쓰기·문장부호 정리"""
    if not isinstance(t, str):
        return t
    t = re.sub(r"\s+", " ", t).strip()
    for a, b in FIX_PHRASES:
        t = t.replace(a, b)
    for a, b in SPACING_RULES:
        t = re.sub(a, b, t)
    t = re.sub(r"\s+:\s*", ": ", t)                  # "개발자 : 설명" → "개발자: 설명"
    t = re.sub(r"\s+([,.)\]])", r"\1", t)          # "개발자 ," → "개발자,"
    t = re.sub(r"([(\[])\s+", r"\1", t)            # "( 서비스" → "(서비스"
    t = re.sub(r"\s*/\s*", "/", t)                 # "조사 / 분석" → "조사/분석"
    t = re.sub(r",(?=[^\s\d])", ", ", t)           # "삼성,LG" → "삼성, LG"
    if t.startswith("- "):                         # "- 항목1 - 항목2" → "항목1; 항목2"
        t = "; ".join(x.strip(" -") for x in re.split(r"\s-\s", t[2:]) if x.strip(" -"))
    return t or None


def read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)   # 빈 칸은 "" (저장 직전에 NULL로)


def to_int(s):
    return pd.to_numeric(s, errors="coerce").astype("Int64")


# ------------------------------------------------------------------ 1. 기준표
dept = read(DATA / "departments.csv")
major = read(DATA / "majors.csv")
ext = read(DATA / "external_courses.csv")
if "source" not in ext.columns:          # 예전 버전 파일이면 출처 칸을 비워 두고 안내
    ext["source"] = ""
    print("  ⚠ data/external_courses.csv가 예전 버전입니다(출처 열 없음). 새 파일로 바꾸면 출처가 채워집니다.")
track_master = read(DATA / "track_master.csv")
job_master = read(DATA / "job_master.csv")
roadmap_meta = read(DATA / "roadmap_meta.csv")

DEPT_ID = {}
for _, r in dept.iterrows():
    for n in [r.dept_name] + (r.former_names or "").split("|"):
        if n:
            DEPT_ID[n] = r.dept_id
PREFIX_DEPT = {p: r.dept_id for _, r in dept.iterrows() for p in (r.code_prefixes or "").split("|") if p}
DEPT_PREFIXES = {r.dept_id: (r.code_prefixes or "").split("|") for _, r in dept.iterrows()}
MAJOR_ID = {a: r.major_id for _, r in major.iterrows() for a in [r.major_name] + (r.aliases or "").split("|") if a}


def track_key(name: str) -> str:
    k = ns(name).replace("/", "").replace("디자이너", "디자인")
    return k if k.endswith("트랙") else k + "트랙"


TRACK_ID = {}
for _, r in track_master.iterrows():
    for n in [r.track_name] + (r.aliases or "").split("|"):
        if n:
            TRACK_ID[(r.dept_id, track_key(n))] = r.track_id

# ------------------------------------------------------------------ 2. 과목(course)
crs = read(FINAL / "courses.csv")
crs["curriculum_year"] = to_int(crs["curriculum_year"])
LATEST = int(crs["curriculum_year"].max())
crs["key"] = crs["course_name"].map(ns)

# 학교 자료 안에서 같은 과목명이 띄어쓰기만 다르게 쓰인 경우 → 띄어 쓴 쪽으로 통일
variants = crs.groupby("key")["course_name"].unique()


def unify_name(name: str) -> str:
    v = variants.get(ns(name))
    if v is None or len(v) == 1:
        return name
    return max(v, key=lambda s: (s.count(" "), s == name))


last = crs.sort_values("curriculum_year").groupby("course_code").last()
span = crs.groupby("course_code")["curriculum_year"].agg(["min", "max"])
course_rows = []
for code, r in last.iterrows():
    first_y, last_y = int(span.loc[code, "min"]), int(span.loc[code, "max"])
    course_rows.append({
        "course_code": code,
        "course_name": unify_name(r.course_name),
        "official_name": r.course_name,
        "dept_id": PREFIX_DEPT.get(code[:2]),
        "course_type": "전공",
        "credit": r.credit,
        "is_official_code": 1,
        "first_year": first_y, "last_year": last_y,
        "status": "운영" if last_y == LATEST else f"미편성({last_y}년까지)",
        "note": None,
        "source": f"학과 홈페이지 교육과정(/crclm/…/view.do), {first_y}~{last_y} 교육과정",
    })
for _, r in ext.iterrows():
    course_rows.append({
        "course_code": r.course_code, "course_name": r.course_name, "official_name": r.course_name,
        "dept_id": r.dept_id, "course_type": r.course_type, "credit": r.credit,
        "is_official_code": int(r.is_official_code), "first_year": None, "last_year": None,
        "status": "교육과정 데이터 외", "note": r.note, "source": r.source,
    })
course = pd.DataFrame(course_rows)
renamed = sum(course["course_name"] != course["official_name"])

# 과목명 → 교과목번호 찾기 (모든 연도의 이름 + 외부 과목)
NAME_INDEX: dict[str, set] = {}
for _, r in crs.iterrows():
    NAME_INDEX.setdefault(r.key, set()).add(r.course_code)
for _, r in ext.iterrows():
    NAME_INDEX.setdefault(ns(r.course_name), set()).add(r.course_code)
NAME_ALIASES = {  # 학과마다 이름이 다른 같은 성격의 과목, 표기 차이
    ns("취업및창업특강"): [ns("취창업특강")], ns("취창업특강"): [ns("취업및창업특강")],
    ns("마이크로콘트롤러응용실습"): [ns("마이크로컨트롤러응용실습")],
}
LAST_YEAR = dict(zip(course.course_code, course.last_year.fillna(0)))
KEYS = sorted(NAME_INDEX, key=len, reverse=True)


def resolve(name: str, prefixes: list[str]) -> str | None:
    k = ns(name)
    cands = set(NAME_INDEX.get(k, set()))
    for a in NAME_ALIASES.get(k, []):
        cands |= NAME_INDEX.get(a, set())
    if not cands:
        return None
    extern = [c for c in cands if c[:2] in ("GE", "SS", "EX", "XX")]
    if extern:                                    # 교양 지정과목 등은 외부 번호 우선
        return sorted(extern)[0]
    for p in prefixes + ["LZ"]:
        m = [c for c in cands if c.startswith(p)]
        if m:
            return max(m, key=lambda c: LAST_YEAR.get(c, 0))
    return max(cands, key=lambda c: LAST_YEAR.get(c, 0))


# ------------------------------------------------------------------ 3. 연도별 교육과정
curriculum_course = pd.DataFrame({
    "curriculum_year": crs["curriculum_year"],
    "course_code": crs["course_code"],
    "dept_id": crs["open_dept"].map(DEPT_ID),
    "major_id": crs["major"].map(MAJOR_ID),
    "grade": to_int(crs["grade"]),
    "semester": crs["semester"],
    "cycle": crs["cycle"],
    "completion_type": crs["completion_type"],
    "credit": to_int(crs["credit"]),
    "course_name_at_year": crs["course_name"],
}).drop_duplicates(["curriculum_year", "course_code"])

cur = read(FINAL / "curriculum.csv")
rec = []
for _, r in cur.iterrows():
    if not r.note or "전공인정" not in r.note:
        continue
    for d in (r.page_dept or "").split(","):
        rec.append({"curriculum_year": int(r.curriculum_year), "course_code": r.course_code,
                    "dept_id": DEPT_ID.get(d.strip()), "major_id": MAJOR_ID.get(r.recognized_for)})
course_recognition = pd.DataFrame(rec).drop_duplicates()

# ------------------------------------------------------------------ 4. 해설·동일과목
desc = read(FINAL / "course_descriptions.csv")
course_description = pd.DataFrame({
    "course_code": desc["course_code"],
    "description": desc["description"].map(fix_text),
    "student_note": desc["student_note"].map(fix_text),
    "has_description": desc["description"].ne("").astype(int),
    "source_year": to_int(desc["curriculum_year"]),
    "source_url": desc["source_url"],
}).drop_duplicates("course_code")

eq = read(FINAL / "course_equivalence.csv")
course_equivalence = eq[["equiv_group", "course_code"]].drop_duplicates()

# ------------------------------------------------------------------ 5. 트랙
trk = read(FINAL / "tracks.csv")
track_rows = []
for _, r in trk.iterrows():
    did = DEPT_ID[r.dept]
    tid = TRACK_ID.get((did, track_key(r.track_name)))
    if not tid:
        issues.append(("track", f"트랙 매칭 실패: {r.dept} {r.track_name}", "data/track_master.csv 별칭 추가"))
        continue
    track_rows.append({"track_id": tid, "dept_id": did,
                       "track_name": track_master.set_index("track_id").loc[tid, "track_name"],
                       "description": fix_text(r.track_desc), "competency": fix_text(r.competency),
                       "careers": fix_text(r.careers), "source_url": r.source_url})
track = pd.DataFrame(track_rows).sort_values("track_id")

tc = read(FINAL / "track_courses.csv")
tc_rows = []
for _, r in tc.iterrows():
    did = DEPT_ID[r.dept]
    tid = TRACK_ID.get((did, track_key(r.track_name)))
    given = r.course_code if r.match_method == "표에 기재" else None
    code = given or resolve(r.course_name, DEPT_PREFIXES[did])
    if not code:
        issues.append(("track_course", f"과목 번호 없음: {r.track_name} / {r.course_name}", "data/external_courses.csv에 추가"))
        continue
    is_ge = code[:2] in ("SS", "GE")
    tc_rows.append({"track_id": tid, "course_code": code,
                    "year_level": to_int(pd.Series([r.year_level])).iloc[0] if r.year_level else None,
                    "semester": f"{r.semester}학기" if r.semester and r.semester.isdigit() else None,
                    "course_role": "교양(창업)" if code.startswith("SS") else ("교양" if is_ge else "전공"),
                    "selection_rule": fix_text(r.selection_rule), "note": fix_text(r.note),
                    "alt_course_code": r.alt_code, "is_discontinued": int(r.discontinued in ("1", "True", "true"))})
track_course = pd.DataFrame(tc_rows).drop_duplicates(["track_id", "course_code"])

# ------------------------------------------------------------------ 6. 로드맵
roadmap = roadmap_meta.copy()
rm_raw = read(FINAL / "roadmap.csv")
rc_rows, seq = [], 0


def parse_cell(text: str, prefixes: list[str], label: str) -> list[dict]:
    """'∙ 파이썬 프로그래밍 ∙ C++ 프로그래밍 *', '(학부공통) IT 개론 파이썬 프 로그래밍 …' 같은
    칸을 과목 단위로 분해 (띄어쓰기 무시, 가장 긴 과목명부터 매칭)"""
    if not text:
        return []
    text = re.sub(r"\(\s*융보\s*\)", "#LB", text)
    text = re.sub(r"\(\s*AI전공\s*\)", "#LH", text)
    out, role = [], "추천"
    for part in re.split(r"\((학부공통|학과전공)\)", text):
        if part in ("학부공통", "학과전공"):
            role = part
            continue
        s, i, residue = re.sub(r"[\s∙·•ㆍ]", "", part).upper(), 0, ""
        while i < len(s):
            if s[i] == "*":
                if out:
                    out[-1]["is_marked"] = 1
                i += 1
                continue
            if s.startswith("#L", i) and out:
                out[-1]["course_code"] = resolve(out[-1]["_name"], [s[i + 1:i + 3]])
                i += 3
                continue
            k = next((k for k in KEYS if s.startswith(k, i)), None)
            if k:
                out.append({"_name": k, "course_code": resolve(k, prefixes), "course_role": role, "is_marked": 0})
                i += len(k)
            else:
                residue += s[i]
                i += 1
        if residue:
            issues.append(("roadmap_course", f"{label}: 과목으로 인식 못한 글자 '{residue}'", "원문 확인"))
    return out


for _, r in rm_raw.iterrows():
    did = DEPT_ID[r.dept]
    tid = TRACK_ID.get((did, track_key(r.track_name)))
    rid = roadmap.loc[roadmap.track_id == tid, "roadmap_id"]
    if rid.empty:
        issues.append(("roadmap", f"로드맵 매칭 실패: {r.dept} {r.track_name}", "data/roadmap_meta.csv 확인"))
        continue
    rid = rid.iloc[0]
    for y in ("y1", "y2", "y3", "y4"):
        for c in parse_cell(r[y], DEPT_PREFIXES[did], f"{rid} {y}"):
            seq += 1
            rc_rows.append({"roadmap_id": rid, "course_code": c["course_code"], "year_level": int(y[1]),
                            "semester": None, "course_role": c["course_role"], "is_marked": c["is_marked"], "seq": seq})
    if r.other_courses and "※" not in r.other_courses:     # 과목이 나열된 경우만 ('심리학과 인지심리학' 등)
        other = r.other_courses
        for dn in dept["dept_name"]:                        # 앞에 붙은 학과명 제거(띄어쓰기 무시)
            other = re.sub(r"\s*".join(map(re.escape, dn.replace(" ", ""))), " ", other)
        for c in parse_cell(other, DEPT_PREFIXES[did], f"{rid} other"):
            seq += 1
            rc_rows.append({"roadmap_id": rid, "course_code": c["course_code"], "year_level": None,
                            "semester": None, "course_role": "타전공/교양 추천", "is_marked": 0, "seq": seq})
for _, r in read(DATA / "ai_major_roadmap.csv").iterrows():
    code = resolve(r.course_name, DEPT_PREFIXES["D01"])
    if not code:
        issues.append(("roadmap_course", f"{r.roadmap_id}: 과목 번호 없음 '{r.course_name}'", "data/external_courses.csv에 추가"))
        continue
    seq += 1
    rc_rows.append({"roadmap_id": r.roadmap_id, "course_code": code, "year_level": int(r.area),
                    "semester": f"{r.semester}학기", "course_role": r.course_role, "is_marked": 0, "seq": seq})
roadmap_course = pd.DataFrame(rc_rows)
roadmap_course = roadmap_course[roadmap_course.course_code.notna()]
# 같은 과목이 학년 칸과 '타전공/교양 추천' 칸에 모두 있으면 학년 칸 것을 남김
roadmap_course = roadmap_course.drop_duplicates(["roadmap_id", "course_code"], keep="first")

# ------------------------------------------------------------------ 7. 직무
cat = read(FINAL / "job_catalog.csv")
JOB_BY_KEY = {}
for _, r in job_master.iterrows():
    for n in [r.job_name] + (r.aliases or "").split("|"):
        if n:
            JOB_BY_KEY[ns(n)] = r.job_id
old2new = {}
for _, r in cat.iterrows():
    nid = JOB_BY_KEY.get(ns(r.job_name)) or JOB_BY_KEY.get(ns(re.sub(r"\(.*?\)", "", r.job_name)))
    if not nid:
        issues.append(("job", f"직무 매칭 실패: {r.job_name}", "data/job_master.csv 별칭 추가"))
        continue
    old2new[r.job_id] = nid
cat["new_id"] = cat["job_id"].map(old2new)
job_rows = []
for _, r in job_master.iterrows():
    g = cat[cat.new_id == r.job_id]
    descs = [d for d in (fix_text(x) for x in g["description"]) if d]
    job_rows.append({"job_id": r.job_id, "job_name": r.job_name,
                     "description": max(descs, key=len) if descs else None,
                     "sources": ", ".join(sorted({s.strip() for x in g["sources"] for s in x.split(",") if s.strip()}))})
job = pd.DataFrame(job_rows)
job_dept = pd.DataFrame([{"job_id": r.new_id, "dept_id": DEPT_ID[d.strip()]}
                         for _, r in cat.dropna(subset=["new_id"]).iterrows()
                         for d in (r.depts or "").split(",") if d.strip()]).drop_duplicates()

jt = read(FINAL / "job_track.csv")
jt_rows = []
for _, r in jt.iterrows():
    did = DEPT_ID[r.dept]
    jt_rows.append({"job_id": old2new.get(r.job_id), "track_id": TRACK_ID.get((did, track_key(r.track_name))),
                    "link_type": r.link_type, "needs_review": int(r.link_type == "추정"),
                    "score": pd.to_numeric(r.score, errors="coerce"), "evidence": r.evidence})
job_track = (pd.DataFrame(jt_rows).dropna(subset=["job_id", "track_id"])
             .sort_values("link_type").drop_duplicates(["job_id", "track_id"]))   # '명시'가 '추정'보다 앞

# ------------------------------------------------------------------ 8. 졸업요건
gr = read(DATA / "graduation_requirements.csv")
graduation_requirement = gr.drop(columns=["dept", "source"], errors="ignore").rename(
    columns={"dept_original": "dept_name_at_admission"})
graduation_requirement.insert(1, "dept_id", gr["dept"].map(DEPT_ID))

grc = read(DATA / "graduation_required_courses.csv")
graduation_required_course = pd.DataFrame({
    "admission_year": grc["admission_year"], "dept_id": grc["dept"].map(DEPT_ID),
    "course_code": grc["course_name"].map(lambda n: resolve(n, [])),
    "category": grc["category"], "area": grc["area"]})

rules = read(DATA / "graduation_rules.csv").reset_index(drop=True)
rules.insert(0, "rule_id", [f"G{i:02d}" for i in range(1, len(rules) + 1)])
graduation_rule = rules[["rule_id", "from_year", "to_year", "rule", "page"]]
scope = []
for _, r in rules.iterrows():
    targets = ["D01", "D02", "D03", "D04"] if r.dept_scope == "전체" else [DEPT_ID[d] for d in r.dept_scope.split(",")]
    scope += [{"rule_id": r.rule_id, "dept_id": d} for d in targets]
graduation_rule_scope = pd.DataFrame(scope)

# ------------------------------------------------------------------ 9. 스키마 & 저장
S = "TEXT"; I = "INTEGER"; R = "REAL"
SCHEMA = {
    "department": ("학과·단과대·교양 등 과목을 개설하는 단위", ["dept_id"], {}, [
        ("dept_id", S, "학과 ID"), ("dept_name", S, "학과명(현재)"), ("dept_type", S, "구분"),
        ("site_code", S, "홈페이지 사이트 코드"), ("code_prefixes", S, "교과목번호 앞 두 글자(|로 구분)"),
        ("former_names", S, "예전 이름(|로 구분)")]),
    "major": ("AI융합학부 세부전공", ["major_id"], {"dept_id": "department"}, [
        ("major_id", S, "전공 ID"), ("dept_id", S, "학과 ID"), ("major_name", S, "전공명"), ("aliases", S, "원자료 표기")]),
    "course": ("과목 마스터. 모든 테이블은 과목을 course_code로 참조", ["course_code"], {"dept_id": "department"}, [
        ("course_code", S, "교과목번호(GE/EX/XX로 시작하면 임의 부여)"), ("course_name", S, "과목명(표기 통일)"),
        ("official_name", S, "가장 최근 교육과정의 공식 과목명"), ("dept_id", S, "개설 학과 ID"),
        ("course_type", S, "전공/교양 구분"), ("credit", I, "학점(최근 기준)"),
        ("is_official_code", I, "학교 교과목번호 여부(1/0)"), ("first_year", I, "처음 편성된 교육과정 연도"),
        ("last_year", I, "마지막으로 편성된 교육과정 연도"), ("status", S, "운영 상태"), ("note", S, "비고"),
        ("source", S, "과목 정보를 가져온 출처")]),
    "curriculum_course": ("연도별 교육과정 편성(교육과정 연도 × 과목)", ["curriculum_year", "course_code"],
        {"course_code": "course", "dept_id": "department", "major_id": "major"}, [
        ("curriculum_year", I, "교육과정 적용 연도"), ("course_code", S, "교과목번호"), ("dept_id", S, "개설 학과 ID"),
        ("major_id", S, "세부전공 ID(AI융합학부)"), ("grade", I, "권장 학년"), ("semester", S, "개설 학기"),
        ("cycle", S, "개설 주기"), ("completion_type", S, "이수구분(핵심전공/심화전공)"), ("credit", I, "학점"),
        ("course_name_at_year", S, "그 해의 과목명(과목명이 바뀐 이력 확인용)")]),
    "course_recognition": ("전공인정: 어느 학과(전공)에서 이 과목을 전공으로 인정하는가",
        ["curriculum_year", "course_code", "dept_id", "major_id"],
        {"course_code": "course", "dept_id": "department", "major_id": "major"}, [
        ("curriculum_year", I, "교육과정 연도"), ("course_code", S, "교과목번호"),
        ("dept_id", S, "인정하는 학과 ID"), ("major_id", S, "인정하는 세부전공 ID(없으면 학과 전체)")]),
    "course_description": ("교과목 해설(NCS 태깅용)", ["course_code"], {"course_code": "course"}, [
        ("course_code", S, "교과목번호"), ("description", S, "해설"), ("student_note", S, "학생 안내"),
        ("has_description", I, "해설 존재 여부(1/0)"), ("source_year", I, "해설을 가져온 교육과정 연도"),
        ("source_url", S, "출처")]),
    "course_equivalence": ("연도·학과별로 번호가 다른 같은 과목 묶음", ["equiv_group", "course_code"],
        {"course_code": "course"}, [("equiv_group", S, "동일과목 그룹 ID"), ("course_code", S, "교과목번호")]),
    "track": ("진로트랙", ["track_id"], {"dept_id": "department"}, [
        ("track_id", S, "트랙 ID"), ("dept_id", S, "학과 ID"), ("track_name", S, "트랙명"),
        ("description", S, "트랙 설명"), ("competency", S, "관련 전공능력"), ("careers", S, "진출 세부분야(원문 정리)"),
        ("source_url", S, "출처")]),
    "track_course": ("트랙별 권장 과목", ["track_id", "course_code"],
        {"track_id": "track", "course_code": "course", "alt_course_code": "course"}, [
        ("track_id", S, "트랙 ID"), ("course_code", S, "교과목번호"), ("year_level", I, "권장 학년"),
        ("semester", S, "개설 학기"), ("course_role", S, "전공/교양 구분"),
        ("selection_rule", S, "선택 이수 규칙(예: 6개 중 선택)"), ("note", S, "인정/폐지 안내"),
        ("alt_course_code", S, "이 과목 대신 인정되는 교과목번호"), ("is_discontinued", I, "폐지 과목 여부(1/0)")]),
    "roadmap": ("교육과정 로드맵(트랙별 또는 전공별)", ["roadmap_id"],
        {"dept_id": "department", "track_id": "track", "major_id": "major"}, [
        ("roadmap_id", S, "로드맵 ID"), ("dept_id", S, "학과 ID"), ("track_id", S, "트랙 ID(트랙 로드맵)"),
        ("major_id", S, "전공 ID(전공 교육과정)"), ("title", S, "제목"), ("major_competency", S, "전공능력"),
        ("core_competency", S, "대학 핵심역량"), ("related_jobs", S, "관련 직업(원문 정리)"), ("note", S, "비고"),
        ("source", S, "출처")]),
    "roadmap_course": ("로드맵에 배치된 과목", ["roadmap_id", "course_code"],
        {"roadmap_id": "roadmap", "course_code": "course"}, [
        ("roadmap_id", S, "로드맵 ID"), ("course_code", S, "교과목번호"),
        ("year_level", I, "학년(전공 교육과정은 영역 1~4)"), ("semester", S, "학기(전공 교육과정만)"),
        ("course_role", S, "구분(추천/학부공통/학과전공/전공/교양필수/핵심교양/타전공·교양 추천)"),
        ("is_marked", I, "원문에 * 표시가 있던 과목(1/0)"), ("seq", I, "원문 순서")]),
    "job": ("직무 사전", ["job_id"], {}, [
        ("job_id", S, "직무 ID"), ("job_name", S, "직무명"), ("description", S, "직무 설명"), ("sources", S, "출처 종류")]),
    "job_dept": ("직무 ↔ 관련 학과", ["job_id", "dept_id"], {"job_id": "job", "dept_id": "department"}, [
        ("job_id", S, "직무 ID"), ("dept_id", S, "학과 ID")]),
    "job_track": ("직무 ↔ 트랙", ["job_id", "track_id"], {"job_id": "job", "track_id": "track"}, [
        ("job_id", S, "직무 ID"), ("track_id", S, "트랙 ID"), ("link_type", S, "명시(학교 자료)/추정(키워드)"),
        ("needs_review", I, "검토 필요(1/0)"), ("score", R, "추정 점수"), ("evidence", S, "근거")]),
    "graduation_requirement": ("입학연도·학과별 졸업 이수학점", ["admission_year", "dept_id"], {"dept_id": "department"}, [
        ("admission_year", I, "입학연도(교육과정 적용연도)"), ("dept_id", S, "학과 ID"),
        ("dept_name_at_admission", S, "입학 당시 학과명"), ("total_credits", I, "졸업학점"),
        ("ge_common", I, "공통교양"), ("ge_core", I, "핵심교양"), ("ge_career", I, "진로소양"), ("ge_total", I, "교양 계"),
        ("ge_core_areas", I, "핵심교양 최소 영역 수"), ("major_core", I, "전공 핵심"), ("major_adv", I, "전공 심화"),
        ("major_total", I, "전공 계"), ("deep_core", I, "전공심화과정 핵심"), ("deep_adv", I, "전공심화과정 심화"),
        ("deep_total", I, "전공심화과정 계"), ("minor_total", I, "부전공"), ("double_core", I, "복수전공 핵심"),
        ("double_adv", I, "복수전공 심화"), ("double_total", I, "복수전공 계"), ("min_gpa", R, "최소 평점"),
        ("min_semesters", I, "최소 등록 학기"), ("thesis", S, "졸업논문 등")]),
    "graduation_required_course": ("입학연도·학과별 지정 필수과목", ["admission_year", "dept_id", "course_code"],
        {"dept_id": "department", "course_code": "course"}, [
        ("admission_year", I, "입학연도"), ("dept_id", S, "학과 ID"), ("course_code", S, "교과목번호"),
        ("category", S, "이수구분"), ("area", S, "영역")]),
    "graduation_rule": ("수치로 표현하기 어려운 졸업 규칙", ["rule_id"], {}, [
        ("rule_id", S, "규칙 ID"), ("from_year", I, "적용 시작 학번"), ("to_year", I, "적용 종료 학번"),
        ("rule", S, "규칙"), ("page", S, "졸업가이드 쪽")]),
    "graduation_rule_scope": ("졸업 규칙 ↔ 적용 학과", ["rule_id", "dept_id"],
        {"rule_id": "graduation_rule", "dept_id": "department"}, [("rule_id", S, "규칙 ID"), ("dept_id", S, "학과 ID")]),
}
TABLES = {
    "department": dept, "major": major, "course": course, "curriculum_course": curriculum_course,
    "course_recognition": course_recognition, "course_description": course_description,
    "course_equivalence": course_equivalence, "track": track, "track_course": track_course,
    "roadmap": roadmap, "roadmap_course": roadmap_course, "job": job, "job_dept": job_dept, "job_track": job_track,
    "graduation_requirement": graduation_requirement, "graduation_required_course": graduation_required_course,
    "graduation_rule": graduation_rule, "graduation_rule_scope": graduation_rule_scope,
}
SHEET = {"department": "학과", "major": "전공", "course": "과목", "curriculum_course": "연도별편성",
         "course_recognition": "전공인정", "course_description": "과목해설", "course_equivalence": "동일과목",
         "track": "트랙", "track_course": "트랙과목", "roadmap": "로드맵", "roadmap_course": "로드맵과목",
         "job": "직무", "job_dept": "직무-학과", "job_track": "직무-트랙", "graduation_requirement": "졸업요건",
         "graduation_required_course": "졸업필수과목", "graduation_rule": "졸업규칙", "graduation_rule_scope": "졸업규칙-학과"}

VIEWS = {
    "v_track_course": ("트랙과목(이름 포함)", """
        SELECT t.track_id, d.dept_name, t.track_name, tc.year_level, tc.semester, tc.course_code, c.course_name,
               c.credit, tc.course_role, tc.selection_rule, tc.note, c.status
        FROM track_course tc JOIN track t USING(track_id) JOIN department d ON d.dept_id = t.dept_id
        JOIN course c USING(course_code) ORDER BY t.track_id, tc.year_level, tc.semester"""),
    "v_roadmap_course": ("로드맵과목(이름 포함)", """
        SELECT r.roadmap_id, r.title, rc.year_level, rc.semester, rc.course_role, rc.course_code, c.course_name,
               c.credit, rc.is_marked
        FROM roadmap_course rc JOIN roadmap r USING(roadmap_id) JOIN course c USING(course_code)
        ORDER BY r.roadmap_id, rc.year_level, rc.semester, rc.seq"""),
    "v_job_track_course": ("직무→트랙→과목", """
        SELECT j.job_id, j.job_name, t.track_name, jt.link_type, tc.year_level, tc.semester,
               tc.course_code, c.course_name
        FROM job_track jt JOIN job j USING(job_id) JOIN track t USING(track_id)
        JOIN track_course tc USING(track_id) JOIN course c USING(course_code)
        ORDER BY j.job_id, t.track_id, tc.year_level"""),
}


def ddl(name):
    desc, pk, fks, cols = SCHEMA[name]
    lines = [f'  "{c}" {t}' for c, t, _ in cols]
    lines.append(f"  PRIMARY KEY ({', '.join(pk)})")
    for col, ref in fks.items():
        ref_pk = SCHEMA[ref][1][0]
        lines.append(f"  FOREIGN KEY ({col}) REFERENCES {ref}({ref_pk})")
    return f"CREATE TABLE {name} (\n" + ",\n".join(lines) + "\n);"


def build():
    CLEAN.mkdir(exist_ok=True)
    db = CLEAN / "sungshin_clean.db"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.execute("PRAGMA foreign_keys = ON")
    with open(CLEAN / "schema.sql", "w", encoding="utf-8") as f:
        for name in SCHEMA:
            sql = ddl(name)
            con.execute(sql)
            f.write(sql + "\n\n")
        for v, (_, q) in VIEWS.items():
            sql = f"CREATE VIEW {v} AS {q};"
            con.execute(sql)
            f.write(sql + "\n\n")
    for name in SCHEMA:          # 부모 테이블부터 순서대로 입력
        cols = [c for c, _, _ in SCHEMA[name][3]]
        df = TABLES[name].reindex(columns=cols).astype(object)
        df = df.map(lambda v: None if (v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NA or v == "") else v)
        con.executemany(f"INSERT INTO {name} VALUES ({','.join('?' * len(cols))})",
                        [tuple(row) for row in df.itertuples(index=False)])
        TABLES[name] = df
        df.to_csv(CLEAN / f"{name}.csv", index=False, encoding="utf-8-sig")
    con.commit()
    fk_errors = con.execute("PRAGMA foreign_key_check").fetchall()
    for e in fk_errors:
        issues.append(("FK", f"{e[0]} 행 {e[1]} → {e[2]} 참조 없음", "확인 필요"))
    views = {v: pd.read_sql(f"SELECT * FROM {v}", con) for v in VIEWS}
    con.close()
    return fk_errors, views


def known_gaps():
    nd = int((course_description.has_description == 0).sum())
    rv = int(job_track.needs_review.sum())
    return [
        ("course_description", f"해설 없는 과목 {nd}개", "학교 사이트에 해설 미등록 → 과목명·트랙 정보로 보완"),
        ("job_track", f"추정 연결 {rv}건(needs_review=1)", "검토 후 link_type을 '명시'로 바꾸거나 행 삭제"),
        ("course", "XX0001 IoT와 전자공학개론", "커넥티드시스템 트랙 표에만 있고 교육과정에 없음 → 학과 확인"),
        ("course", "GE/EX 코드", "학교 교과목번호를 모르는 교양·타학과 과목에 임의 부여. 번호 확인 시 교체"),
        ("course", "SS 코드 과목 학점", "트랙 표에 학점이 없어 비워 둠"),
        ("job", f"설명 없는 직무 {int(job.description.isna().sum())}개", "트랙 표에 이름만 있던 직무 → 필요 시 직접 작성"),
        ("개설강좌·강의계획서", "미수집", "수강편람 엑셀 입력 / 포털 로그인 필요"),
        ("graduation_requirement", "2026학번 없음, 교직과정 학점 제외", "새 졸업가이드 발행 시 data/ CSV 갱신"),
    ]


def write_excel(views):
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    path = CLEAN / "성신여대_IT융합대학_교과DB_정규화.xlsx"
    summary = [{"시트": SHEET[n], "테이블": n, "행 수": len(TABLES[n]), "내용": SCHEMA[n][0],
                "기본키": ", ".join(SCHEMA[n][1])} for n in SCHEMA]
    rels = [{"테이블": n, "컬럼": col, "참조 테이블": ref, "참조 컬럼": SCHEMA[ref][1][0]}
            for n in SCHEMA for col, ref in SCHEMA[n][2].items()]
    dic = [{"테이블": n, "컬럼": c, "형식": t, "설명": d, "기본키": "●" if c in SCHEMA[n][1] else ""}
           for n in SCHEMA for c, t, d in SCHEMA[n][3]]
    with pd.ExcelWriter(path, engine="openpyxl") as w:
        pd.DataFrame(summary).to_excel(w, sheet_name="요약", index=False)
        pd.DataFrame(rels).to_excel(w, sheet_name="관계(FK)", index=False)
        pd.DataFrame(dic).to_excel(w, sheet_name="데이터사전", index=False)
        pd.DataFrame(issues + known_gaps(), columns=["대상", "내용", "조치"]).to_excel(w, sheet_name="확인필요", index=False)
        for n in SCHEMA:
            TABLES[n].to_excel(w, sheet_name=SHEET[n], index=False)
        if "course_features" in views:
            views["course_features"].to_excel(w, sheet_name="추천용_과목특징", index=False)
            views["blanks"].to_excel(w, sheet_name="빈칸목록", index=False)
            views["ext"].to_excel(w, sheet_name="교양·외부과목_출처", index=False)
        for v, (title, _) in VIEWS.items():
            views[v].to_excel(w, sheet_name=("보기_" + title)[:31], index=False)
    wb = load_workbook(path)
    fill = PatternFill("solid", start_color="DDE4F0")
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                cell.font = Font(name="Arial", size=10, bold=cell.row == 1)
                cell.alignment = Alignment(vertical="top", wrap_text=cell.row > 1 and len(str(cell.value or "")) > 60)
        for cell in ws[1]:
            cell.fill = fill
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for col in ws.columns:
            width = max(len(str(c.value or "")) for c in list(col)[:300])
            ws.column_dimensions[col[0].column_letter].width = min(max(8, width * 1.3), 60)
    wb.save(path)
    return path



# ------------------------------------------------------------------ 10. 추천용 한 장짜리 표 (과목 1개 = 1행)
FLAT_COLS = {   # 열 이름: 설명 (빈칸 목록에서도 사용)
    "course_code": "교과목번호", "course_name": "과목명", "official_name": "공식 과목명", "dept": "개설 학과",
    "course_type": "전공/교양 구분", "credit": "학점", "status": "운영 상태", "is_official_code": "학교 교과목번호 여부",
    "grade": "권장 학년(최신 교육과정)", "semester": "개설 학기(최신 교육과정)",
    "completion_type": "이수구분(최신 교육과정)", "major": "전공(세부전공이 있으면 세부전공, 없으면 개설 학과)", "offered_years": "편성된 교육과정 연도",
    "names_by_year": "연도별 과목명", "recognized_majors": "전공인정 세부전공", "description": "교과목 해설(학교 자료)",
    "has_description": "해설 존재 여부", "equivalent_codes": "번호가 다른 같은 과목", "tracks": "소속 트랙(트랙 표·트랙 로드맵)",
    "roadmaps": "배치된 로드맵(학년)", "jobs_explicit": "트랙을 통해 연결된 직무(학교 자료에 명시)",
    "graduation_required": "졸업 지정 필수과목",
}


def build_flat() -> pd.DataFrame:
    """정규화 DB를 과목 단위로 펼친 추천용 표. 학교 자료에 없는 값은 채우지 않고 비워 둔다.
    여러 값은 ' | '로 연결하고, 학과 전공인정·트랙 소속은 0/1 열로도 제공한다."""
    T = TABLES
    dname = dict(zip(T["department"].dept_id, T["department"].dept_name))
    mname = dict(zip(T["major"].major_id, T["major"].major_name))
    tname = dict(zip(T["track"].track_id, T["track"].track_name))
    jname = dict(zip(T["job"].job_id, T["job"].job_name))
    join = lambda xs: " | ".join(dict.fromkeys(x for x in xs if x)) or None

    cc = T["curriculum_course"].sort_values("curriculum_year")
    latest = cc.groupby("course_code").last()
    years = cc.groupby("course_code")["curriculum_year"].apply(lambda s: join(str(int(y)) for y in s))
    names = cc.groupby("course_code")["course_name_at_year"].apply(lambda s: join(s))

    rec = T["course_recognition"]
    rec_latest = rec[rec.curriculum_year == rec.groupby("course_code").curriculum_year.transform("max")]
    rec_dept = rec_latest.groupby("course_code")["dept_id"].apply(set)
    rec_major = rec_latest.dropna(subset=["major_id"]).groupby("course_code")["major_id"].apply(
        lambda s: join(mname[m] for m in s))

    desc = T["course_description"]
    official_desc = {c: d for c, d, h in zip(desc.course_code, desc.description, desc.has_description) if h == 1 and d}
    eq = T["course_equivalence"]
    eq_other = {c: join(x for x in eq[eq.equiv_group == g].course_code if x != c)
                for g, c in zip(eq.equiv_group, eq.course_code)}

    rc = T["roadmap_course"].merge(T["roadmap"][["roadmap_id", "title", "track_id"]], on="roadmap_id")
    tracks_of = {}
    for code, tid in list(zip(T["track_course"].course_code, T["track_course"].track_id)) + \
            list(zip(rc.course_code, rc.track_id)):
        if isinstance(tid, str):
            tracks_of.setdefault(code, set()).add(tid)
    roadmaps = rc.groupby("course_code").apply(
        lambda g: join(f"{t}({int(y)}학년)" if pd.notna(y) else t for t, y in zip(g.title, g.year_level)),
        include_groups=False)
    jt = T["job_track"][T["job_track"].link_type == "명시"]
    grc = T["graduation_required_course"]
    grad = grc.groupby("course_code").apply(
        lambda g: f"{g.category.iloc[0]}·{g.area.iloc[0]} 필수({int(min(g.admission_year))}학번~)",
        include_groups=False)

    rows = []
    for code, c in T["course"].set_index("course_code").iterrows():
        l = latest.loc[code] if code in latest.index else None
        tracks = tracks_of.get(code, set())
        row = {
            "course_code": code, "course_name": c.course_name, "official_name": c.official_name,
            "dept": dname.get(c.dept_id), "course_type": c.course_type, "credit": c.credit,
            "status": c.status, "is_official_code": c.is_official_code,
            "grade": l.grade if l is not None else None,
            "semester": l.semester if l is not None else None,
            "completion_type": l.completion_type if l is not None else None,
            # 세부전공이 있으면 세부전공(AI전공 등), 없으면 개설 학과명
            "major": mname.get(l.major_id) if l is not None and pd.notna(l.major_id) else dname.get(c.dept_id),
            "offered_years": years.get(code), "names_by_year": names.get(code),
            "recognized_majors": rec_major.get(code),
            "description": official_desc.get(code), "has_description": int(code in official_desc),
            "equivalent_codes": eq_other.get(code),
            "tracks": join(tname[t] for t in sorted(tracks)),
            "roadmaps": roadmaps.get(code),
            "jobs_explicit": join(jname[j] for j in sorted(set(jt[jt.track_id.isin(tracks)].job_id))),
            "graduation_required": grad.get(code),
        }
        for did in ("D01", "D02", "D03", "D04"):
            row[f"rec_{dname[did]}"] = int(did in rec_dept.get(code, set()) or c.dept_id == did)
        for tid in sorted(tname):
            row[f"track_{tid}"] = int(tid in tracks)
        rows.append(row)
    flat = pd.DataFrame(rows)
    flat.to_csv(CLEAN / "course_features.csv", index=False, encoding="utf-8-sig")
    return flat


def blank_reason(col: str, r) -> tuple[str, str]:
    """빈칸 이유 → (구분, 이유). 구분: '자료 없음'(값이 있어야 하는데 학교 자료에서 못 찾음) / '해당 없음'(원래 비는 값)"""
    ext = r.status == "교육과정 데이터 외"
    if col in ("grade", "semester", "completion_type", "offered_years", "names_by_year") and ext:
        return "자료 없음", "학과 교육과정(crclm) 데이터에 없는 과목이라 학년·학기·이수구분 정보 없음"
    if col == "credit":
        return "자료 없음", "출처 자료에 학점이 적혀 있지 않음"
    if col == "description":
        return ("자료 없음", "교육과정 데이터에 없는 과목이라 학교 해설 없음") if ext else \
               ("자료 없음", "학교 홈페이지 교과목 상세 페이지에 해설이 등록되어 있지 않음")
    if col == "major":
        return ("해당 없음", "AI융합학부 과목이지만 세부전공 구분 없이 개설(학부공통)") if r.dept == "AI융합학부" \
            else ("해당 없음", "AI융합학부 세부전공 구분 대상이 아님")
    if col == "recognized_majors":
        return ("해당 없음", "AI융합학부 세부전공 구분 없이 전공인정") if r["rec_AI융합학부"] == 1 \
            else ("해당 없음", "AI융합학부 세부전공 구분 대상이 아님")
    if col == "equivalent_codes":
        return "해당 없음", "번호가 다른 같은 이름의 과목이 없음"
    if col == "tracks":
        return "해당 없음", "어떤 트랙 표·트랙 로드맵에도 없는 과목"
    if col == "roadmaps":
        return "해당 없음", "어떤 로드맵에도 없는 과목"
    if col == "jobs_explicit":
        return ("해당 없음", "소속 트랙이 없어 연결할 직무 없음") if pd.isna(r.tracks) \
            else ("자료 없음", "소속 트랙에 학교 자료로 명시된 직무가 없음")
    if col == "graduation_required":
        return "해당 없음", "졸업 지정 필수과목이 아님"
    return "자료 없음", "확인 필요"


def build_reports(flat: pd.DataFrame):
    blanks = []
    for _, r in flat.iterrows():
        for col in FLAT_COLS:
            if pd.isna(r[col]):
                kind, why = blank_reason(col, r)
                blanks.append({"course_code": r.course_code, "course_name": r.course_name, "dept": r.dept,
                               "status": r.status, "column": col, "column_desc": FLAT_COLS[col],
                               "blank_type": kind, "reason": why})
    blanks = pd.DataFrame(blanks)
    blanks.to_csv(CLEAN / "blank_cells.csv", index=False, encoding="utf-8-sig")

    c = TABLES["course"]
    ext = c[c.status == "교육과정 데이터 외"]
    used = []
    for _, r in ext.iterrows():
        f = flat.set_index("course_code").loc[r.course_code]
        used.append({
            "course_code": r.course_code, "course_name": r.course_name,
            "category": "교양" if r.dept_id == "D06" else ("타학과 전공" if r.course_code.startswith("EX") else "전공(미확인)"),
            "course_type": r.course_type, "credit": r.credit,
            "code_origin": "학교 교과목번호(트랙 표에 기재)" if r.course_code.startswith("SS")
                           else "임의 부여(학교 교과목번호 모름)",
            "source": r.source,
            "used_in_tracks": f.tracks, "used_in_roadmaps": f.roadmaps,
            "graduation_required": f.graduation_required,
        })
    ext_df = pd.DataFrame(used)
    ext_df.to_csv(CLEAN / "non_curriculum_courses.csv", index=False, encoding="utf-8-sig")
    return blanks, ext_df


if __name__ == "__main__":
    fk_errors, views = build()
    flat = build_flat()
    blanks, ext_df = build_reports(flat)
    views["course_features"], views["blanks"], views["ext"] = flat, blanks, ext_df
    path = write_excel(views)
    print(f"과목 {len(course)}개 (표기 통일 {renamed}개) / 트랙과목 {len(track_course)} / 로드맵과목 {len(roadmap_course)}")
    print(f"직무 {len(job)}개 / 직무-트랙 {len(job_track)}건 / FK 오류 {len(fk_errors)}건 / 확인 항목 {len(issues)}건")
    for i in issues:
        print("  -", " | ".join(i))
    print(f"추천용 과목 특징표: course_features.csv ({len(flat)}행 × {flat.shape[1]}열)")
    print(f"빈칸 목록: blank_cells.csv ({len(blanks)}칸 = 자료 없음 {(blanks.blank_type == '자료 없음').sum()}"
          f" + 해당 없음 {(blanks.blank_type == '해당 없음').sum()})")
    print(f"교양·외부 과목 출처: non_curriculum_courses.csv ({len(ext_df)}개)")
    print(f"완료 → {CLEAN}/ (DB, CSV, schema.sql) / {path.name}")
