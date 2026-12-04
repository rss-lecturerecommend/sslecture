"""
수업계획서 PDF → syllabus_courses.csv 행 추출 (한국어 '수업계획서' / 영어 'Class Syllabus' 양식 모두)

사용:
  python syllabus_parser.py "data/융보공 2026-1" "data/융보공 2026-2" ... --out 미리보기.csv --report 점검.txt
  python syllabus_parser.py ... --append      # 점검 후 data/syllabus_courses.csv 끝에 추가

규칙
- 한 PDF = 한 행. term 은 PDF 의 "2026학년도 1학기" / "1st 2026" 에서 읽음
- course_name, professor 는 각 폴더 엑셀(학수번호+분반 매칭)의 교과목명·담당교수
- 교수 연락처·연구실 칸은 읽지 않음(개인정보)
- methods/equipment 는 ( V ) 항목만, method_note 는 체크박스가 아닌 줄
- weekly: "1주: 내용 [수업방법 / 교재진도]" 를 " | " 로 연결 (빈 부분 생략)
"""
import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import pdfplumber

HERE = Path(__file__).parent
CSV_PATH = HERE / "data" / "syllabus_courses.csv"

COURSES_CSV = HERE.parent / "docs" / "data" / "courses.csv"   # dept(개설학과) 값 출처

COLUMNS = ["term", "course_code", "course_name", "dept", "section", "professor", "credit_hours", "category", "language",
           "class_type", "teaching_method", "lecture_time", "room", "overview", "objectives", "methods",
           "method_note", "equipment", "evaluation", "textbooks",
           "역량_글로벌시민역량", "역량_소통협력역량", "역량_지식탐구역량", "역량_창의융합역량", "역량_예술감성역량",
           "역량_자율실천역량", "weeks_parsed", "weekly", "file"]
COMPETENCIES = ["글로벌시민", "소통협력", "지식탐구", "창의융합", "예술감성", "자율실천"]

# 표 라벨(줄바꿈·공백 제거 후) → 필드
HEADER_LABELS = {
    "교과목명(분반)": "name_section", "coursename": "name_section",
    "학수번호": "course_code", "coursenumber": "course_code",
    "학점/시간": "credit_hours", "credit/hour": "credit_hours",
    "강의언어": "language", "language": "language",
    "과목구분": "category", "classification": "category",
    "강의시간": "lecture_time", "lectureschedule": "lecture_time",
    "강의실": "room", "lectureroom": "room",
    "수업유형": "class_type", "classtype": "class_type",
    "교육방법": "teaching_method", "educationmethod": "teaching_method",
}
BODY_LABELS = {
    "교과목개요": "overview", "coursedescription": "overview",
    "학습목표및수업안내": "objectives", "classguide:objective/notice": "objectives",
    "수업방법": "methods", "courseprogression": "methods",
    "교육기자재": "equipment", "educationalhardware": "equipment",
    "평가방법": "evaluation", "evaluationitem": "evaluation",
}

CHECK_RE = re.compile(r"([^()]+?)\s*\(\s*(V?)\s*\)", re.I)


def norm_label(s):
    return re.sub(r"\s+", "", s or "").lower()


def flat(s):
    """셀 안 줄바꿈 → 공백 (기존 72행과 같은 방식)"""
    return re.sub(r"\s+", " ", (s or "").replace("\n", " ")).strip()


def checked(cell):
    """체크박스 셀 → (V 항목 리스트, 설명 문장)"""
    items, notes = [], []
    for line in (cell or "").split("\n"):
        if CHECK_RE.search(line) and re.search(r"\(\s*V?\s*\)", line):
            items += [m.group(1).strip() for m in CHECK_RE.finditer(line) if m.group(2)]
        elif line.strip():
            notes.append(line.strip())
    return items, " ".join(notes)


def read_term(text):
    m = re.search(r"(\d{4})\s*학년도\s*(\d)\s*학기", text)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m = re.search(r"\b(1st|2nd)\s*(\d{4})", text, re.I)
    if m:
        return f"{m.group(2)}-{1 if m.group(1).lower() == '1st' else 2}"
    return ""


def week_key(cell):
    """'3주 3회차' → (3, 3), 'Week 3-2' → (3, 2)  (원본 회차 번호 그대로.
    회차는 계획서마다 학기 누적 번호이기도, 주 안 번호이기도 해서 해석은 호출 쪽에서)"""
    c = re.sub(r"\s+", "", cell or "")
    m = re.match(r"(\d+)주(?:(\d+)회차)?", c) or re.match(r"Week(\d+)(?:-(\d+))?", c, re.I)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2) or 1)


