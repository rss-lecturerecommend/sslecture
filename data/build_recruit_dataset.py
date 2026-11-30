"""Hugging Face 채용공고 데이터셋을 받아 중복을 제거하고 zstd로 압축 저장한다.

실행: python data/build_recruit_dataset.py   (pip install datasets pandas pyarrow)
"""
from pathlib import Path

from datasets import load_dataset

OUT = Path(__file__).parent / "korean_it_recruit_dedup.parquet"

df = load_dataset("young-cc/korean-it-recruit-dataset", split="train").to_pandas()
df = df.drop_duplicates(["source", "job_id"])  # 같은 공고가 약 5번씩 반복돼 있음
df.to_parquet(OUT, index=False, compression="zstd")
print(f"{OUT.name}: {len(df):,}건")
