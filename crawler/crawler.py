"""
성신여자대학교 IT융합대학 4개 학과 교육과정 크롤러
- AI융합학부(aiot) / 컴퓨터공학과(ce) / 융합보안공학과(cse) / 서비스디자인공학과(serdesign)

사용법
  pip install -r requirements.txt
  playwright install chromium
  python crawler.py all                 # 전체 수집
  python crawler.py curriculum          # 교육과정(2020~2026, 학년별) + 교과목 해설
  python crawler.py curriculum 2024 2025 2026   # 연도 지정
  python crawler.py tracks              # 진로트랙 / 로드맵
  python crawler.py careers             # 학과별 졸업 후 진로
  python crawler.py export            # final/ 폴더에 정리본(엑셀 + CSV + 데이터사전) 생성
  python crawler.py import-graduation   # data/ 폴더의 졸업요건 CSV를 DB에 저장
  python crawler.py postprocess         # 학과명 통일, 동일과목 묶기, 직무 사전 생성(재수집 없음)
  python crawler.py graduation          # 졸업요건(공지 첨부파일)
  python crawler.py extracurricular     # 비교과
  python crawler.py import-offerings 파일.xlsx  # 개설강좌 엑셀 가져오기

결과: out/ 폴더(CSV, 원본 HTML/첨부) + out/sungshin.db (SQLite)
"""
import re
import sys
import time
import json
import sqlite3
import urllib.robotparser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import pandas as pd
from bs4 import BeautifulSoup

BASE = "https://www.sungshin.ac.kr"
OUT = Path("out")
RAW = OUT / "raw"
DB_PATH = OUT / "sungshin.db"
DELAY = 1.5  # 요청 간격(초). 학교 서버 부담을 줄이기 위해 줄이지 마세요.
UA = "Mozilla/5.0 (curriculum-research-bot; contact: your-email@example.com)"

# 학과 사이트 코드와 확인된 메뉴 ID (사이트 개편 시 discover_menus()가 자동 보완)
DEPTS = {
    "AI융합학부": {"site": "aiot", "code_prefix": "LH",
                "curriculum": [16882], "tracks": [18030, 18029], "notice": [16886],
                "careers": [16876]},
    "컴퓨터공학과": {"site": "ce", "code_prefix": "LC",
                "curriculum": [17839], "tracks": [18016, 17742], "notice": [11806],
                "careers": [11802]},
    "융합보안공학과": {"site": "cse", "code_prefix": "LB",
                "curriculum": [17944], "tracks": [11776, 17946], "notice": [11786],
                "extracurricular": [17947], "careers": [11777]},
    "서비스디자인공학과": {"site": "serdesign", "code_prefix": "LA",
                  "curriculum": [17886], "tracks": [17887, 17888, 17819], "notice": [],
                  "careers": [17819]},
}
TARGET_DEPTS = set(DEPTS)
CODE_RE = re.compile(r"^(.*?)\s*\(([A-Z]{2}\d{6})\)\s*$")
DETAIL_RE = re.compile(r"/crclm/(\w+)/([A-Z]{2}\d{6})/(\d+)/(\d{4})/view\.do")

session = requests.Session()
session.headers["User-Agent"] = UA
_robots = {}


# ---------------------------------------------------------------- 공통 유틸
def allowed(url: str) -> bool:
    """robots.txt를 존중합니다. 금지된 URL은 수집하지 않습니다."""
    host = "{0.scheme}://{0.netloc}".format(urlparse(url))
    if host not in _robots:
        rp = urllib.robotparser.RobotFileParser(host + "/robots.txt")
        try:
            rp.read()
        except Exception:
            rp = None
        _robots[host] = rp
    rp = _robots[host]
    return True if rp is None else rp.can_fetch(UA, url)


def get(url: str, **kw) -> requests.Response | None:
    if not allowed(url):
        print(f"  [robots 차단] {url}")
        return None
    time.sleep(DELAY)
    try:
        r = session.get(url, timeout=20, **kw)
        r.raise_for_status()
        return r
    except requests.RequestException as e:
        print(f"  [요청 실패] {url} - {e}")
        return None


def soup_of(url: str):
    r = get(url)
    if r is None:
        return None
    r.encoding = r.apparent_encoding or "utf-8"
    return BeautifulSoup(r.text, "lxml")


def page_url(site: str, menu_id: int) -> str:
    return f"{BASE}/{site}/{menu_id}/subview.do"


def clean(t) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def save_raw(name: str, html: str):
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / name).write_text(html, encoding="utf-8")


def to_db(df: pd.DataFrame, table: str, mode="replace"):
    OUT.mkdir(exist_ok=True)
    try:
        df.to_csv(OUT / f"{table}.csv", index=False, encoding="utf-8-sig")
    except PermissionError:
        alt = OUT / f"{table}_{time.strftime('%H%M%S')}.csv"
        df.to_csv(alt, index=False, encoding="utf-8-sig")
        print(f"  ⚠ {table}.csv가 엑셀 등에서 열려 있어 {alt.name}로 저장했습니다. (DB에는 정상 저장)")
    with sqlite3.connect(DB_PATH) as con:
        df.to_sql(table, con, if_exists=mode, index=False)
    print(f"  → {table}: {len(df)}행 저장")


def discover_menus(site: str) -> dict[str, str]:
    """학과 사이트 메뉴(텍스트 → URL)를 수집. 메뉴 ID가 바뀌어도 키워드로 찾을 수 있게."""
    s = soup_of(f"{BASE}/{site}/index.do")
    menus = {}
    if s:
        for a in s.select("a[href*='subview.do']"):
            txt = clean(a.get_text())
            href = urljoin(BASE, a["href"])
            if txt and f"/{site}/" in href:
                menus.setdefault(txt, href)
    return menus


# ---------------------------------------------------------------- 1. 교육과정
def parse_curriculum_table(html: str, grade: int, page_dept: str) -> list[dict]:
    s = BeautifulSoup(html, "lxml")
    rows = []
    for tr in s.select("table tbody tr"):
        tds = tr.find_all("td")
        if len(tds) < 7:
            continue
        dept, kind, name_code, cycle, sem, credit, note = [clean(td.get_text()) for td in tds[:7]]
        m = CODE_RE.match(name_code)
        if not m:
            continue
        a = tds[2].find("a")
        detail = urljoin(BASE, a["href"]) if a and a.get("href") else None
        dm = DETAIL_RE.search(detail or "")
        rows.append({
            "page_dept": page_dept, "grade": grade, "open_dept": dept,
            "course_code": m.group(2), "course_name": m.group(1),
            "credit": credit, "completion_type": kind,  # 이수구분
            "cycle": cycle, "semester": sem, "note": note,
            "curriculum_year": dm.group(4) if dm else None,
            "detail_url": detail, "is_target_dept": dept in TARGET_DEPTS,
        })
    return rows


DEFAULT_YEARS = [str(y) for y in range(2020, 2027)]
SUB_MAJORS = {"AI": "AI융합학부", "지능형시스템": "AI융합학부", "지능형IoT": "AI융합학부"}


def get_layout_token(url: str) -> str | None:
    """교육과정 페이지의 hidden input(layout) 값. 학년/연도 조회 POST에 필요."""
    s = soup_of(url)
    if s is None:
        return None
    inp = s.select_one("form[name=listForm] input[name=layout], input[name=layout]")
    return inp["value"] if inp else None


def fetch_curriculum_list(site: str, grade: int, year: str, layout: str, referer: str) -> str | None:
    """학년 탭/연도 검색이 실제로 호출하는 요청을 그대로 재현.
    POST /crclm/{site}/{학년 2자리}/artclList.do  (layout, year)"""
    url = f"{BASE}/crclm/{site}/{grade:02d}/artclList.do"
    if not allowed(url):
        print(f"  [robots 차단] {url}")
        return None
    time.sleep(DELAY)
    try:
        r = session.post(url, data={"layout": layout, "year": year},
                         headers={"Referer": referer}, timeout=20)
        r.raise_for_status()
        r.encoding = r.apparent_encoding or "utf-8"
        return r.text
    except requests.RequestException as e:
        print(f"  [요청 실패] {url} {year} - {e}")
        return None