def parse_pdf(path):
    """반환: (row dict, info dict). info 에 양식·주차 목록·경고"""
    row = {c: "" for c in COLUMNS}
    info = {"form": "", "weeks": [], "warn": []}
    with pdfplumber.open(path) as pdf:
        texts, tables = [], []
        for pg in pdf.pages:
            texts.append(pg.extract_text() or "")
            tables += pg.extract_tables()
    text = "\n".join(texts)
    if len(re.sub(r"\s", "", text)) < 50:
        info["warn"].append("글자 없음(스캔본?)")
        return row, info
    info["form"] = "EN" if "Class Syllabus" in text or "Course Number" in text else "KO"
    row["term"] = read_term(text)

    weekly, textbooks = [], []
    for tb in tables:
        if not tb or not tb[0]:
            continue
        head = norm_label(tb[0][0])
        # 교재 표
        if head.startswith("교재및참고도서") or head.startswith("textbookandreferences"):
            for r in tb[2:]:
                parts = [flat(x) for x in r[1:5] if flat(x)]
                if parts:
                    textbooks.append(" / ".join(parts))
            continue
        # 주차 표
        if head.startswith("주별수업내용") or head.startswith("weeklycourseschedule"):
            for r in tb[2:]:
                r = list(r) + [None] * (4 - len(r))
                k = week_key(r[0])
                content, meth, prog = flat(r[1]), flat(r[2]), flat(r[3])
                if k is None:
                    if (content or meth or prog) and weekly:
                        info["warn"].append(f"주차 번호 없는 행(앞 주차에 붙임): {content[:30]}")
                        w = weekly[-1]
                        w[1] = flat(w[1] + " " + content); w[2] = flat(w[2] + " " + meth); w[3] = flat(w[3] + " " + prog)
                    continue
                weekly.append([k, content, meth, prog])
            continue
        # 핵심역량 표
        if any("역량(" in norm_label(x) for r in tb for x in r if x):
            for r in tb:
                for x in r:
                    m = re.match(r"(\S+?)\s*역량\s*\(\s*(\d*)\s*\)", flat(x))
                    if m and m.group(1) in COMPETENCIES:
                        row[f"역량_{m.group(1)}역량"] = m.group(2)
            continue
        # 라벨-값 표 (기본정보 / 본문)
        for r in tb:
            cells = list(r)
            for i in range(0, len(cells) - 1, 2):
                lab = norm_label(cells[i])
                val = cells[i + 1] or ""
                if lab in HEADER_LABELS:
                    row[HEADER_LABELS[lab]] = flat(val)
                elif lab in BODY_LABELS:
                    f = BODY_LABELS[lab]
                    if f in ("methods", "equipment"):
                        items, note = checked(val)
                        row[f] = ", ".join(items)
                        if f == "methods":
                            row["method_note"] = note
                        elif note:
                            info["warn"].append(f"기자재 칸 설명문(버림): {note[:40]}")
                    else:
                        row[f] = flat(val)

    ns = row.pop("name_section", "")
    m = re.search(r"\((\d{3})\)\s*$", ns)
    row["section"] = m.group(1) if m else ""
    info["pdf_name"] = re.sub(r"\(\d{3}\)\s*$", "", ns).strip()
    row["textbooks"] = " | ".join(textbooks)
    # 같은 주·같은 회차 번호가 두 번이고 빠진 주차가 있으면, 앞의 것을 그 빠진 주차로 (기존 데이터와 같은 규칙)
    info["weeks_raw"] = [k for k, *_ in weekly]
    cnt = Counter(k for k, *_ in weekly)
    present = {w for (w, _), *_ in weekly}
    missing = [m for m in range(1, 16) if m not in present]
    for (w, s), n in sorted(cnt.items()):
        if n < 2:
            continue
        cand = [m for m in missing if m < w]
        if not cand:
            continue
        m = max(cand)
        first = next(x for x in weekly if x[0] == (w, s))
        first[0] = (m, s)
        missing.remove(m)
        info["warn"].append(f"주차 보정: 앞의 {w}주({first[1][:20]}) → {m}주")
    # 한 주에 수업이 여러 번이어도 사이트가 "N주:" 형식으로 읽으므로 라벨은 항상 "N주"
    out = []
    for (w, s), content, meth, prog in weekly:
        label = f"{w}주"
        extra = " / ".join(x for x in (meth, prog) if x)
        out.append(f"{label}: {content}" + (f" [{extra}]" if extra else ""))
    row["weekly"] = " | ".join(out)
    row["weeks_parsed"] = str(len(weekly))
    info["weeks"] = [k for k, *_ in weekly]
    if not row["course_code"]:
        info["warn"].append("학수번호 못 찾음")
    if not row["term"]:
        info["warn"].append("학기 못 찾음")
    return row, info


def load_excel(folder):
    xs = list(Path(folder).glob("*.xlsx"))
    if len(xs) != 1:
        raise SystemExit(f"{folder}: 엑셀이 {len(xs)}개")
    df = pd.read_excel(xs[0], dtype=str).fillna("")
    return xs[0], df


