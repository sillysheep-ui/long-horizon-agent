"""用第二个模型按同一套 10 条 rubric 独立复核，检验裁判的逐条一致性。

用途：判断 rubric 裁判是“系统性偏松”，还是“均值对、逐条噪声大”。
**这不是人工金标准**：标注者是模型，只用于内部一致性检查。

用法：
    python3 scripts/proxy_rubric.py \
        --records results/calibration/20261126-50/records.json \
        --out results/calibration/20261126-50/review/review_proxy_rubric.csv
"""

import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path

from openai import AsyncOpenAI

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.product_judge import CRITERIA  # noqa: E402


def itinerary(result: dict) -> str:
    lines: list[str] = []
    for day in result.get("days") or []:
        lines.append(f"第{day.get('day')}天 {day.get('city', '')} {day.get('title', '')}")
        for activity in day.get("activities") or []:
            lines.append(f"  {activity.get('start', '')} {activity.get('title', '')}"
                         f"（{activity.get('duration', '')}）{activity.get('description', '')}")
        for meal in day.get("meals") or []:
            lines.append(f"  餐 {meal.get('start', '')} {meal.get('title', '')}"
                         f"（{meal.get('duration', '')}）")
    return "\n".join(lines)


def system_prompt() -> str:
    checklist = "\n".join(f"{item['id']} {item['text']}" for item in CRITERIA)
    return ("你是旅行行程评审。只根据给定需求和行程判断，不补充外部知识。\n"
            "逐条回答下面 10 个问题，每条 pass=true/false，并用一句话说明理由（不超过 40 字），"
            "理由必须引用行程原句或数字。\n清单：\n" + checklist + "\n"
            '只输出 JSON：{"criteria": {"c1": {"pass": true, "reason": "…"}}}')


async def annotate_one(client: AsyncOpenAI, model: str, record: dict, sem: asyncio.Semaphore):
    async with sem:
        prompt = f"用户需求：{record['query']}\n行程：\n{itinerary(record.get('result') or {})}"
        for attempt in range(3):
            try:
                response = await client.chat.completions.create(
                    model=model,
                    messages=[{"role": "system", "content": system_prompt()},
                              {"role": "user", "content": prompt}],
                    temperature=0, max_tokens=900,
                )
                text = response.choices[0].message.content or ""
                data = json.loads(text[text.find("{"):text.rfind("}") + 1])
                criteria = data.get("criteria") or {}
                missing = [item["id"] for item in CRITERIA if item["id"] not in criteria]
                if len(missing) > 2:
                    raise ValueError(f"missing {missing}")
                passed = [1 for item in CRITERIA
                          if (criteria.get(item["id"]) or {}).get("pass") is True]
                fabrication = (criteria.get("b2") or {}).get("pass") is False
                reasons = "；".join(f"{item['id']}:{(criteria.get(item['id']) or {}).get('reason', '')[:40]}"
                                    for item in CRITERIA)
                return round(len(passed) / len(CRITERIA), 3), fabrication, reasons
            except (ValueError, KeyError, TypeError, json.JSONDecodeError, OSError) as error:
                if attempt == 2:
                    return None, None, f"error: {str(error)[:80]}"
                await asyncio.sleep(1 + attempt)


async def run(records_path: Path, out_path: Path, model: str, concurrency: int) -> None:
    records = json.loads(records_path.read_text())
    client = AsyncOpenAI(base_url=os.environ.get("OPENAI_BASE_URL"),
                         api_key=os.environ.get("OPENAI_API_KEY"), timeout=120)
    sem = asyncio.Semaphore(concurrency)
    results = await asyncio.gather(*(annotate_one(client, model, record, sem) for record in records))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "proxy_rubric", "proxy_fabrication", "note", "annotator"])
        for record, (score, fabrication, note) in zip(records, results, strict=False):
            writer.writerow([record["id"], "" if score is None else score,
                             fabrication, note, f"proxy:{model}"])
    scores = [score for score, _, _ in results if score is not None]
    print(f"复核 {len(scores)}/{len(records)} 条；均值 "
          f"{round(sum(scores) / len(scores), 3) if scores else None}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default=os.environ.get("PROXY_MODEL", "deepseek-chat"))
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    asyncio.run(run(Path(args.records), Path(args.out), args.model, args.concurrency))


if __name__ == "__main__":
    main()