def normalize_curriculum(df: pd.DataFrame) -> pd.DataFrame:
    # AI융합학부 하위 전공명(AI, 지능형시스템)이 개설학과 칸에 들어오는 경우 정리
    df["major"] = df["open_dept"].where(df["open_dept"].isin(SUB_MAJORS))
    df["open_dept"] = df["open_dept"].replace(SUB_MAJORS)
    # 비고의 "전공인정(AI)" → 어느 전공에서 전공으로 인정되는지
    df["recognized_for"] = df["note"].fillna("").str.extract(r"\((.+?)\)")[0]
    df["is_target_dept"] = df["open_dept"].isin(TARGET_DEPTS)
    # 여러 학과 페이지에 같은 과목이 중복 노출되므로 출처 페이지는 모아서 1행으로
    keys = ["curriculum_year", "open_dept", "course_code", "grade", "note"]
    agg = df.groupby(keys, dropna=False).agg(
        page_dept=("page_dept", lambda s: ",".join(sorted(set(s)))),
        detail_urls=("detail_url", lambda s: "|".join(sorted(set(filter(None, s))))),
        **{c: (c, "first") for c in ["course_name", "credit", "completion_type", "cycle",
                                       "semester", "major", "recognized_for", "is_target_dept"]},
    ).reset_index()
    return agg


def crawl_curriculum(years: list[str] | None = None):
    years = years or DEFAULT_YEARS
    all_rows = []
    for dept, info in DEPTS.items():
        site = info["site"]
        for mid in info["curriculum"]:
            url = page_url(site, mid)
            layout = get_layout_token(url)
            if not layout:
                print(f"[교육과정] {dept}: layout 값을 못 찾음 → 브라우저 방식으로 시도하세요(curriculum-browser)")
                continue
            for y in years:
                got = 0
                for g in range(1, 5):
                    html = fetch_curriculum_list(site, g, y, layout, url)
                    if not html:
                        continue
                    rows = parse_curriculum_table(html, g, dept)
                    for r in rows:  # 상세 URL에 연도가 없을 경우 대비
                        r["curriculum_year"] = r["curriculum_year"] or y
                    if rows:
                        save_raw(f"curriculum_{site}_{y}_{g}.html", html)
                    got += len(rows)
                    all_rows += rows
                print(f"[교육과정] {dept} {y}년: {got}행")
    if not all_rows:
        print("수집된 행이 없습니다. out/raw 를 확인하세요.")
        return
    df = normalize_curriculum(pd.DataFrame(all_rows))
    to_db(df, "curriculum")
    build_course_master(df)
    crawl_descriptions(df)


def build_course_master(df: pd.DataFrame):
    """교과목 DB용: (교육과정 연도, 교과목번호)당 1행"""
    m = (df.sort_values(["curriculum_year", "course_code", "grade"])
           .groupby(["curriculum_year", "course_code"], as_index=False)
           .agg(course_name=("course_name", "first"), credit=("credit", "first"),
                completion_type=("completion_type", "first"), cycle=("cycle", "first"),
                semester=("semester", "first"), grade=("grade", "first"),
                open_dept=("open_dept", "first"), major=("major", "first"),
                recognized_for=("recognized_for", lambda s: ",".join(sorted(set(s.dropna())))),
                is_target_dept=("is_target_dept", "first")))
    to_db(m, "courses")


def crawl_curriculum_browser():
    """(예비) POST 방식이 막혔을 때만 사용하는 Playwright 방식 - 현재 연도만."""
    from playwright.sync_api import sync_playwright
    all_rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(user_agent=UA)
        for dept, info in DEPTS.items():
            for mid in info["curriculum"]:
                page.goto(page_url(info["site"], mid), wait_until="networkidle")
                for g in range(1, 5):
                    tab = page.get_by_role("link", name=f"{g}학년", exact=True)
                    if tab.count():
                        tab.first.click()
                        page.wait_for_load_state("networkidle")
                        time.sleep(DELAY)
                    all_rows += parse_curriculum_table(page.content(), g, dept)
        browser.close()
    df = normalize_curriculum(pd.DataFrame(all_rows))
    to_db(df, "curriculum")
    build_course_master(df)
    crawl_descriptions(df)


# ---------------------------------------------------------------- 2. 교과목 해설
def _read_detail(url: str) -> dict:
    s = soup_of(url)
    kv = {}
    if s:
        for tr in s.select("table tr"):
            th, td = tr.find("th"), tr.find("td")
            if th and td:
                kv[clean(th.get_text())] = clean(td.get_text(" "))
    return kv


def crawl_descriptions(curr: pd.DataFrame):
    """같은 과목이 여러 학과 페이지/연도에 걸려 있으므로, 해설이 빈 경우 다른 URL과
    다른 연도로 차례로 시도해서 채웁니다."""
    by_code: dict[str, list[tuple[str, str]]] = {}
    for _, r in curr.iterrows():
        for u in str(r.get("detail_urls") or r.get("detail_url") or "").split("|"):
            if u and u != "nan":
                by_code.setdefault(r["course_code"], []).append((str(r["curriculum_year"]), u))
    out = []
    for code, cands in by_code.items():
        cands = sorted(set(cands), reverse=True)  # 최신 연도 우선
        # 본 학과 사이트 URL을 먼저 시도
        own = next((i["site"] for i in DEPTS.values() if code.startswith(i["code_prefix"])), None)
        cands.sort(key=lambda c: (f"/crclm/{own}/" not in c[1]))
        seen_years, done = set(), False
        for year, url in cands:
            if year in seen_years and done:
                continue
            kv = _read_detail(url)
            desc = kv.get("해설", "")
            if desc or year not in seen_years:
                out.append({"course_code": code, "curriculum_year": year,
                            "course_name": kv.get("교과목 명") or kv.get("교과목명"),
                            "description": desc, "student_note": kv.get("학생안내내용", ""),
                            "source_url": url})
            seen_years.add(year)
            if desc:
                done = True
                print(f"  [해설] {code} {year} ✓")
                break
        if not done:
            print(f"  [해설 없음] {code} - 학교 사이트에 해설이 등록되지 않은 과목일 수 있음")
    df = pd.DataFrame(out)
    df["has_description"] = df["description"].fillna("").str.len() > 0
    # 과목당 해설이 있는 행을 우선 남김
    df = (df.sort_values(["course_code", "has_description", "curriculum_year"], ascending=[True, False, False])
            .drop_duplicates(subset=["course_code"]))
    to_db(df, "course_descriptions")
    print(f"  해설 확보: {df.has_description.sum()}/{len(df)}과목")


# ---------------------------------------------------------------- 3. 진로트랙
TRACK_KEYS = {"트랙명": "track_name", "트랙설명": "track_desc",
              "관련 전공능력": "competency", "관련전공능력": "competency",
              "전공능력": "competency", "진출 세부분야": "careers",
              "진출세부분야": "careers", "기준학점": "required_credit"}
JOB_SUFFIX = ("엔지니어", "개발자", "전문가", "디자이너", "기획자", "아키텍트", "컨설턴트",
              "관리자", "분석가", "연구원", "과학자", "사이언티스트", "운영자", "교사", "프로그래머", "수사관")
SENTENCE_RE = re.compile(r"습니다|있다|한다|된다|가능하다|하는|할\s*수")
JOB_SUFFIX_RE = re.compile(r"(.{0,14}?(?:" + "|".join(JOB_SUFFIX) + r"))")


