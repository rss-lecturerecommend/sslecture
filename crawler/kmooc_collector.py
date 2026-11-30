"""
K-MOOC 강좌 수집 (공공데이터포털 '국가평생교육진흥원_K-MOOC_강좌정보API')

준비
  1. data.go.kr 가입 → 'K-MOOC 강좌정보' 검색 → 활용신청(개발계정, 자동승인)
  2. 마이페이지 → 개발계정 → 일반 인증키(Decoding) 복사
  3. 활용신청한 API 상세 페이지의 '요청주소'가 아래 LIST_URL과 다르면 그 주소로 바꾸기

인증키 넣기 (처음 한 번)
  crawler 폴더에 .env 파일을 만들고 한 줄 적기:  KMOOC_API_KEY=복사한키
  (.env 는 .gitignore에 들어 있어 GitHub에 올라가지 않음)

실행 (crawler 폴더에서)
  python kmooc_collector.py probe     # 응답 구조 확인 → out/kmooc_probe.json
  python kmooc_collector.py collect   # 전체 강좌 수집 → out/kmooc_*.csv, ../docs/data/kmooc_courses.csv

결과
  out/kmooc_raw.csv         API가 준 모든 항목(원본 그대로)
  out/kmooc_courses.csv     필요한 항목만 정리한 전체 강좌
  out/kmooc_it_courses.csv  IT·공학 관련 강좌만
  ../docs/data/kmooc_courses.csv  웹 사이트용 (IT 관련 강좌 + 예시 역량 태그)
"""
import html
import json
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests

LIST_URL = "https://apis.data.go.kr/B552881/kmooc_v2_0/courseList_v2_0"     # 강좌 목록 (요청주소 확인)
DETAIL_URL = "https://apis.data.go.kr/B552881/kmooc_v2_0/courseDetail_v2_0"  # 강좌 상세 (요청주소 확인)
PAGE_SIZE = 100
DELAY = 0.3
OUT = Path("out")
WEB_DATA = Path("..") / "docs" / "data"

# 응답 항목 이름이 버전마다 달라도 찾을 수 있게 후보를 여러 개 둠 (probe 결과를 보고 보완)
FIELDS = {
    "course_id": ["id", "course_id", "courseId", "CourseId", "course_cd"],
    "title": ["name", "course_name", "courseName", "title", "display_name"],
    "org": ["org_name", "orgName", "org", "institution", "university"],
    "professor": ["professor", "teachers", "teacher", "instructor"],
    "category1": ["classfy_name", "classfyName", "classfy", "category", "large_category"],
    "category2": ["middle_classfy_name", "middleClassfyName", "middle_classfy", "sub_category", "middle_category"],
    "start": ["study_start", "studyStart", "start", "course_start"],
    "end": ["study_end", "studyEnd", "end", "course_end"],
    "weeks": ["week", "weeks", "course_week"],
    "hours": ["course_playtime", "playtime", "study_time", "effort"],
    "language": ["language", "lang"],
    "url": ["url", "course_url", "courseUrl"],
    "summary": ["summary", "short_description", "shortDescription", "overview", "course_description", "description"],
    "enroll_start": ["enrollment_start"], "enroll_end": ["enrollment_end"],
    "rating": ["rating"],
}
IT_CATEGORIES = ["공학", "컴퓨터", "정보", "통신", "전기", "전자"]
IT_KEYWORDS = ["인공지능", "AI", "머신러닝", "딥러닝", "데이터", "프로그래밍", "파이썬", "코딩", "소프트웨어",
               "알고리즘", "네트워크", "보안", "해킹", "클라우드", "IoT", "사물인터넷", "블록체인", "메타버스",
               "UX", "UI", "디자인씽킹", "서비스디자인", "웹", "앱", "컴퓨터", "빅데이터", "로봇", "디지털"]

