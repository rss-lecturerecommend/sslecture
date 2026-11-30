"""
K-MOOC 강좌 중 4개 학과(AI융합학부, 컴퓨터공학과, 융합보안공학과, 서비스디자인공학과)와 관련된 강좌만 골라냄

입력: out/kmooc_courses.csv  (kmooc_collector.py collect 결과)
출력: out/kmooc_dept_courses.csv     학과 관련 강좌 전체 (검토용, 관련 학과·근거 키워드 포함)
      out/kmooc_excluded_sample.csv  제외된 강좌 중 공학·디자인 분류 (잘못 빠진 게 없는지 검토용)
      ../docs/data/kmooc_courses.csv 사이트용 (운영 중·개설 예정 강좌, 예시 역량 태그)
실행: crawler 폴더에서  python kmooc_filter.py
"""
import re
import time
from pathlib import Path

import pandas as pd

SRC = Path("out") / "kmooc_courses.csv"
OUT = Path("out")
WEB = Path("..") / "docs" / "data" / "kmooc_courses.csv"

# 학과별 키워드. 강좌명에 있으면 관련(강), 소개에만 있으면 기술 분류 강좌일 때만 관련(약)
DEPT_KEYWORDS = {
    "AI융합학부": ["인공지능", r"\bAI\b", "머신러닝", "기계학습", "딥러닝", "심층학습", "신경망", "데이터 ?과학",
               "데이터 ?사이언스", "빅데이터", "데이터 ?분석", "컴퓨터 ?비전", "자연어", "강화학습", "생성형",
               "챗 ?GPT", "ChatGPT", "LLM", "IoT", "사물인터넷", "임베디드", "로봇", "자율 ?주행", "메타버스",
               "센서", "아두이노", "라즈베리", "디지털 ?트윈", "드론"],
    "컴퓨터공학과": ["프로그래밍", "파이썬", "Python", "자바", r"\bJava\b", "C ?언어", r"C\+\+", "코딩", "알고리즘",
               "자료구조", "소프트웨어", "운영체제", "컴퓨터 ?구조", "네트워크", "데이터베이스", r"\bSQL\b",
               "클라우드", r"웹 ?(개발|프로그래밍|프론트|서비스)", "앱 ?개발", "모바일 ?(앱|프로그래밍)", "컴파일러",
               "오픈소스", "리눅스", "블록체인", "컴퓨터 ?과학", "컴퓨팅", "개발자"],
    "융합보안공학과": ["보안", "해킹", "암호", "포렌식", "개인정보", "정보보호", "사이버", "침해", "악성코드",
                "블록체인", "디지털 ?범죄"],
    "서비스디자인공학과": [r"\bUX\b", r"\bUI\b", "사용자 ?경험", "서비스 ?디자인", "디자인 ?씽킹", "디자인 ?사고",
                  "인터랙션", r"\bHCI\b", "프로토타이핑", "서비스 ?기획", "디지털 ?마케팅", "창업", "스타트업",
                  "비즈니스 ?모델", "디지털 ?콘텐츠", "3D ?모델링", r"\bVR\b", r"\bAR\b", "가상현실", "증강현실",
                  "디지털 ?전환", "플랫폼 ?(비즈니스|서비스)", "고객 ?경험"],
}
TECH_CATS = {"컴퓨터 · 통신", "전기 · 전자", "융 · 복합", "산업", "수학 · 물리 · 천문 · 지리", "기타"}
DESIGN_BIZ_CATS = {"디자인", "응용예술", "경영 · 경제"}      # 서비스디자인공학과와 가까운 분류
# 혼자서는 근거가 약한 키워드: 기술 분류 강좌가 아니면 다른 키워드와 함께 나와야 인정
WEAK = {"네트워크", "사이버", "컴퓨팅", "센서", "로봇", "드론", "소프트웨어", "창업", "스타트업"}
# 교양 특강 시리즈·자막/더빙 강좌 등 강좌명에 AI가 들어가도 주제가 다른 경우
EXCLUDE_TITLE = r"AI ?더빙|\(수어\)|tvN|놀라운 증명|위대한 수업|차이나는 클라스|세대별 교양"

COMP_KEYWORDS = {   # 사이트의 example_ncs_competency.csv와 같은 ID (예시 태그)
    "K01": ["프로그래밍", "파이썬", "Python", "코딩", "자바", "C언어", "C++"], "K02": ["자료구조", "알고리즘"],
    "K03": ["데이터베이스", "SQL"], "K04": ["인공지능", "AI", "머신러닝", "딥러닝", "기계학습", "신경망"],
    "K05": ["빅데이터", "데이터 분석", "데이터분석", "통계", "데이터 과학", "데이터과학"], "K06": ["비전", "영상", "이미지"],
    "K07": ["자연어", "언어모델", "챗GPT", "ChatGPT", "LLM"], "K08": ["클라우드", "서버", "운영체제", "리눅스"],
    "K09": ["네트워크", "통신"], "K10": ["보안", "해킹", "암호"], "K11": ["포렌식", "침해", "사이버 범죄", "디지털 범죄"],
    "K12": ["개인정보", "정보보호"], "K13": ["IoT", "사물인터넷", "임베디드", "아두이노", "로봇", "드론", "센서"],
    "K14": ["UX", "사용자 경험", "사용성", "HCI"], "K15": ["기획", "창업", "스타트업", "비즈니스", "마케팅"],
    "K16": ["디자인", "UI", "메타버스", "콘텐츠", "VR", "가상현실"], "K17": ["웹", "앱", "모바일", "프론트엔드"],
    "K18": ["소프트웨어 공학", "소프트웨어공학", "설계", "테스트", "오픈소스"],
}