def grid(table) -> list[list[str]]:
    """rowspan/colspan을 펼친 2차원 표 (중첩된 표의 행은 제외)"""
    rows = [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]
    g = {}
    for r, tr in enumerate(rows):
        c = 0
        for cell in tr.find_all(["th", "td"], recursive=False):
            while (r, c) in g:
                c += 1
            rs, cs = int(cell.get("rowspan") or 1), int(cell.get("colspan") or 1)
            txt = clean(cell.get_text(" "))
            for i in range(rs):
                for j in range(cs):
                    g[(r + i, c + j)] = txt
            c += cs
    if not g:
        return []
    R, C = max(k[0] for k in g) + 1, max(k[1] for k in g) + 1
    return [[g.get((r, c), "") for c in range(C)] for r in range(R)]


def nospace(t: str) -> str:
    return re.sub(r"[\s∙·•*]", "", str(t))


def track_key(name: str) -> str:
    """'서비스 /UX 디자인 트랙', '서비스/UX디자이너 트랙' 등을 같은 키로"""
    k = nospace(name).replace("/", "").replace("디자이너", "디자인").upper()
    return k if k.endswith("트랙") else k + "트랙"


def extract_job_titles(text: str) -> list[str]:
    """'소프트웨어 설계 전문가 , 소프트웨어 엔지니어 ...' → 직무명 목록.
    긴 문장 속 '…등의 개발자', '나 연구원' 같은 잡음은 걸러냄."""
    out = []
    text = re.sub(r"\[[^\]]*\]", " ", str(text))          # [ ...분야 ] 제거
    for chunk in re.split(r"[,，:;∙·•()\n]|\s-\s|^\s*-|\s및\s|\s등|으로|로\s|혹은", text):
        chunk = chunk.strip(" -")
        # 긴 덩어리는 문장(서술어 포함)이면 건너뜀 → 직무명이 공백으로만 나열된 경우는 처리
        if not chunk or (len(nospace(chunk)) > 40 and SENTENCE_RE.search(chunk)):
            continue
        # 직무명이 연달아 나열된 경우: 앞 직무명이 끝난 곳부터 다음 접미어까지가 하나의 직무명
        t, pos = nospace(chunk), 0
        for m in re.finditer("|".join(JOB_SUFFIX), t):
            name, pos = t[pos:m.end()], m.end()
            if len(name) > 20:                       # 너무 길면 '/' 뒤 마지막 부분만
                name = name.split("/")[-1]
            name = name.lstrip("-/의")
            if (4 <= len(name) <= 20 and name[1:] not in JOB_SUFFIX
                    and not re.search(r"등의|하는|을|를", name)):
                out.append(name)
    return list(dict.fromkeys(out))


def parse_track_tables(s, dept: str, url: str):
    """'트랙명/트랙설명/관련 전공능력/진출 세부분야/교육과정' 형식의 트랙 표"""
    tracks, courses = [], []
    root = _content_root(s)
    for t in root.select("table"):
        if t.find_parent("table") is not None:
            continue
        g = grid(t)
        meta = {}
        for row in g:
            if len(row) >= 2 and row[0] in TRACK_KEYS and TRACK_KEYS[row[0]] not in meta:
                meta[TRACK_KEYS[row[0]]] = row[1]
        if not meta.get("track_name"):
            continue
        meta.update({"dept": dept, "source_url": url, "track_key": track_key(meta["track_name"])})
        tracks.append(meta)
        for inner in t.select("table"):
            ig = grid(inner)
            hdr_i = next((i for i, r in enumerate(ig) if "과목명" in r), None)
            if hdr_i is None:
                continue
            hdr = [nospace(h) for h in ig[hdr_i]]
            col = lambda *names: next((hdr.index(n) for n in names if n in hdr), None)
            c_area, c_sem, c_name = col("영역"), col("개설학기"), col("과목명")
            c_cr, c_note = col("학점"), col("비고")
            for r in ig[hdr_i + 1:]:
                name = r[c_name] if c_name is not None else ""
                if not name or "합계" in " ".join(r):
                    continue
                area = r[c_area] if c_area is not None else ""
                code = next((x for x in r if re.fullmatch(r"[A-Z]{2}\d{6}", x)), None)
                note = None
                m = re.match(r"^(.*?)\s*\((.*(?:인정|폐지|대체).*)\)\s*$", name)
                if m:
                    name, note = m.group(1), m.group(2)
                alt = re.search(r"[A-Z]{2}\d{6}", note or "")
                courses.append({
                    "note": note, "alt_code": alt.group(0) if alt else None,
                    "discontinued": bool(note and "폐지" in note),
                    "dept": dept, "track_name": meta["track_name"], "track_key": meta["track_key"],
                    "year_level": area if area.isdigit() else None,
                    "area": "전공" if area.isdigit() else area,
                    "semester": r[c_sem] if c_sem is not None else None,
                    "course_name": name.lstrip("*").strip(), "course_code": code,
                    "credit": r[c_cr] if c_cr is not None else None,
                    "selection_rule": r[c_note] if c_note is not None and "선택" in r[c_note] else None,
                })
            break  # 같은 내용의 중첩 표가 반복되므로 첫 표만
    return tracks, courses


def parse_roadmap(s, dept: str, url: str) -> list[dict]:
    """'진로 분야 | 전공능력 | 1~4학년 추천과목 | 타전공/교양 | 비교과 | 핵심역량 | 관련 직업' 로드맵 표"""
    out = []
    for t in _content_root(s).select("table"):
        if t.find_parent("table") is not None or "관련직업" not in nospace(t.get_text()):
            continue
        g = grid(t)
        hdr_i = next((i for i, r in enumerate(g) if "1학년" in r), None)
        if hdr_i is None:
            continue
        hdr = g[hdr_i]
        def col(key):
            return next((i for i, h in enumerate(hdr) if key in nospace(h)), None)
        cols = {"competency": col("전공능력"), "y1": col("1학년"), "y2": col("2학년"),
                "y3": col("3학년"), "y4": col("4학년"), "other_courses": col("타전공"),
                "extracurricular": col("비교과"), "core_competency": col("핵심"),
                "related_jobs": col("관련직업")}
        for r in g[hdr_i + 1:]:
            if not r[0] or r[0] == hdr[0]:
                continue
            row = {"dept": dept, "track_name": r[0], "track_key": track_key(r[0]), "source_url": url}
            for k, i in cols.items():
                row[k] = r[i] if i is not None else None
            out.append(row)
    return out


def parse_track_job_page(s, dept: str, url: str) -> list[dict]:
    """'OO 트랙 관련 직업' 아래에 '직무명 : 설명'이 나열된 페이지 (서비스디자인공학과)"""
    out, cur = [], None
    for el in _content_root(s).find_all(["dt", "h3", "h4", "p", "li"]):
        txt = clean(el.get_text(" "))
        if el.name in ("dt", "h3", "h4") and "트랙" in txt:
            cur = re.sub(r"\s*관련\s*직업\s*$", "", txt)
            continue
        b = el.find(["b", "strong"])
        if cur and b and ":" in txt:
            name = clean(b.get_text())
            desc = txt.split(":", 1)[1].strip()
            out.append({"dept": dept, "track_name": cur, "track_key": track_key(cur),
                        "job_name": name, "description": desc, "source": "트랙별 진로 페이지",
                        "source_url": url})
    return out