# 예시 NCS 역량 태그 (사이트의 example_ncs_competency.csv와 같은 ID)
COMP_KEYWORDS = {
    "K01": ["프로그래밍", "파이썬", "코딩", "자바", "C언어", "C++"], "K02": ["자료구조", "알고리즘"],
    "K03": ["데이터베이스", "SQL"], "K04": ["인공지능", "AI", "머신러닝", "딥러닝", "기계학습"],
    "K05": ["빅데이터", "데이터 분석", "데이터분석", "통계", "데이터 과학"], "K06": ["비전", "영상", "이미지"],
    "K07": ["자연어", "언어모델", "챗GPT", "ChatGPT"], "K08": ["클라우드", "서버", "운영체제"],
    "K09": ["네트워크", "통신"], "K10": ["보안", "해킹", "암호"], "K11": ["포렌식", "침해", "사이버 범죄"],
    "K12": ["개인정보", "정보보호", "관리체계"], "K13": ["IoT", "사물인터넷", "임베디드", "아두이노", "로봇", "드론"],
    "K14": ["UX", "사용자 경험", "사용성"], "K15": ["기획", "창업", "스타트업", "비즈니스", "마케팅"],
    "K16": ["디자인", "UI", "메타버스", "콘텐츠"], "K17": ["웹", "앱", "모바일", "프론트엔드"],
    "K18": ["소프트웨어 공학", "소프트웨어공학", "설계", "테스트"],
}


KEY_FILE = Path(__file__).with_name(".env")   # 이 파일은 .gitignore로 GitHub에 올라가지 않음


