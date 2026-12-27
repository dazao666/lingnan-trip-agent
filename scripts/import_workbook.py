# -*- coding: utf-8 -*-
"""把《景点种子库》工作簿导入为网页运行时使用的八城候选数据。

用法（仅导入时需要 openpyxl；网页运行不需要）：
    python scripts/import_workbook.py
    python scripts/import_workbook.py --workbook source/景点种子库(2026-12-26).xlsx

只搬运工作簿已有字段，不补写事实数据。所有城市必须同时具备景点字段、
路线记录，且路线次序连续。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
SEED_SHEET = "景点种子库"
ROUTE_SHEET = "城市游览路线"
SOURCE_SHEET = "数据来源记录"
CITY_KEYS = {
    "深圳": "shenzhen", "广州": "guangzhou", "香港": "hongkong",
    "佛山": "foshan", "珠海": "zhuhai", "惠州": "huizhou",
    "潮州": "chaozhou", "肇庆": "zhaoqing",
}
EXPECTED_FIELDS = ("城市", "景点名称", "推荐理由", "建议游玩时长", "门票信息", "注意事项", "美食推荐", "城市内推荐游览次序", "数据来源（备注）")


def cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def read_table(ws) -> tuple[list[str], list[dict[str, str]]]:
    rows = ws.iter_rows(values_only=True)
    try:
        raw_headers = next(rows)
    except StopIteration:
        return [], []
    headers = [cell_text(h) for h in raw_headers]
    while headers and not headers[-1]:
        headers.pop()
    records: list[dict[str, str]] = []
    for row in rows:
        if not any(cell_text(value) for value in row):
            continue
        records.append({header: cell_text(row[i]) if i < len(row) else "" for i, header in enumerate(headers)})
    return headers, records


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", default=str(ROOT / "source" / "景点种子库(2026-12-26).xlsx"))
    args = parser.parse_args()
    workbook_path = Path(args.workbook)
    if not workbook_path.is_absolute():
        workbook_path = (ROOT / workbook_path).resolve()
    wb = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)
    try:
        headers, rows = read_table(wb[SEED_SHEET])
        for field in EXPECTED_FIELDS:
            if field not in headers:
                raise ValueError(f"景点种子库缺少字段：{field}")
        route_headers, route_rows = read_table(wb[ROUTE_SHEET])
        if "城市" not in headers or not {"城市", "次序", "景点", "建议时段", "同日串联 / 交通衔接"}.issubset(set(route_headers)):
            raise ValueError("种子库或路线表缺少必要字段")
        _, source_rows = read_table(wb[SOURCE_SHEET]) if SOURCE_SHEET in wb.sheetnames else ([], [])
    finally:
        wb.close()

    source_dates = [r.get("采集日期", "") for r in source_rows if r.get("城市") in CITY_KEYS and r.get("采集日期")]
    snapshot_date = max(source_dates) if source_dates else ""

    records_by_city: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        city = row.get("城市", "")
        if city not in CITY_KEYS:
            raise ValueError(f"发现尚未登记运行时文件名的城市：{city!r}")
        record: dict[str, object] = {key: row.get(key, "") for key in headers}
        records_by_city[city].append(record)

    routes_by_city: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
    for row in route_rows:
        city, name = row.get("城市", ""), row.get("景点", "")
        if city in CITY_KEYS and name:
            if name in routes_by_city[city]:
                raise ValueError(f"路线表中景点重复：{city}/{name}")
            routes_by_city[city][name] = row

    missing_cities = [city for city in CITY_KEYS if city not in records_by_city]
    if missing_cities:
        raise ValueError("工作簿缺少城市：" + "、".join(missing_cities))

    data_dir = ROOT / "data"
    output_dir = ROOT / "output"
    data_dir.mkdir(exist_ok=True)
    output_dir.mkdir(exist_ok=True)
    summary: list[dict[str, object]] = []
    for city, key in CITY_KEYS.items():
        records = records_by_city[city]
        names = {str(record["景点名称"]) for record in records}
        if len(names) != len(records):
            raise ValueError(f"{city}存在重复景点名称")
        route_names = set(routes_by_city[city])
        if route_names != names:
            raise ValueError(f"{city}路线与种子库不匹配：缺路线={sorted(names - route_names)}，多余路线={sorted(route_names - names)}")
        merged: list[dict[str, object]] = []
        for record in records:
            name = str(record["景点名称"])
            route = routes_by_city[city][name]
            order_text = route.get("次序", "")
            record["建议顺序"] = int(order_text) if order_text.isdigit() else order_text
            record["建议时段"] = route.get("建议时段", "")
            record["交通衔接"] = route.get("同日串联 / 交通衔接", "")
            merged.append(record)
        orders = sorted(int(record["建议顺序"]) for record in merged if isinstance(record["建议顺序"], int))
        if orders != list(range(1, len(merged) + 1)):
            raise ValueError(f"{city}路线次序不连续：{orders}")
        text = json.dumps(merged, ensure_ascii=False, indent=4) + "\n"
        (data_dir / f"{key}.json").write_text(text, encoding="utf-8")
        (output_dir / f"{city}候选景点.json").write_text(text, encoding="utf-8")
        summary.append({"city": city, "key": key, "count": len(merged), "route_days": len({record["建议时段"].split()[0] for record in merged})})

    meta = {
        "snapshot_date": snapshot_date,
        "source_workbook": str(workbook_path.name),
        "cities": summary,
        "total": sum(int(item["count"]) for item in summary),
    }
    (data_dir / "catalog_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")
    print(f"已导入：{workbook_path.name}；资料日期：{snapshot_date}")
    for item in summary:
        print(f"  {item['city']:<4} {item['count']:>2} 处 · 原路线约 {item['route_days']} 天 → data/{item['key']}.json")
    print(f"合计：{meta['total']} 处")


if __name__ == "__main__":
    main()