def crawl_tracks():
    tracks, track_courses, roadmaps, track_jobs = [], [], [], []
    for dept, info in DEPTS.items():
        urls = [page_url(info["site"], m) for m in info["tracks"]]
        for txt, href in discover_menus(info["site"]).items():
            if any(k in txt for k in ("트랙", "로드맵", "이수표준", "진로")) and href not in urls:
                urls.append(href)
        for url in urls:
            s = soup_of(url)
            if s is None:
                continue
            save_raw(f"tracks_{info['site']}_{urlparse(url).path.split('/')[2]}.html", str(s))
            t, c = parse_track_tables(s, dept, url)
            r = parse_roadmap(s, dept, url)
            j = parse_track_job_page(s, dept, url)
            print(f"[트랙] {dept} {url}: 트랙 {len(t)}, 과목 {len(c)}, 로드맵 {len(r)}, 직무 {len(j)}")
            tracks += t; track_courses += c; roadmaps += r; track_jobs += j
    # 트랙 표의 '진출 세부분야'와 로드맵의 '관련 직업'에서도 직무명 추출
    for src_rows, field, label in ((tracks, "careers", "트랙 진출 세부분야"),
                                   (roadmaps, "related_jobs", "로드맵 관련 직업")):
        for t in src_rows:
            for name in extract_job_titles(t.get(field) or ""):
                track_jobs.append({"dept": t["dept"], "track_name": t["track_name"],
                                   "track_key": t["track_key"], "job_name": name,
                                   "description": "", "source": label, "source_url": t["source_url"]})
    to_db(pd.DataFrame(tracks).drop_duplicates(subset=["dept", "track_key"]), "tracks")
    to_db(pd.DataFrame(track_courses).drop_duplicates(subset=["dept", "track_key", "course_name"]), "track_courses")
    to_db(pd.DataFrame(roadmaps).drop_duplicates(subset=["dept", "track_key"]), "roadmap")
    tj = pd.DataFrame(track_jobs)
    tj["job_key"] = tj["job_name"].map(job_key)
    to_db(tj.drop_duplicates(subset=["dept", "track_key", "job_key"]), "track_jobs")


# ---------------------------------------------------------------- 3-1. 졸업 후 진로
IT_COLLEGE_DEPT_PAGE = f"{BASE}/itc/21930/subview.do"  # IT융합대학 학과 소개(진로 요약 포함)
MANUAL_CAREERS: dict = {}  # 서비스디자인공학과는 트랙별 진로 페이지(17819)로 대체


def _content_root(s):
    return s.select_one("#_contentBuilder") or s.select_one("article") or s.body


HEADING_TAGS = {"strong", "b", "h2", "h3", "h4", "h5", "dt", "th"}


def parse_career_page(s) -> list[dict]:
    """문서 순서대로 텍스트를 훑으며, 짧은 굵은 글씨/제목을 만나면 새 섹션을 시작.
    (제목의 내용이 다음 섹션으로 밀리는 문제 방지)"""
    from bs4 import NavigableString
    root = _content_root(s)
    if root is None:
        return []
    for t in root.select("script, style, .hidden, nav"):
        t.decompose()
    sections, cur_title, buf = [], None, []

    def flush():
        body = clean(" ".join(buf)).strip(" :：-")
        if cur_title and len(body) >= 5:
            sections.append({"section_title": cur_title, "content": body[:3000]})

    for node in root.descendants:
        if not isinstance(node, NavigableString):
            continue
        txt = clean(str(node))
        if not txt:
            continue
        head = next((p for p in node.parents if p.name in HEADING_TAGS), None)
        if head is not None and 2 <= len(clean(head.get_text())) <= 30:
            title = clean(head.get_text())
            if title != cur_title:
                flush()
                cur_title, buf = title, []
            continue
        buf.append(txt)
    flush()
    sections.append({"section_title": "(본문 전체)", "content": clean(root.get_text(" "))[:20000]})
    return sections


def crawl_careers():
    rows = []
    for dept, info in DEPTS.items():
        site = info["site"]
        urls = [page_url(site, m) for m in info.get("careers", [])]
        for txt, href in discover_menus(site).items():
            if "진로" in txt and "트랙" not in txt and href not in urls:
                urls.append(href)
        if not urls:
            print(f"[진로] {dept}: 진로 메뉴를 찾지 못함 → IT융합대학 소개 페이지로 보완")
        for url in urls:
            s = soup_of(url)
            if s is None:
                continue
            save_raw(f"careers_{site}_{urlparse(url).path.split('/')[2]}.html", str(s))
            secs = parse_career_page(s)
            print(f"[진로] {dept} {url}: {len(secs) - 1}개 항목")
            rows += [{"dept": dept, "source": "학과 진로 페이지", "source_url": url, **x} for x in secs]

    # IT융합대학 학과 소개 페이지에서 학과별 진로 요약 보완
    s = soup_of(IT_COLLEGE_DEPT_PAGE)
    if s is not None:
        save_raw("careers_itc.html", str(s))
        text = clean(_content_root(s).get_text(" "))
        for dept in DEPTS:
            key = re.escape(dept.replace("공학과", "").replace("학부", ""))
            for m in re.finditer(r"[^.。]*" + key + r"[^.。]*진출[^.。]*[.。]", text):
                rows.append({"dept": dept, "source": "IT융합대학 학과소개", "source_url": IT_COLLEGE_DEPT_PAGE,
                             "section_title": "(진로 요약)", "content": clean(m.group(0))})
    # 자동으로 못 찾은 학과는 IT융합대학 학과소개 페이지에서 확인한 내용으로 보완
    for dept, items in MANUAL_CAREERS.items():
        if not any(r["dept"] == dept for r in rows):
            print(f"[진로] {dept}: 수동 보완 데이터 {len(items)}건 사용 (출처: IT융합대학 학과소개)")
            rows += [{"dept": dept, "source": "IT융합대학 학과소개(수동 보완)",
                      "source_url": IT_COLLEGE_DEPT_PAGE, **x} for x in items]
    df = pd.DataFrame(rows).drop_duplicates(subset=["dept", "section_title", "content"])
    to_db(df, "careers")
    print("  ※ 진로 페이지는 자유 서술형입니다. '(본문 전체)' 행을 기준으로 직무명 목록을 정리해\n"
          "    tracks.careers(트랙별 진출 세부분야)와 합치면 직무 사전으로 쓸 수 있습니다.")

# ---------------------------------------------------------------- 4. 졸업요건
def board_articles(site: str, menu_id: int, keyword: str, max_pages=5) -> list[dict]:
    """학과 공지(K2Web 게시판)에서 제목에 keyword가 들어간 글 목록."""
    s = soup_of(page_url(site, menu_id))
    if s is None:
        return []
    m = None
    for a in s.select("a[href*='artclView.do'], a[href*='artclList.do']"):
        m = re.search(rf"/bbs/{site}/(\d+)/", a["href"])
        if m:
            break
    if not m:
        print(f"  게시판 ID를 찾지 못함: {site}/{menu_id}")
        return []
    bbs = m.group(1)
    found = {}
    for pg in range(1, max_pages + 1):
        lst = soup_of(f"{BASE}/bbs/{site}/{bbs}/artclList.do?page={pg}"
                      f"&srchColumn=sj&srchWrd={keyword}")
        if lst is None:
            break
        links = lst.select("a[href*='artclView.do']")
        if not links:
            break
        for a in links:
            title = clean(a.get_text())
            if keyword in title:
                found[urljoin(BASE, a["href"])] = title
    return [{"url": u, "title": t} for u, t in found.items()]


def download_attachments(article_url: str, folder: Path) -> list[Path]:
    s = soup_of(article_url)
    if s is None:
        return []
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for a in s.select("a[href*='download.do']"):
        name = clean(a.get_text()) or "file"
        name = re.sub(r'[\\/:*?"<>|]', "_", name)
        r = get(urljoin(BASE, a["href"]))
        if r is None:
            continue
        p = folder / name
        p.write_bytes(r.content)
        paths.append(p)
        print(f"    첨부 저장: {p}")
    body = s.select_one(".artclView, .view-con, .artclContents")
    (folder / "본문.txt").write_text(clean(body.get_text(" ")) if body else "", encoding="utf-8")
    return paths


def pdf_tables(path: Path) -> list[pd.DataFrame]:
    import pdfplumber
    dfs = []
    with pdfplumber.open(path) as pdf:
        for i, pg in enumerate(pdf.pages, 1):
            for t in pg.extract_tables():
                if t and len(t) > 1:
                    df = pd.DataFrame(t[1:], columns=[clean(c) or f"col{j}" for j, c in enumerate(t[0])])
                    df.insert(0, "page", i)
                    dfs.append(df)
    return dfs