def week_problems(weeks):
    probs = []
    dup = [k for k, n in Counter(weeks).items() if n > 1]           # 주·회차 번호까지 같은 행
    nums = sorted({w for w, _ in weeks})
    missing = [w for w in range(1, 16) if w not in nums]
    extra = [w for w in nums if w > 15 or w < 1]
    cw = Counter(w for w, _ in weeks)
    multi = sorted(w for w in cw if cw[w] > 1 and w not in {d[0] for d in dup})
    if dup:
        probs.append("겹침: " + ", ".join(f"{w}주(회차 {s})×{Counter(weeks)[(w, s)]}" for w, s in sorted(dup)))
    if missing:
        probs.append("빠짐: " + ", ".join(f"{w}주" for w in missing))
    if extra:
        probs.append("범위 밖: " + ", ".join(f"{w}주" for w in extra))
    if multi:
        probs.append("(참고) 한 주에 2회 이상 수업: " + ", ".join(f"{w}주" for w in multi))
    if weeks and [w for w, _ in weeks] != sorted(w for w, _ in weeks):
        probs.append("순서 뒤섞임")
    return probs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--out", help="미리보기 CSV 경로")
    ap.add_argument("--report", help="점검 결과 텍스트 경로")
    ap.add_argument("--append", action="store_true", help="data/syllabus_courses.csv 끝에 추가")
    a = ap.parse_args()

    existing = list(csv.DictReader(open(CSV_PATH, encoding="utf-8-sig")))
    assert list(existing[0].keys()) == COLUMNS, "기존 CSV 열이 다름"
    exist_keys = {(r["course_code"], r["term"], r["section"]) for r in existing}
    dept_of = {r["course_code"]: r["dept"] for r in csv.DictReader(open(COURSES_CSV, encoding="utf-8-sig"))}

    rep, new_rows, summary = [], [], []
    for folder in a.folders:
        folder = Path(folder)
        xl, df = load_excel(folder)
        exp_term = re.search(r"(\d{4}-\d)", folder.name).group(1)
        xl_map = {(r["학수번호"].strip(), r["분반"].strip().zfill(3)): r for _, r in df.iterrows()}
        rep.append(f"\n===== {folder.name}  (PDF {len(list(folder.glob('*.pdf')))}개, 엑셀 {len(df)}행) =====")
        seen = {}
        forms = Counter()
        for pdf in sorted(folder.glob("*.pdf"), key=lambda p: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.name)]):
            fname = f"{folder.name}/{pdf.name}"
            try:
                row, info = parse_pdf(pdf)
            except Exception as e:  # noqa
                rep.append(f"  [읽기 실패] {fname}: {e}")
                continue
            forms[info["form"]] += 1
            row["file"] = fname
            key = (row["course_code"], row["section"])
            tag = f"{fname} → {row['course_code']}-{row['section']} {row['term']} ({info.get('pdf_name', '')}, {info['form']})"
            for w in info["warn"]:
                rep.append(f"  [경고] {tag}: {w}")
            if not row["course_code"] or not row["section"]:
                rep.append(f"  [학수번호/분반 없음] {tag}")
                continue
            if row["term"] != exp_term:
                rep.append(f"  [학기 불일치] {tag}: 폴더는 {exp_term}")
            seen.setdefault(key, []).append(fname)
            x = xl_map.get(key)
            if x is None:
                rep.append(f"  [엑셀에 없음] {tag}")
            else:
                row["course_name"] = x["교과목명"].strip()
                row["professor"] = x["담당교수"].strip()
            row["dept"] = dept_of.get(row["course_code"], "")
            if not row["dept"]:
                rep.append(f"  [courses.csv에 학과 없음 → dept 빈칸] {tag}")
            wp = week_problems(info["weeks"])
            if wp:
                rep.append(f"  [주차] {tag}: " + " / ".join(wp))
            if (row["course_code"], row["term"], row["section"]) in exist_keys:
                rep.append(f"  [CSV에 이미 있음 → 제외] {tag}")
                continue
            if len(seen[key]) > 1:
                rep.append(f"  [같은 분반 PDF 중복 → 첫 파일만 사용] {key}: {seen[key]}")
                continue
            if x is None:
                continue
            exist_keys.add((row["course_code"], row["term"], row["section"]))
            new_rows.append(row)
            summary.append((folder.name, row))
        for key, r in xl_map.items():
            if key not in seen:
                rep.append(f"  [PDF 없음] {key[0]}-{key[1]} {r['교과목명']} ({r['담당교수']})")
        rep.append(f"  양식: {dict(forms)} / 추가 대상 {sum(1 for f, _ in summary if f == folder.name)}행")

    text = "\n".join(rep)
    print(text)
    print(f"\n추가 대상 합계: {len(new_rows)}행 (기존 {len(existing)}행)")
    if a.report:
        Path(a.report).write_text(text, encoding="utf-8")
    if a.out:
        with open(a.out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader(); w.writerows(new_rows)
    if a.append:
        raw = CSV_PATH.read_bytes()
        with open(CSV_PATH, "a", encoding="utf-8", newline="") as f:
            if not raw.endswith(b"\n"):
                f.write("\r\n" if b"\r\n" in raw else "\n")
            w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\r\n" if b"\r\n" in raw else "\n")
            w.writerows(new_rows)
        print(f"저장: {CSV_PATH} ← {len(new_rows)}행 추가")


if __name__ == "__main__":
    main()
