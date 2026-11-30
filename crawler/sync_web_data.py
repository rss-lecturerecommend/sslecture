"""clean/ 폴더의 최신 데이터를 사이트로 옮깁니다.
  clean/course_features.csv → data/course_features.csv (과목 원본) → build_web_data.py로 docs/data/courses.csv 생성
  clean/department.csv, track.csv, job_track.csv → docs/data/
실행: crawler 폴더에서  python sync_web_data.py
"""
import shutil
import subprocess
import sys
from pathlib import Path

SRC = Path("clean")
WEB = Path("..") / "docs" / "data"
DATA = Path("data")

if (SRC / "course_features.csv").exists():
    shutil.copy2(SRC / "course_features.csv", DATA / "course_features.csv")
    print(f"  → {DATA / 'course_features.csv'}")
for f in ["department.csv", "track.csv", "job_track.csv"]:
    if (SRC / f).exists():
        shutil.copy2(SRC / f, WEB / f)
        print(f"  → {WEB / f}")
subprocess.run([sys.executable, "build_web_data.py"], check=True)
print("완료. git add/commit/push 로 올리면 사이트에 반영됩니다.")