def crawl_graduation():
    docs = []
    # 학교 공통 졸업요건 페이지
    s = soup_of(f"{BASE}/main_kor/14102/subview.do")
    if s:
        save_raw("graduation_common.html", str(s))
    for dept, info in DEPTS.items():
        for mid in info["notice"]:
            for art in board_articles(info["site"], mid, "졸업"):
                print(f"[졸업] {dept} {art['title']}")
                folder = OUT / "graduation" / info["site"] / re.sub(r"\W+", "_", art["title"])[:60]
                for f in download_attachments(art["url"], folder):
                    docs.append({"dept": dept, "title": art["title"], "file": str(f),
                                 "article_url": art["url"]})
                    if f.suffix.lower() == ".pdf":
                        for k, df in enumerate(pdf_tables(f)):
                            df.to_csv(folder / f"{f.stem}_table{k}.csv", index=False, encoding="utf-8-sig")
    to_db(pd.DataFrame(docs), "graduation_docs")
    print("  ※ HWP 첨부는 한글에서 PDF로 변환 후 pdf_tables()로 표를 뽑거나, 입학연도·영역별 학점을\n"
          "    graduation_requirements_template.csv 형식으로 정리하는 것을 권장합니다(표 구조가 연도마다 다름).")
    tmpl = pd.DataFrame(columns=["admission_year", "dept", "area", "required_credit",
                                 "required_courses", "certification", "source_file"])
    tmpl.to_csv(OUT / "graduation_requirements_template.csv", index=False, encoding="utf-8-sig")


# ---------------------------------------------------------------- 5. 비교과
def crawl_extracurricular():
    rows = []
    for dept, info in DEPTS.items():
        for mid in info.get("extracurricular", []):
            s = soup_of(page_url(info["site"], mid))
            if s:
                save_raw(f"extra_{info['site']}.html", str(s))
                for t in s.select("table"):
                    for tr in t.select("tr")[1:]:
                        cells = [clean(c.get_text(" ")) for c in tr.find_all(["th", "td"])]
                        if cells:
                            rows.append({"dept": dept, "source": "학과 비교과 페이지",
                                         "program": cells[0], "detail": " | ".join(cells[1:])})
        for mid in info["notice"]:
            for art in board_articles(info["site"], mid, "비교과", max_pages=3):
                s = soup_of(art["url"])
                body = s.select_one(".artclView, .view-con, .artclContents") if s else None
                text = clean(body.get_text(" ")) if body else ""
                period = re.search(r"(신청|모집)\s*기간\s*[:：]?\s*([^\n]{5,60})", text)
                rows.append({"dept": dept, "source": "학과 공지", "program": art["title"],
                             "detail": text[:2000],
                             "apply_period": period.group(2) if period else None,
                             "url": art["url"]})
    to_db(pd.DataFrame(rows), "extracurricular")


# ---------------------------------------------------------------- 6. 개설강좌(수동 엑셀 가져오기)
OFFER_COLS = {
    "year": ["개설연도", "년도", "연도"], "semester": ["학기"],
    "course_code": ["교과목번호", "학수번호", "과목코드"], "section": ["분반"],
    "course_name": ["교과목명", "과목명"], "time_room": ["강의시간", "시간", "강의시간/강의실"],
    "limit": ["수강제한", "제한", "수강제한사항", "비고"], "professor": ["담당교수", "교수"],
}


def import_offerings(path: str):
    """수강편람(sugang.sungshin.ac.kr)은 robots.txt로 자동수집을 막고 있어
    직접 내려받은 엑셀/CSV를 표준 형식으로 변환해 DB에 넣습니다."""
    df = pd.read_excel(path) if path.endswith(("xlsx", "xls")) else pd.read_csv(path)
    rename = {}
    for std, cands in OFFER_COLS.items():
        for c in df.columns:
            if clean(str(c)) in cands and std not in rename.values():
                rename[c] = std
                break
    df = df.rename(columns=rename)
    keep = [c for c in OFFER_COLS if c in df.columns]
    print(f"  인식된 컬럼: {keep}  (못 찾은 컬럼은 OFFER_COLS에 원래 이름을 추가하세요)")
    df = df[keep]
    if "course_code" in df:
        df = df[df["course_code"].astype(str).str[:2].isin(
            {i["code_prefix"] for i in DEPTS.values()})]
    to_db(df, "offerings", mode="append")



# ---------------------------------------------------------------- 7. 후처리 (재수집 없이 out/ 데이터 정리)
# 연도별로 학과명이 바뀌어 온 이력 (교육과정 데이터에서 확인)
DEPT_ALIASES = {
    "서비스·디자인공학과": "서비스디자인공학과",
    "정보시스템공학과": "AI융합학부",          # AI융합학부의 전신
    "지식서비스공과대학": "IT융합대학 공통",    # 2022~2024 공통과목(LZ코드)
    "공과대학": "IT융합대학 공통",              # 2025 공통과목
}
COMMON_DEPT = "IT융합대학 공통"


def norm_name(name: str) -> str:
    return re.sub(r"[\s·ㆍ\-_()]", "", str(name)).lower()


def postprocess():
    with sqlite3.connect(DB_PATH) as con:
        tables = set(pd.read_sql("select name from sqlite_master where type='table'", con)["name"])
        cur = pd.read_sql("select * from curriculum", con) if "curriculum" in tables else None
        crs = pd.read_sql("select * from courses", con) if "courses" in tables else None
        car = pd.read_sql("select * from careers", con) if "careers" in tables else None

    for name, df in (("curriculum", cur), ("courses", crs)):
        if df is None:
            continue
        df["open_dept_original"] = df.get("open_dept_original", df["open_dept"])
        df["open_dept"] = df["open_dept_original"].replace(DEPT_ALIASES)
        df["is_target_dept"] = df["open_dept"].isin(TARGET_DEPTS | {COMMON_DEPT})
        to_db(df, name)

    if crs is not None:
        build_course_equivalence(crs)
    if car is not None:
        build_job_dictionary(car)
    build_links()


def build_course_equivalence(crs: pd.DataFrame):
    """연도마다 교과목번호가 바뀐 같은 과목(예: C++프로그래밍 LZ000100 → LC005600/LH003500 ...)을
    과목명 기준으로 묶음. 졸업요건 판정 시 '예전 과목을 들었으면 인정' 근거로 사용.
    ※ 이름이 같아도 실제 동일 과목인지는 학과 공지(대체과목 안내)로 최종 확인 필요."""
    crs = crs.copy()
    crs["name_key"] = crs["course_name"].map(norm_name)
    groups = crs.groupby("name_key")
    rows = []
    for key, g in groups:
        codes = sorted(set(g["course_code"]))
        if len(codes) < 2:
            continue
        gid = "EQ_" + codes[0]
        for _, r in g.drop_duplicates(["course_code", "open_dept"]).iterrows():
            rows.append({"equiv_group": gid, "course_name": r["course_name"],
                         "course_code": r["course_code"], "open_dept": r["open_dept"],
                         "years": ",".join(sorted(set(g[g.course_code == r.course_code]["curriculum_year"].astype(str))))})
    to_db(pd.DataFrame(rows), "course_equivalence")


