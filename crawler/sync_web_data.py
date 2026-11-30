"""clean/ 폴더의 최신 데이터를 웹 사이트(docs/data)로 복사합니다.
실행: crawler 폴더에서  python sync_web_data.py
"""
import shutil
from pathlib import Path

SRC = Path("clean")
DST = Path("..") / "docs" / "data"
FILES = ["course_features.csv", "department.csv", "job.csv", "job_dept.csv", "job_track.csv", "track.csv"]

for f in FILES:
    if not (SRC / f).exists():
        print(f"  {SRC / f} 파일이 없습니다. 먼저 python build_clean_db.py 를 실행하세요.")
        continue
    shutil.copy2(SRC / f, DST / f)
    print(f"  → {DST / f}")
print("완료. 웹 데이터가 갱신됐어요. git add/commit/push 로 올리면 사이트에 반영됩니다.")
