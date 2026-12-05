"""
사이트용 과목 데이터 만들기: 교육과정(course_features) + 개설강좌(offerings) → docs/data/courses.csv

입력 (crawler/data/)
  course_features.csv   build_clean_db.py 결과(학과 교육과정·트랙·로드맵 정보)
  offerings.csv         import_timetable.py 결과(분반·교수·시간)
  syllabus_courses.csv  수업계획서 추출 결과(있으면 개요·주차 내용 등을 과목별로 붙임)
  exclude_courses.csv   사이트에서 뺄 과목 목록(학수번호). 다시 넣으려면 그 행을 지우고 재실행
  ※ 수업계획서(syllabus_courses.csv)가 없는 과목은 자동으로 빠짐
출력
  ../docs/data/courses.csv   과목 1개 = 1행. 개설 기록은 offerings 열(JSON)에 학기·분반별로 들어감

포함 범위
  - 4개 학과 교육과정 과목 (scope=학과)
  - 교양 지정과목 (scope=교양)       : 졸업가이드·로드맵의 교양 과목. 임의 번호(GE)는 실제 번호로 교체
  - 4개 학과 밖에서 개설된 수학·통계 등 과목 (scope=타학과) : 개설강좌 엑셀에 있는 과목
실행: crawler 폴더에서  python build_web_data.py
"""
import json
import re
from pathlib import Path

import pandas as pd

DATA = Path("data")
OUT = Path("..") / "docs" / "data" / "courses.csv"
LATEST_YEAR = None          # 비워 두면 개설강좌의 가장 최근 연도를 '운영 중' 기준으로 사용

# 교육과정 데이터에 번호가 없어 임의로 붙였던 교양 과목 → 개설강좌에서 찾은 실제 교과목번호
MAIN_DEPTS = ("AI융합학부", "컴퓨터공학과", "융합보안공학과", "서비스디자인공학과")
REAL_CODE = {"GE0001": "SA046200", "GE0002": "SA046100", "GE0003": "SA045900",
             "GE0007": "SS103100"}   # 전자공학의 기초와 활용: 수업계획서에서 확인한 실제 번호


def term_key(y, s):
    return f"{y}-{s}"


def add_syllabus(allc: pd.DataFrame, path: Path) -> pd.DataFrame:
    """수업계획서(syllabus_courses.csv)를 과목별로 합쳐 열로 추가. 분반·학기가 여러 개면 모두 담음"""
    if not path.exists():
        return allc
    sy = pd.read_csv(path, dtype=str, keep_default_na=False).sort_values(["term", "section"], ascending=[False, True])
    uniq = lambda xs, sep: sep.join(dict.fromkeys(x for x in xs if x))
    union = lambda xs: ", ".join(dict.fromkeys(i.strip() for x in xs for i in x.split(",") if i.strip()))
    comp_cols = [c for c in sy.columns if c.startswith("역량_")]
    rows = {}
    for code, g in sy.groupby("course_code", sort=False):
        detail = [{
            "term": r["term"], "section": r["section"], "professor": r["professor"], "lecture_time": r["lecture_time"],
            "class_type": r["class_type"], "teaching_method": r["teaching_method"], "language": r["language"],
            "overview": r["overview"], "objectives": r["objectives"], "methods": r["methods"], "method_note": r["method_note"],
            "equipment": r["equipment"], "evaluation": r["evaluation"], "textbooks": r["textbooks"],
            "core_competency": {c[3:]: r[c] for c in comp_cols}, "weekly": r["weekly"],
        } for _, r in g.iterrows()]
        rows[code] = {
            "has_syllabus": "1", "syllabus_count": str(len(g)),
            "syllabus_sections": "; ".join(f"{r.term} {r.section} {r.professor}" for r in g.itertuples()),
            "syllabus_overview": uniq(g["overview"], " || "),
            "syllabus_objectives": uniq(g["objectives"], " || "),
            "syllabus_methods": union(g["methods"]), "syllabus_equipment": union(g["equipment"]),
            "syllabus_textbooks": uniq(g["textbooks"], " | "),
            "syllabus_weekly": " || ".join(f"[{r.term} {r.section} {r.professor}] {r.weekly}" for r in g.itertuples()),
            "syllabus": json.dumps(detail, ensure_ascii=False),
        }
    cols = ["has_syllabus", "syllabus_count", "syllabus_sections", "syllabus_overview", "syllabus_objectives",
            "syllabus_methods", "syllabus_equipment", "syllabus_textbooks", "syllabus_weekly", "syllabus"]
    for c in cols:
        allc[c] = allc["course_code"].map(lambda k: rows.get(k, {}).get(c, "0" if c in ("has_syllabus", "syllabus_count") else ""))
    print(f"  수업계획서: {len(rows)}과목에 {len(sy)}개 계획서 연결")
    return allc