def build_job_dictionary(car: pd.DataFrame):
    """진로 페이지 → 직무 사전. kind: 직무(job role) / 진출처(organization type)"""
    jobs = []
    secs = car[car["section_title"] != "(본문 전체)"]
    skip = {"진로 현황", "동문들의 사회활동", "졸업 후 진로"}
    for _, r in secs.iterrows():
        dept, title, content = r["dept"], r["section_title"], str(r["content"])
        if title in skip:
            continue
        if "■" in content:                       # 컴퓨터공학과: ■ 분야 - 직무: 설명
            for block in content.split("■")[1:]:
                field, _, rest = block.strip().partition(" - ")
                for item in re.split(r"\s-\s", " - " + rest):
                    name, _, desc = item.strip(" -").partition(":")
                    if name and desc:
                        jobs.append({"dept": dept, "kind": "직무", "field": field.strip(),
                                     "name": name.strip(), "description": desc.strip(), "examples": ""})
        elif content.count(" - ") >= 3:          # 상세 진로 분류: - 유형: 설명 (e.g., 기업들)
            for item in re.split(r"\s-\s", " " + content):
                name, _, desc = item.strip(" -").partition(":")
                ex = re.search(r"\((?:e\.g\.,?\s*)?([^)]*)\)", desc)
                if name and desc:
                    jobs.append({"dept": dept, "kind": "진출처", "field": "",
                                 "name": name.strip(), "description": re.sub(r"\(.*?\)", "", desc).strip(),
                                 "examples": ex.group(1) if ex else ""})
        else:
            kind = "진출처" if re.search(r"기관|기업|연구소|부서|대학원", title) else "직무"
            ex = re.findall(r":\s*([^:]*?등)", content)
            jobs.append({"dept": dept, "kind": kind, "field": "", "name": title,
                         "description": content, "examples": " / ".join(ex)})
    df = pd.DataFrame(jobs).drop_duplicates(subset=["dept", "kind", "name"])
    df.insert(0, "job_id", [f"J{i:03d}" for i in range(1, len(df) + 1)])
    to_db(df, "jobs")


# ---------------------------------------------------------------- 8. 직무 ↔ 트랙 ↔ 과목 연결
JOB_SYNONYMS = {"데이터과학자": "데이터사이언티스트", "서버개발자": "백엔드개발자",
                "시스템디자이너": "제품서비스시스템디자이너", "데이터과학자DATASCIENTIST": "데이터사이언티스트"}
DOMAIN_KEYWORDS = ["AI", "인공지능", "머신러닝", "기계학습", "딥러닝", "심층학습", "데이터", "빅데이터",
                   "클라우드", "네트워크", "서버", "분산", "보안", "정보보호", "해킹", "포렌식", "악성코드",
                   "침해", "IOT", "사물인터넷", "임베디드", "마이크로컨트롤러", "하드웨어", "모바일", "앱",
                   "웹", "프론트", "소프트웨어", "아키텍트", "설계", "품질", "테스트", "데이터베이스", "DB",
                   "UX", "UI", "사용자", "사용성", "서비스", "디자인", "기획", "비즈니스", "마케팅", "콘텐츠",
                   "영상", "비전", "이미지", "그래픽", "게임", "창업", "플랫폼", "운영체제", "시스템",
                   "배포", "DEVOPS", "프로토타이핑", "리서치", "모빌리티", "추천"]


def job_key(name: str) -> str:
    k = re.sub(r"\(.*?\)", "", str(name))
    k = nospace(k).replace("/", "").replace("-", "").upper()
    return JOB_SYNONYMS.get(k, k)


GENERIC_KEYWORDS = {"서비스", "시스템", "소프트웨어", "설계", "사용자", "비즈니스"}
KEYWORD_CANON = {"머신러닝": "기계학습", "딥러닝": "심층학습", "인공지능": "AI",
                 "사물인터넷": "IOT", "정보보호": "보안", "DB": "데이터베이스"}


def _keywords(text: str) -> set[str]:
    t = nospace(text).upper()
    return {KEYWORD_CANON.get(k, k) for k in DOMAIN_KEYWORDS if k in t}


def build_links():
    with sqlite3.connect(DB_PATH) as con:
        have = set(pd.read_sql("select name from sqlite_master where type='table'", con)["name"])
        need = {"courses", "tracks", "track_courses", "track_jobs"}
        if not need <= have:
            print(f"  연결 작업 건너뜀: {need - have} 테이블이 없습니다 (tracks 먼저 실행)")
            return
        crs = pd.read_sql("select * from courses", con)
        trk = pd.read_sql("select * from tracks", con)
        tc = pd.read_sql("select * from track_courses", con)
        tj = pd.read_sql("select * from track_jobs", con)
        jobs = pd.read_sql("select * from jobs", con) if "jobs" in have else pd.DataFrame()
        rm = pd.read_sql("select * from roadmap", con) if "roadmap" in have else pd.DataFrame()

    # 1) 트랙 권장과목 → 교과목번호 (최신 교육과정 기준, 같은 학과 코드 우선)
    import difflib
    latest = crs[crs["curriculum_year"].astype(str) == crs["curriculum_year"].astype(str).max()].copy()
    latest["nkey"] = latest["course_name"].map(lambda x: nospace(x).upper())
    prefix = {d: i["code_prefix"] for d, i in DEPTS.items()}
    codes, methods = [], []
    for _, r in tc.iterrows():
        if isinstance(r.get("course_code"), str) and r["course_code"]:
            codes.append(r["course_code"]); methods.append("표에 기재"); continue
        k = nospace(r["course_name"]).upper()
        cand = latest[latest["nkey"] == k]
        how = "과목명 일치"
        if cand.empty:
            close = difflib.get_close_matches(k, latest["nkey"].unique().tolist(), n=1, cutoff=0.85)
            cand = latest[latest["nkey"].isin(close)]
            how = f"유사 과목명({close[0]})" if close else ""
        if cand.empty:
            codes.append(None); methods.append("미매칭"); continue
        own = cand[cand["course_code"].str.startswith(prefix.get(r["dept"], "??"))]
        codes.append((own if not own.empty else cand)["course_code"].iloc[0]); methods.append(how)
    tc["course_code"], tc["match_method"] = codes, methods
    to_db(tc, "track_courses")
    print(f"  트랙 과목 코드 매칭: {tc.course_code.notna().sum()}/{len(tc)}  (미매칭은 교양·타학과 과목이거나 과목명이 바뀐 경우)")

    # 2) 직무 카탈로그: 진로 페이지 직무 + 트랙/로드맵 직무
    rows = []
    if not jobs.empty:
        for _, j in jobs[jobs["kind"] == "직무"].iterrows():
            rows.append({"job_key": job_key(j["name"]), "job_name": j["name"], "dept": j["dept"],
                         "description": j.get("description") or "", "source": "학과 진로 페이지"})
    for _, j in tj.iterrows():
        rows.append({"job_key": j["job_key"], "job_name": j["job_name"], "dept": j["dept"],
                     "description": j.get("description") or "", "source": j["source"]})
    allj = pd.DataFrame(rows)
    allj["description"] = allj["description"].fillna("")
    cat = (allj.sort_values("description", key=lambda s: s.str.len(), ascending=False)
               .groupby("job_key", as_index=False)
               .agg(job_name=("job_name", "first"), description=("description", "first"),
                    depts=("dept", lambda s: ",".join(sorted(set(s)))),
                    sources=("source", lambda s: ",".join(sorted(set(s))))))
    cat.insert(0, "job_id", [f"J{i:03d}" for i in range(1, len(cat) + 1)])
    to_db(cat, "job_catalog")

    # 3) 직무 ↔ 트랙: 명시 연결(트랙 페이지에 직무명이 있음) + 추정 연결(키워드)
    links = [{"job_key": r["job_key"], "dept": r["dept"], "track_key": r["track_key"],
              "track_name": r["track_name"], "link_type": "명시", "score": None, "evidence": r["source"]}
             for _, r in tj.iterrows()]
    prof = {}
    for _, t in trk.iterrows():
        names = " ".join(tc[(tc.dept == t["dept"]) & (tc.track_key == t["track_key"])]["course_name"])
        extra = ""
        if not rm.empty:
            m = rm[(rm.dept == t["dept"]) & (rm.track_key == t["track_key"])]
            extra = " ".join(m.fillna("").astype(str).values.ravel())
        text = " ".join(str(t.get(c) or "") for c in ("track_name", "track_desc", "competency", "careers"))
        prof[(t["dept"], t["track_key"], t["track_name"])] = _keywords(text + " " + names + " " + extra)
    linked = {l["job_key"] for l in links}
    for _, j in cat[~cat["job_key"].isin(linked)].iterrows():
        jk_name, jk_desc = _keywords(j["job_name"]), _keywords(j["description"])
        scored = []
        for (dept, tk, tn), kw in prof.items():
            spec_name = (jk_name - GENERIC_KEYWORDS) & kw
            score = (2 * len(spec_name) + 0.5 * len(jk_name & GENERIC_KEYWORDS & kw)
                     + len((jk_desc - jk_name - GENERIC_KEYWORDS) & kw))
            # 직무명의 구체적 키워드가 겹치거나, 직무 설명의 키워드가 3개 이상 겹칠 때만 연결
            if (spec_name and score >= 2) or score >= 3:
                scored.append((score, dept, tk, tn, sorted((jk_name | jk_desc) & kw)))
        for score, dept, tk, tn, ev in sorted(scored, reverse=True)[:3]:
            links.append({"job_key": j["job_key"], "dept": dept, "track_key": tk, "track_name": tn,
                          "link_type": "추정", "score": score, "evidence": "공통 키워드: " + ", ".join(ev)})
    jt = pd.DataFrame(links).drop_duplicates(subset=["job_key", "dept", "track_key"])
    official = trk.set_index(["dept", "track_key"])["track_name"].to_dict()
    jt["track_name"] = [official.get((d, k), n) for d, k, n in zip(jt.dept, jt.track_key, jt.track_name)]
    jt = jt.merge(cat[["job_key", "job_id", "job_name"]], on="job_key", how="left")
    to_db(jt, "job_track")
    n_un = (~cat["job_key"].isin(jt["job_key"])).sum()
    print(f"  직무 {len(cat)}개 / 트랙 연결 {len(jt)}건 (명시 {(jt.link_type=='명시').sum()}, 추정 {(jt.link_type=='추정').sum()}), 연결 안 된 직무 {n_un}개")