def api_key() -> str:
    """인증키 찾는 순서: crawler/.env 파일 → KMOOC_API_KEY 환경변수"""
    if KEY_FILE.exists():
        for line in KEY_FILE.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("KMOOC_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
                if key:
                    return key
    key = os.environ.get("KMOOC_API_KEY", "").strip()
    if not key:
        sys.exit("인증키가 없습니다. crawler 폴더의 .env 파일에 KMOOC_API_KEY=인증키 를 적어 주세요.")
    return key


def call(page: int, size: int = PAGE_SIZE) -> dict:
    params = {"ServiceKey": api_key(), "Page": page, "Size": size}
    r = requests.get(LIST_URL, params=params, timeout=30)
    if r.status_code != 200:
        sys.exit(f"API 오류 {r.status_code}: {r.text[:300]}")
    try:
        return r.json()
    except ValueError:
        sys.exit(f"JSON이 아닌 응답입니다. 인증키(Decoding 키인지)와 요청주소를 확인하세요.\n{r.text[:500]}")


def call_detail(course_id, org) -> dict:
    params = {"ServiceKey": api_key(), "CourseId": course_id, "Org": org}
    r = requests.get(DETAIL_URL, params=params, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
    data = r.json()
    if isinstance(data, dict):
        for k in ("items", "item", "results", "data"):
            v = data.get(k)
            if isinstance(v, dict):
                return v
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return v[0]
    return data if isinstance(data, dict) else {}


def find_items(data) -> list[dict]:
    """응답 JSON 안에서 강좌 목록(딕셔너리 리스트)을 찾아냄"""
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data
    if isinstance(data, dict):
        for k in ("items", "item", "results", "data", "list", "body", "response"):
            if k in data:
                found = find_items(data[k])
                if found:
                    return found
        for v in data.values():
            found = find_items(v)
            if found:
                return found
    return []


def pick(item: dict, names: list[str]):
    for n in names:
        if n in item and item[n] not in (None, ""):
            v = item[n]
            return ", ".join(map(str, v)) if isinstance(v, list) else v
    return None


def probe():
    OUT.mkdir(exist_ok=True)
    data = call(1, 5)
    (OUT / "kmooc_probe.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    items = find_items(data)
    print("최상위 항목:", list(data.keys()) if isinstance(data, dict) else type(data).__name__)
    print(f"강좌 {len(items)}개를 찾았습니다.")
    if items:
        print("강좌 항목 이름:", list(items[0].keys()))
        miss = [f for f, names in FIELDS.items() if pick(items[0], names) is None]
        print("못 찾은 정리 항목:", miss or "없음")
    print(f"원본 응답 → {OUT / 'kmooc_probe.json'}")
    if items:
        try:
            d = call_detail(items[0].get("id"), items[0].get("org"))
            (OUT / "kmooc_probe_detail.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
            print("\n[상세 API] 항목 이름:", list(d.keys()))
            merged = {**items[0], **d}
            miss = [f for f, names in FIELDS.items() if pick(merged, names) is None]
            print("[상세 API] 목록+상세로도 못 찾은 정리 항목:", miss or "없음")
            print(f"상세 응답 → {OUT / 'kmooc_probe_detail.json'}")
        except Exception as e:
            print(f"\n[상세 API] 호출 실패: {e}\n  상세 API의 요청주소를 확인해 DETAIL_URL을 고쳐 주세요.")


def tags(text: str) -> str:
    t = text.lower()
    return "|".join([k for k, ws in COMP_KEYWORDS.items() if any(w.lower() in t for w in ws)][:4])


def collect():
    OUT.mkdir(exist_ok=True)
    rows, page = [], 1
    while True:
        items = find_items(call(page))
        if not items:
            break
        rows += items
        print(f"  {page}페이지: {len(items)}개 (누적 {len(rows)})")
        if len(items) < PAGE_SIZE:
            break
        page += 1
        time.sleep(DELAY)
    if not rows:
        sys.exit("강좌를 하나도 받지 못했습니다. 먼저 python kmooc_collector.py probe 로 응답을 확인하세요.")

    # 강좌별 상세 정보(분류·소개 등). 중간에 멈춰도 이어서 받도록 받은 것은 캐시에 저장
    cache_path = OUT / "kmooc_detail_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    todo = [r for r in rows if str(r.get("id")) not in cache]
    print(f"상세 정보: {len(rows) - len(todo)}개는 이미 받음, {len(todo)}개 새로 받기 (약 {len(todo) * 0.6 / 60:.0f}분)")
    for i, r in enumerate(todo, 1):
        try:
            cache[str(r.get("id"))] = call_detail(r.get("id"), r.get("org"))
        except Exception as e:
            print(f"  상세 실패 {r.get('id')}: {e}")
        if i % 50 == 0 or i == len(todo):
            cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            print(f"  상세 {i}/{len(todo)}")
        time.sleep(DELAY)
    rows = [{**r, **{k: v for k, v in cache.get(str(r.get("id")), {}).items() if v not in (None, "")}} for r in rows]

    raw = pd.json_normalize(rows)
    raw.to_csv(OUT / "kmooc_raw.csv", index=False, encoding="utf-8-sig")
    clean = pd.DataFrame([{f: pick(r, names) for f, names in FIELDS.items()} for r in rows])
    # 소개글의 HTML 태그·특수문자 정리
    clean["summary"] = clean["summary"].map(
        lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip() if isinstance(s, str) else s)
    clean = clean.drop_duplicates("course_id") if clean["course_id"].notna().any() else clean.drop_duplicates()
    clean.to_csv(OUT / "kmooc_courses.csv", index=False, encoding="utf-8-sig")

    text = (clean["title"].fillna("") + " " + clean["summary"].fillna("")).astype(str)
    cat = (clean["category1"].fillna("") + " " + clean["category2"].fillna("")).astype(str)
    is_it = cat.apply(lambda c: any(w in c for w in IT_CATEGORIES)) | \
            text.apply(lambda t: any(w.lower() in t.lower() for w in IT_KEYWORDS))
    it = clean[is_it].copy()
    it["competency_ids"] = (it["title"].fillna("") + " " + it["summary"].fillna("")).map(tags)
    it.to_csv(OUT / "kmooc_it_courses.csv", index=False, encoding="utf-8-sig")

    web = pd.DataFrame({
        "course_id": it["course_id"], "title": it["title"], "org": it["org"],
        "weeks": pd.to_numeric(it["weeks"], errors="coerce").astype("Int64"),
        "level": "", "competency_ids": it["competency_ids"], "url": it["url"],
        "start": it["start"], "end": it["end"], "enroll_start": it["enroll_start"], "enroll_end": it["enroll_end"],
    })
    web = web[web["competency_ids"] != ""]
    if WEB_DATA.exists():
        web.to_csv(WEB_DATA / "kmooc_courses.csv", index=False, encoding="utf-8-sig")
    print(f"전체 {len(clean)}개 / IT 관련 {len(it)}개 / 역량 태그가 붙은 강좌 {len(web)}개")
    print(f"→ {OUT}/kmooc_raw.csv, kmooc_courses.csv, kmooc_it_courses.csv"
          + (f", {WEB_DATA / 'kmooc_courses.csv'}" if WEB_DATA.exists() else ""))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "probe"
    {"probe": probe, "collect": collect}.get(cmd, probe)()