def main():
    cf = pd.read_csv(DATA / "course_features.csv", dtype=str, keep_default_na=False)
    of = pd.read_csv(DATA / "offerings.csv", dtype=str, keep_default_na=False)
    latest = LATEST_YEAR or of["year"].max()

    # 학과명 변경·세부전공 표기를 현재 학과명으로 통일 (원래 이름은 dept_original에 보관)
    alias = pd.read_csv(DATA / "dept_aliases.csv", dtype=str, keep_default_na=False) if (DATA / "dept_aliases.csv").exists() else None
    if alias is not None:
        amap = dict(zip(alias["alias"], zip(alias["dept"], alias["major"])))
        unknown = sorted(set(of["dept"]) - set(amap))
        if unknown:
            print(f"  ⚠ data/dept_aliases.csv에 없는 학과명: {unknown} → 그대로 사용")
        of["dept_original"] = of["dept"]
        of["major"] = of["dept"].map(lambda d: amap.get(d, (d, ""))[1])
        of["dept"] = of["dept"].map(lambda d: amap.get(d, (d, ""))[0])

    # 개설 기록을 과목별 JSON으로: [{t:"2026-1", s:"001", p:"교수", ty:"일반", r:"강의실", sl:[["월","12:00","14:50"]]}]
    off = {}
    for (code, y, s, sec), g in of.groupby(["course_code", "year", "semester", "section"], sort=True):
        first = g.iloc[0]
        off.setdefault(code, []).append({
            "t": term_key(y, s), "s": sec, "p": first["professor"], "ty": first.get("class_type", ""),
            "r": first["room"], "sl": [[d, a, b] for d, a, b in zip(g["day"], g["start"], g["end"]) if d],
            "lim": first.get("limit", ""),
        })

    cf["course_code"] = cf["course_code"].replace(REAL_CODE)
    cf["scope"] = cf.apply(lambda r: "교양" if "교양" in r["course_type"] or r["course_code"].startswith(("SA", "GE", "SS"))
                           else ("타학과" if r["dept"] not in MAIN_DEPTS + ("IT융합대학 공통",) else "학과"), axis=1)

    # 개설강좌에만 있는 과목(수학·통계 등 4개 학과 밖) 추가
    extra = []
    known = set(cf["course_code"])
    for code, g in of[~of["course_code"].isin(known)].groupby("course_code"):
        g = g.sort_values(["year", "semester"])
        last = g.iloc[-1]
        sems = sorted(set(g["semester"]))
        area = re.search(r"\d", last.get("area", "") or "")
        ctype = last.get("completion_type", "") or ""
        main = last["dept"] in MAIN_DEPTS
        extra.append({
            "course_code": code, "course_name": last["course_name"], "official_name": last["course_name"],
            "dept": last["dept"], "dept_original": " | ".join(dict.fromkeys(g["dept_original"])) if "dept_original" in g else "",
            "course_type": "공통교양" if "교양" in ctype else ("전공" if main else "타학과 전공"),
            "credit": last["credit"], "status": "운영" if g["year"].max() == latest else f"미편성({g['year'].max()}년까지)",
            "is_official_code": "1", "grade": area.group() if area else ("1" if "교양" in ctype else ""),
            "semester": "매학기" if len(sems) > 1 else f"{sems[0]}학기", "completion_type": ctype,
            "major": last.get("major", ""), "offered_years": " | ".join(sorted(set(g["year"]))),
            "scope": "교양" if "교양" in ctype else ("학과" if main else "타학과"),
            # 예전 학과명으로만 개설됐던 우리 학과 과목(예: 정보시스템공학과)은 그 학과 과목으로
            **({f"rec_{last['dept']}": "1"} if main else {}),
        })
    allc = pd.concat([cf, pd.DataFrame(extra)], ignore_index=True).fillna("")

    # 교육과정 과목도 개설 기록으로 학기·운영 여부 보완(교양 지정과목 등 교육과정 데이터에 없던 값만)
    allc["offerings"] = allc["course_code"].map(lambda c: json.dumps(off.get(c, []), ensure_ascii=False))
    allc["offered_terms"] = allc["course_code"].map(lambda c: " | ".join(sorted({o["t"] for o in off.get(c, [])})))
    for i, r in allc[allc["scope"] == "교양"].iterrows():
        terms = off.get(r["course_code"], [])
        if terms and not r["semester"]:
            sems = sorted({o["t"][-1] for o in terms})
            allc.at[i, "semester"] = "매학기" if len(sems) > 1 else f"{sems[0]}학기"
        if terms and r["status"] != "운영":
            allc.at[i, "status"] = "운영" if any(o["t"].startswith(latest) for o in terms) else r["status"]

    allc = add_syllabus(allc, DATA / "syllabus_courses.csv")
    # 수업계획서가 있는 과목만 사이트에 남김 (계획서 없는 과목은 태그·추천 근거가 없어 다루지 않음)
    before = len(allc)
    allc = allc[allc["has_syllabus"] == "1"]
    print(f"  수업계획서 없는 과목 제외: {before - len(allc)}과목")
    # 팀에서 빼기로 한 과목 (data/exclude_courses.csv의 학수번호)
    if (DATA / "exclude_courses.csv").exists():
        ex = set(pd.read_csv(DATA / "exclude_courses.csv", dtype=str)["course_code"])
        before = len(allc)
        allc = allc[~allc["course_code"].isin(ex)]
        print(f"  제외 목록: {before - len(allc)}과목 제외 (data/exclude_courses.csv)")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    allc.to_csv(OUT, index=False, encoding="utf-8-sig")
    print(f"→ {OUT}: {len(allc)}과목 (학과 {sum(allc.scope == '학과')}, 교양 {sum(allc.scope == '교양')}, "
          f"타학과 {sum(allc.scope == '타학과')}), 개설 기록 있는 과목 {sum(allc.offered_terms != '')}개")


if __name__ == "__main__":
    main()