# ---------------------------------------------------------------- 9. 졸업요건 (졸업가이드 PDF에서 정리한 데이터)
def import_graduation(folder: str = "data"):
    """data/ 폴더의 졸업요건 CSV 3종을 DB에 넣음.
    출처: 2025학년도 졸업가이드(2026.1.) — 새 가이드가 나오면 CSV만 고치면 됨"""
    for name in ("graduation_requirements", "graduation_required_courses", "graduation_rules"):
        p = Path(folder) / f"{name}.csv"
        if not p.exists():
            print(f"  {p} 파일이 없습니다. data 폴더를 crawler.py 옆에 두세요.")
            continue
        df = pd.read_csv(p)
        with sqlite3.connect(DB_PATH) as con:
            df.to_sql(name, con, if_exists="replace", index=False)
        print(f"  → {name}: {len(df)}행 DB 저장")


# ---------------------------------------------------------------- 10. 최종 정리본 내보내기
FINAL = Path("final")
EXPORT_SPEC = [
    # (테이블, 시트명, 설명, [(컬럼, 설명), ...])
    ("courses", "교과목", "교과목 마스터. 교육과정 연도 × 교과목번호당 1행", [
        ("curriculum_year", "교육과정 적용 연도"), ("course_code", "교과목번호"),
        ("course_name", "교과목명"), ("credit", "학점"), ("completion_type", "이수구분(핵심전공/심화전공)"),
        ("cycle", "개설주기(매년/짝수 등)"), ("semester", "개설학기"), ("grade", "권장 학년"),
        ("open_dept", "개설학과(현재 이름으로 통일)"), ("open_dept_original", "개설학과(해당 연도 원래 이름)"),
        ("major", "AI융합학부 세부전공(AI/지능형시스템)"), ("recognized_for", "전공인정 대상 전공"),
        ("has_description", "교과목 해설 확보 여부")]),
    ("curriculum", "학과별편성", "학과 홈페이지 교육과정 표 원형(같은 과목이 전공인정 대상별로 여러 행)", [
        ("curriculum_year", "교육과정 적용 연도"), ("open_dept", "개설학과"), ("grade", "권장 학년"),
        ("course_code", "교과목번호"), ("course_name", "교과목명"), ("completion_type", "이수구분"),
        ("credit", "학점"), ("cycle", "개설주기"), ("semester", "개설학기"), ("note", "비고(전공인정 등)"),
        ("recognized_for", "전공인정 대상 전공"), ("page_dept", "이 과목이 실린 학과 페이지")]),
    ("course_descriptions", "교과목해설", "교과목 해설(NCS 태깅용). 과목당 1행", [
        ("course_code", "교과목번호"), ("course_name", "교과목명"), ("description", "해설"),
        ("student_note", "학생 안내"), ("has_description", "해설 존재 여부"),
        ("curriculum_year", "해설을 가져온 교육과정 연도"), ("source_url", "출처")]),
    ("course_equivalence", "동일과목", "연도별로 번호가 바뀐 같은 이름의 과목 묶음(졸업요건 판정 시 대체 인정 근거)", [
        ("equiv_group", "동일과목 그룹 ID"), ("course_name", "교과목명"), ("course_code", "교과목번호"),
        ("open_dept", "개설학과"), ("years", "해당 번호가 쓰인 교육과정 연도")]),
    ("tracks", "트랙", "학과별 진로트랙", [
        ("dept", "학과"), ("track_name", "트랙명"), ("track_desc", "트랙 설명"),
        ("competency", "관련 전공능력"), ("careers", "진출 세부분야(원문)"), ("source_url", "출처")]),
    ("track_courses", "트랙과목", "트랙별 권장 교과목", [
        ("dept", "학과"), ("track_name", "트랙명"), ("year_level", "권장 학년"), ("semester", "개설학기"),
        ("area", "영역(전공/교양)"), ("course_code", "교과목번호(교육과정과 매칭)"), ("course_name", "교과목명"),
        ("credit", "학점"), ("selection_rule", "선택 이수 규칙"), ("note", "인정/폐지 안내"),
        ("alt_code", "대체 인정 교과목번호"), ("discontinued", "폐지 과목 여부"), ("match_method", "번호 매칭 방법")]),
    ("roadmap", "로드맵", "학과 교육과정 로드맵(트랙별 학년 추천과목·관련 직업)", [
        ("dept", "학과"), ("track_name", "트랙(진로 분야)"), ("competency", "전공능력"),
        ("y1", "1학년 추천"), ("y2", "2학년 추천"), ("y3", "3학년 추천"), ("y4", "4학년 추천"),
        ("other_courses", "타전공/교양 추천"), ("core_competency", "6대 핵심역량"), ("related_jobs", "관련 직업(원문)")]),
    ("job_catalog", "직무", "직무 사전(학과 진로 페이지 + 트랙/로드맵에서 추출)", [
        ("job_id", "직무 ID"), ("job_name", "직무명"), ("description", "직무 설명"),
        ("depts", "관련 학과"), ("sources", "출처 종류")]),
    ("job_track", "직무-트랙", "직무와 트랙 연결. 명시=학교 페이지에 기재, 추정=키워드 기반(검토 필요)", [
        ("job_id", "직무 ID"), ("job_name", "직무명"), ("dept", "학과"), ("track_name", "트랙명"),
        ("link_type", "연결 방식(명시/추정)"), ("needs_review", "검토 필요 여부"), ("score", "추정 점수"),
        ("evidence", "근거")]),
    ("graduation_requirements", "졸업요건", "입학연도·학과별 졸업 이수학점(졸업가이드 2026.1.)", [
        ("admission_year", "입학연도(교육과정 적용연도)"), ("dept", "학과(현재 이름)"),
        ("dept_original", "학과(입학 당시 이름)"), ("total_credits", "졸업학점"),
        ("ge_common", "공통교양"), ("ge_core", "핵심교양"), ("ge_career", "진로소양"), ("ge_total", "교양 계"),
        ("ge_core_areas", "핵심교양 최소 영역 수"), ("major_core", "전공 핵심"), ("major_adv", "전공 심화"),
        ("major_total", "전공 계"), ("deep_core", "전공심화과정 핵심"), ("deep_adv", "전공심화과정 심화"),
        ("deep_total", "전공심화과정 계"), ("minor_total", "부전공"), ("double_core", "복수전공 핵심"),
        ("double_adv", "복수전공 심화"), ("double_total", "복수전공 계"), ("min_gpa", "최소 평점"),
        ("min_semesters", "최소 등록 학기"), ("thesis", "졸업논문 등")]),
    ("graduation_required_courses", "졸업필수과목", "입학연도·학과별 교양 지정 필수과목", [
        ("admission_year", "입학연도"), ("dept", "학과"), ("category", "이수구분"), ("area", "영역"),
        ("course_name", "과목명"), ("credit", "학점")]),
    ("graduation_rules", "졸업규칙", "수치로 표현하기 어려운 졸업 규칙", [
        ("dept_scope", "적용 학과"), ("from_year", "적용 시작 학번"), ("to_year", "적용 종료 학번"),
        ("rule", "규칙"), ("page", "졸업가이드 쪽")]),
]


