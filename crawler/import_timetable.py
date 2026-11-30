"""
수강편람(강의시간표) 엑셀 → 사이트용 시간표 CSV (docs/data/offerings.csv)

사용법 (crawler 폴더에서)
  python import_timetable.py 수강편람.xlsx 2027 1      # 파일, 개설연도, 학기
  python import_timetable.py 수강편람.xlsx              # 파일 안에 연도·학기 열이 있으면 생략 가능

- 같은 연도·학기를 다시 넣으면 그 학기 데이터만 새것으로 바뀌고, 다른 학기는 그대로 남습니다.
- 시간을 읽지 못한 행은 out/timetable_unparsed.csv 에 모아 두니 확인해 주세요.
- 교시제(예: 월1,2,3)라면 아래 PERIOD_START, PERIOD_MINUTES를 학교 기준에 맞게 고치세요.
"""
import re
import sys
from pathlib import Path

import pandas as pd

OUT_CSV = Path("..") / "docs" / "data" / "offerings.csv"
UNPARSED = Path("out") / "timetable_unparsed.csv"

PERIOD_START = 9 * 60       # 1교시 시작 (분). 09:00
PERIOD_MINUTES = 60         # 교시 간격(분)
PERIOD_LENGTH = 50          # 한 교시 수업 길이(분)
HALF_PERIOD = {"A": 0, "B": 30}   # 1A, 1B처럼 30분 단위 교시를 쓰는 경우

COLUMNS = {   # 표준 열 이름: 엑셀에서 찾을 후보 이름(띄어쓰기 무시)
    "year": ["개설연도", "개설년도", "년도", "연도", "학년도"],
    "semester": ["학기", "개설학기"],
    "course_code": ["교과목번호", "학수번호", "과목코드", "교과목코드", "과목번호"],
    "section": ["분반", "분반번호"],
    "course_name": ["교과목명", "과목명", "강좌명"],
    "dept": ["개설학과", "주관학과", "개설학과(부)", "학과"],
    "completion_type": ["이수구분"],
    "credit": ["학점"],
    "professor": ["담당교수", "교수명", "교수", "교강사", "담당교원"],
    "time_text": ["강의시간", "시간", "강의시간/강의실", "요일/시간", "강의시간(강의실)", "수업시간"],
    "room": ["강의실", "강의장소"],
    "limit": ["수강제한", "수강제한사항", "제한사항", "비고"],
    "capacity": ["정원", "수강정원", "제한인원"],
}
DAYS = "월화수목금토일"


def norm(s) -> str:
    return re.sub(r"\s", "", str(s))


def read_table(path: str) -> pd.DataFrame:
    """제목 줄이 몇 줄 있어도 '과목명' 같은 머리글이 있는 줄을 찾아 표로 읽음"""
    reader = pd.read_excel if path.lower().endswith((".xlsx", ".xls")) else pd.read_csv
    raw = reader(path, header=None, dtype=str)
    names = {norm(n) for cands in COLUMNS.values() for n in cands}
    head = next((i for i in range(min(15, len(raw)))
                 if sum(norm(v) in names for v in raw.iloc[i].tolist()) >= 2), 0)
    df = raw.iloc[head + 1:].reset_index(drop=True)
    df.columns = [norm(c) for c in raw.iloc[head]]
    return df.dropna(how="all")


def map_columns(df: pd.DataFrame) -> pd.DataFrame:
    out, found = pd.DataFrame(index=df.index), {}
    for std, cands in COLUMNS.items():
        col = next((norm(c) for c in cands if norm(c) in df.columns), None)
        if col:
            out[std] = df[col].astype(str).str.strip().replace({"nan": None, "": None})
            found[std] = col
    print("  인식한 열:", ", ".join(f"{k}←{v}" for k, v in found.items()))
    missing = [k for k in ("course_code", "course_name", "time_text") if k not in found]
    if missing:
        print(f"  ⚠ 꼭 필요한 열을 못 찾음: {missing}. COLUMNS에 엑셀의 실제 열 이름을 추가하세요.")
    return out


def hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def parse_periods(spec: str):
    """'1,2,3' '1-3' '1~3' '1A,1B,2A' → (시작분, 끝분)"""
    starts = []
    for a, b in re.findall(r"(\d+[AB]?)\s*(?:[-~]\s*(\d+[AB]?))?", spec):
        def to_min(p):
            n, half = re.match(r"(\d+)([AB]?)", p).groups()
            return PERIOD_START + (int(n) - 1) * PERIOD_MINUTES + HALF_PERIOD.get(half, 0)
        if b:
            na, nb = int(re.match(r"\d+", a).group()), int(re.match(r"\d+", b).group())
            starts += [PERIOD_START + (n - 1) * PERIOD_MINUTES for n in range(na, nb + 1)]
        else:
            starts.append(to_min(a))
    if not starts:
        return None
    length = 30 if re.search(r"\d[AB]", spec) else PERIOD_LENGTH
    return min(starts), max(starts) + length


def parse_time(text: str):
    """'월1,2,3(수정관301)' '화 10:30-11:45 / 목 10:30-11:45' '월,수 3,4' 등 → [(요일, 시작, 끝, 강의실)]"""
    if not text or text == "None":
        return []
    rooms = re.findall(r"[\(\[]([^\)\]]*)[\)\]]", text)
    body = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", text)          # 강의실 이름 속 '수'(수정관) 등이 요일로 읽히지 않게 먼저 제거
    slots = []
    for days, spec in re.findall(rf"([{DAYS}](?:\s*[,·]\s*[{DAYS}])*)\s*([^{DAYS}]*)", body):
        spec = spec.strip(" ,/;")
        tm = re.search(r"(\d{1,2}):(\d{2})\s*[-~]\s*(\d{1,2}):(\d{2})", spec)
        if tm:
            h1, m1, h2, m2 = map(int, tm.groups())
            rng = (h1 * 60 + m1, h2 * 60 + m2)
        else:
            rng = parse_periods(spec)
        if not rng:
            continue
        for d in re.findall(rf"[{DAYS}]", days):
            slots.append((d, hm(rng[0]), hm(rng[1])))
    room = rooms[0].strip() if rooms else None
    return [(d, s, e, room) for d, s, e in slots]


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    year = sys.argv[2] if len(sys.argv) > 2 else None
    sem = sys.argv[3] if len(sys.argv) > 3 else None
    print(f"[시간표] {path}")
    df = map_columns(read_table(path))
    if year:
        df["year"] = year
    if sem:
        df["semester"] = sem
    if "year" not in df or "semester" not in df:
        sys.exit("  연도·학기 열이 없습니다. python import_timetable.py 파일 2027 1 처럼 함께 적어 주세요.")
    df["semester"] = df["semester"].astype(str).str.extract(r"(\d)")[0]
    df["year"] = df["year"].astype(str).str.extract(r"(\d{4})")[0]

    rows, bad = [], []
    for _, r in df.iterrows():
        if not r.get("course_code"):
            continue
        slots = parse_time(r.get("time_text"))
        if not slots:
            bad.append(r.to_dict())
        for d, s, e, room in slots or [(None, None, None, None)]:
            rows.append({
                "year": r["year"], "semester": r["semester"], "course_code": r["course_code"],
                "section": r.get("section"), "course_name": r.get("course_name"), "dept": r.get("dept"),
                "credit": r.get("credit"), "professor": r.get("professor"),
                "day": d, "start": s, "end": e, "room": r.get("room") or room,
                "time_text": r.get("time_text"), "limit": r.get("limit"), "capacity": r.get("capacity"),
            })
    new = pd.DataFrame(rows)
    if OUT_CSV.exists():                      # 같은 연도·학기만 교체
        old = pd.read_csv(OUT_CSV, dtype=str)
        keys = set(zip(new["year"], new["semester"]))
        old = old[[(y, s) not in keys for y, s in zip(old["year"], old["semester"])]]
        new = pd.concat([old, new], ignore_index=True)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    new.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    if bad:
        UNPARSED.parent.mkdir(exist_ok=True)
        pd.DataFrame(bad).to_csv(UNPARSED, index=False, encoding="utf-8-sig")
    n_course = new.dropna(subset=["day"]).groupby(["year", "semester"])["course_code"].nunique()
    print(f"  → {OUT_CSV}")
    for (y, s), n in n_course.items():
        print(f"     {y}년 {s}학기: 시간 정보가 있는 과목 {n}개")
    if bad:
        print(f"  ⚠ 시간을 읽지 못한 행 {len(bad)}개 → {UNPARSED} (원격·집중수업이거나 형식이 다른 경우)")


if __name__ == "__main__":
    main()