def hits(text: str, pats: list[str]) -> list[str]:
    out = []
    for p in pats:
        m = re.search(p, text, flags=re.I)
        if m:
            out.append(m.group(0))
    return out


def to_date(v):
    try:
        return pd.to_datetime(int(float(v)), unit="s", utc=True).tz_convert("Asia/Seoul").strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return str(v)[:10] if isinstance(v, str) else None


def main():
    k = pd.read_csv(SRC)
    now = time.time()
    rows = []
    for _, r in k.iterrows():
        title, summ = str(r.title), str(r.summary) if isinstance(r.summary, str) else ""
        if re.search(EXCLUDE_TITLE, title, flags=re.I):
            continue
        cat = r.category2
        depts, kws = [], []
        for d, pats in DEPT_KEYWORDS.items():
            t, s = hits(title, pats), hits(summ, pats)
            strong_t = [x for x in t if x not in WEAK]
            if cat in TECH_CATS:
                ok = bool(t) or len(set(s)) >= 2          # 기술 분류: 강좌명 1개 또는 소개 2개
            elif cat in DESIGN_BIZ_CATS:
                ok = bool(t) and (bool(strong_t) or len(set(t + s)) >= 2)
            else:                                          # 인문·사회·의약·교육 등: 강좌명 + 소개로 한 번 더 확인
                ok = bool(strong_t) and len(set(t + s)) >= 2
            if ok:
                depts.append(d)
                kws += t + s
        if not depts:
            continue
        rows.append({**r.to_dict(), "related_depts": ", ".join(depts),
                     "matched_keywords": ", ".join(dict.fromkeys(kws)),
                     "match_in": "강좌명" if any(hits(title, DEPT_KEYWORDS[d]) for d in depts) else "소개"})
    sel = pd.DataFrame(rows)
    for c in ("start", "end", "enroll_start", "enroll_end"):
        sel[c + "_date"] = sel[c].map(to_date)
    sel["status"] = sel.apply(lambda r: "개설 예정" if r.start > now else ("운영 중" if r.end >= now else "종료"), axis=1)

    # 같은 강좌가 학기마다 다시 열린 경우 → 가장 최근 회차만 남기고 개설 횟수 기록
    sel["key"] = sel.title.str.replace(r"\s|\(.*?\)|\[.*?\]", "", regex=True) + "|" + sel.org
    sel["runs"] = sel.groupby("key")["course_id"].transform("count")
    latest = sel.sort_values("start").drop_duplicates("key", keep="last").drop(columns="key")

    cols = ["course_id", "title", "org", "professor", "category1", "category2", "related_depts", "matched_keywords",
            "match_in", "status", "start_date", "end_date", "enroll_start_date", "enroll_end_date", "weeks", "hours",
            "runs", "rating", "url", "summary"]
    latest = latest[cols].sort_values(["status", "related_depts", "title"])
    latest.to_csv(OUT / "kmooc_dept_courses.csv", index=False, encoding="utf-8-sig")

    excluded = k[~k.course_id.isin(sel.course_id) & k.category2.isin(TECH_CATS)]
    excluded[["course_id", "title", "org", "category1", "category2"]].drop_duplicates("title") \
        .to_csv(OUT / "kmooc_excluded_sample.csv", index=False, encoding="utf-8-sig")

    web = latest[latest.status != "종료"].copy()
    text = web.title + " " + web.summary.fillna("")
    web["competency_ids"] = text.map(lambda t: "|".join([c for c, ws in COMP_KEYWORDS.items()
                                                        if any(w.lower() in t.lower() for w in ws)][:4]))
    web = web[web.competency_ids != ""]
    out = pd.DataFrame({"course_id": web.course_id, "title": web.title, "org": web.org,
                        "weeks": pd.to_numeric(web.weeks, errors="coerce").astype("Int64"), "level": "",
                        "competency_ids": web.competency_ids, "url": web.url, "start": web.start_date,
                        "end": web.end_date, "enroll_start": web.enroll_start_date, "enroll_end": web.enroll_end_date,
                        "related_depts": web.related_depts})
    if WEB.parent.exists():
        out.to_csv(WEB, index=False, encoding="utf-8-sig")

    print(f"전체 {len(k)}개(회차 포함) → 학과 관련 {len(sel)}개 → 중복 회차 정리 {len(latest)}개")
    print(latest.status.value_counts().to_string())
    for d in DEPT_KEYWORDS:
        print(f"  {d}: {latest.related_depts.str.contains(d).sum()}개")
    print(f"사이트용(운영 중·개설 예정, 역량 태그 있음): {len(out)}개 → {WEB}")


if __name__ == "__main__":
    main()