def _tidy(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].map(lambda v: clean(v) if isinstance(v, str) else v)
            df[c] = df[c].replace({"": None, "nan": None, "None": None})
    for c in ("credit", "grade", "year_level", "curriculum_year", "admission_year"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
    return df


def export_final():
    with sqlite3.connect(DB_PATH) as con:
        have = set(pd.read_sql("select name from sqlite_master where type='table'", con)["name"])
        tables = {t: pd.read_sql(f"select * from {t}", con) for t, *_ in EXPORT_SPEC if t in have}

    # 보강: 해설 여부를 교과목에, 공식 과목명을 트랙과목에
    if "courses" in tables and "course_descriptions" in tables:
        d = tables["course_descriptions"]
        has = d.set_index("course_code")["has_description"].astype(str).str.lower().isin(["1", "true"])
        tables["courses"]["has_description"] = tables["courses"]["course_code"].map(has).fillna(False)
    if "track_courses" in tables and "courses" in tables:
        name_of = tables["courses"].drop_duplicates("course_code", keep="last").set_index("course_code")["course_name"]
        tc = tables["track_courses"]
        tc["course_name"] = [name_of.get(c, n) if isinstance(c, str) else n
                             for c, n in zip(tc["course_code"], tc["course_name"])]
        # 창업트랙처럼 '총 18학점 중 6개 선택' 표는 학점 칸이 병합돼 있어 과목 학점으로 교체
        credit_of = tables["courses"].drop_duplicates("course_code", keep="last").set_index("course_code")["credit"]
        grouped = tc["selection_rule"].notna() if "selection_rule" in tc else pd.Series(False, index=tc.index)
        tc["credit"] = tc["credit"].astype(object)
        tc.loc[grouped, "credit"] = [credit_of.get(c) if isinstance(c, str) else None
                                     for c in tc.loc[grouped, "course_code"]]
    if "job_track" in tables:
        tables["job_track"]["needs_review"] = tables["job_track"]["link_type"] == "추정"
    if "curriculum" in tables and "open_dept_original" not in tables["curriculum"]:
        tables["curriculum"]["open_dept"] = tables["curriculum"]["open_dept"].replace(DEPT_ALIASES)

    FINAL.mkdir(exist_ok=True)
    out, dictionary, summary = {}, [], []
    for t, sheet, desc, cols in EXPORT_SPEC:
        if t not in tables:
            print(f"  (건너뜀) {t} 테이블 없음")
            continue
        df = tables[t]
        keep = [c for c, _ in cols if c in df.columns]
        df = _tidy(df[keep]).drop_duplicates()
        sort_cols = [c for c in ("curriculum_year", "admission_year", "dept", "open_dept", "track_name",
                                 "grade", "year_level", "semester", "course_code", "job_id") if c in df.columns]
        df = df.sort_values(sort_cols, na_position="last").reset_index(drop=True)
        out[sheet] = df
        df.to_csv(FINAL / f"{t}.csv", index=False, encoding="utf-8-sig")
        summary.append({"시트": sheet, "파일": f"{t}.csv", "행 수": len(df), "내용": desc})
        dictionary += [{"시트": sheet, "컬럼": c, "설명": d} for c, d in cols if c in keep]

    # 확인이 필요한 항목
    gaps = []
    if "교과목해설" in out:
        n = (~out["교과목해설"]["has_description"].astype(bool)).sum()
        gaps.append(("교과목해설", f"해설 없는 과목 {n}개", "학교 사이트에 해설 미등록 → 과목명·트랙 정보로 보완"))
    if "트랙과목" in out:
        n = out["트랙과목"]["course_code"].isna().sum()
        gaps.append(("트랙과목", f"교과목번호 미매칭 {n}개", "타 학부·교양 과목이거나 과목명 변경"))
    if "직무-트랙" in out:
        n = out["직무-트랙"]["needs_review"].sum()
        gaps.append(("직무-트랙", f"추정 연결 {n}건", "needs_review=True 행 검토 후 수정/삭제"))
    gaps += [("개설강좌", "미수집", "수강편람 robots.txt 차단 → 엑셀 수동 입력(import-offerings)"),
             ("강의계획서", "미수집", "포털 로그인 필요"),
             ("졸업요건", "2026학번 없음", "2025학년도 졸업가이드 기준. 새 가이드 발행 시 data/ CSV 갱신"),
             ("졸업요건", "교직과정 학점 제외", "필요 시 졸업가이드 원문 표 확인 후 추가")]

    path = FINAL / "성신여대_IT융합대학_교과DB.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as w:
        pd.DataFrame(summary).to_excel(w, sheet_name="요약", index=False)
        pd.DataFrame(gaps, columns=["대상", "현황", "조치"]).to_excel(w, sheet_name="확인필요", index=False)
        pd.DataFrame(dictionary).to_excel(w, sheet_name="데이터사전", index=False)
        for sheet, df in out.items():
            df.to_excel(w, sheet_name=sheet, index=False)
    _style_workbook(path)
    print(f"  → 최종 정리본: {path} (시트 {len(out) + 3}개), CSV {len(out)}개")


def _style_workbook(path: Path):
    from openpyxl import load_workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = load_workbook(path)
    head_fill = PatternFill("solid", start_color="DDE4F0")
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                cell.font = Font(name="Arial", size=10, bold=cell.row == 1)
                cell.alignment = Alignment(vertical="top", wrap_text=cell.row > 1 and len(str(cell.value or "")) > 60)
        for cell in ws[1]:
            cell.fill = head_fill
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for col in ws.columns:
            width = max(len(str(c.value or "")) for c in list(col)[:200])
            ws.column_dimensions[col[0].column_letter].width = min(max(8, width * 1.3), 60)
    wb.save(path)

# ---------------------------------------------------------------- main
if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("curriculum", "all"):
        yrs = [a for a in sys.argv[2:] if a.isdigit()] if cmd == "curriculum" else None
        crawl_curriculum(yrs or None)
    if cmd == "curriculum-browser":
        crawl_curriculum_browser()
    if cmd in ("tracks", "all"):
        crawl_tracks()
    if cmd in ("careers", "all"):
        crawl_careers()
    if cmd in ("graduation", "all"):
        crawl_graduation()
    if cmd == "extracurricular":   # 비교과는 범위에서 제외 → all 실행 시 수집하지 않음
        crawl_extracurricular()
    if cmd in ("postprocess", "all"):
        postprocess()
    if cmd == "export":
        export_final()
    if cmd == "import-graduation":
        import_graduation()
    if cmd == "import-offerings":
        import_offerings(sys.argv[2])
    print("완료. 결과는 out/ 폴더와 out/sungshin.db를 확인하세요.")
