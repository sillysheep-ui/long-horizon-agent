"""代理标注：用第二个模型按人工 5 分制给校准清单打分。

用途：在没有人工标注时，估计裁判是否系统性偏松。
**这不是人工金标准**：标注者是模型（默认 deepseek-chat），只用于内部一致性检查，
不能对外宣称“人工校准”或“kappa=…”。

用法：
    python3 scripts/proxy_label.py \
        --review results/calibration/20261126-50/review/review.csv \
        --out results/calibration/20261126-50/review/review_proxy.csv
"""

import argparse
import asyncio
import csv
import json
import os
from pathlib import Path

from openai import AsyncOpenAI

SYSTEM = """你是严格的旅行行程评审。按 1-5 分打分，只在 1/2/3/4/5 中选一个：
5=很好：完整覆盖请求、时间合理、餐食住宿齐全、地点距离合理、无编造；
4=好：有小瑕疵但不影响出行；
3=一般：能出行但明显缺项（如少一顿饭、某天过满）；
2=勉强：关键约束缺失或时间明显冲突；
1=不可用：没完成请求或大量编造。
硬检查失败、裁判标记编造、住宿缺失、缺午餐/晚餐、单日过满，都要扣分。
只输出 JSON：{"score": 4, "reason": "不超过60字"}"""


async def label_one(client: AsyncOpenAI, model: str, row: dict, sem: asyncio.Semaphore) -> tuple[int | None, str]:
    async with sem:
        prompt = (f"用户需求：{row['query']}\n城市：{row['city']}；天数：{row['days']}；"
                  f"难度：{row['difficulty']}\n硬检查未过项：{row['hard_checks']}\n"
                  f"裁判 rubric：{row['judge_rubric']}；裁判未过项：{row['judge_failed']}；"
                  f"裁判标编造：{row['judge_fabrication']}\n行程：{row['itinerary']}\n请打分。")
        for attempt in range(3):
            try:
                response = await client.chat.completions.create(
                    model=model,
                    messages=[{"role": "system", "content": SYSTEM},
                              {"role": "user", "content": prompt}],
                    temperature=0, max_tokens=200,
                )
                text = response.choices[0].message.content or ""
                start, end = text.find("{"), text.rfind("}")
                data = json.loads(text[start:end + 1])
                score = int(data["score"])
                if 1 <= score <= 5:
                    return score, str(data.get("reason", ""))[:80]
            except (ValueError, KeyError, TypeError, json.JSONDecodeError, OSError) as error:
                if attempt == 2:
                    return None, f"error: {str(error)[:60]}"
                await asyncio.sleep(1 + attempt)
        return None, "error"


async def run(review: Path, out: Path, model: str, concurrency: int) -> None:
    rows = list(csv.DictReader(review.open()))
    client = AsyncOpenAI(base_url=os.environ.get("OPENAI_BASE_URL"),
                         api_key=os.environ.get("OPENAI_API_KEY"), timeout=90)
    sem = asyncio.Semaphore(concurrency)
    results = await asyncio.gather(*(label_one(client, model, row, sem) for row in rows))
    for row, (score, reason) in zip(rows, results, strict=False):
        row["human_score"] = "" if score is None else str(score)
        row["human_note"] = f"proxy:{model} {reason}"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    scores = [int(row["human_score"]) for row in rows if row["human_score"]]
    print(f"标注 {len(scores)}/{len(rows)} 条；分布 "
          f"{ {score: scores.count(score) for score in range(1, 6)} }")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--review", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default=os.environ.get("PROXY_MODEL", "deepseek-chat"))
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    asyncio.run(run(Path(args.review), Path(args.out), args.model, args.concurrency))


if __name__ == "__main__":
    main()
