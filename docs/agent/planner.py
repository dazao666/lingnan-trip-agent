"""行程规划工具：确定性的筛选、排期与可解释输出。

每个城市只有 10 个候选景点，因此可以枚举候选子集与连续分段，
在节奏、体力和原路线聚类约束下选出最贴合偏好的一组行程。
"""
from __future__ import annotations

from itertools import combinations
from math import ceil
from typing import Any

from .data import (
    BUDGET_LABELS, CITIES, CITY_BLURB, INTERESTS, PACE_LABELS, SNAPSHOT_DATE, TAG_LABELS, THEMES,
    TRAVELER_LABELS, load_attractions,
)

PACE_PARAMS = {
    "relaxed": {"hours": 6.5, "energy": 4.5, "stops": 2, "factor": 1.6, "cap": 10},
    # 潮州古城、珠海情侣路等路线会把多个短时景点串在同一天，因此均衡/充实节奏允许更多站点。
    "balanced": {"hours": 10.5, "energy": 8.0, "stops": 6, "factor": 2.4, "cap": 10},
    "packed": {"hours": 12.5, "energy": 12.5, "stops": 6, "factor": 2.6, "cap": 10},
}

TRAVELER_BONUS = {
    "parents": {
        "nature": 0.9, "sea": 0.6, "history": 0.8, "museum": 0.45, "photo": 0.3,
        "night": 0.7, "food": 0.5, "temple": 0.4, "walk": 0.3, "landmark": 0.3, "animals": 0.2,
    },
    "kids": {
        "family": 1.6, "animals": 1.6, "theme": 1.0, "thrill": 0.8, "museum": 0.6,
        "sea": 0.3, "photo": 0.15, "night": 0.1,
    },
    "couple": {
        "night": 1.2, "photo": 0.9, "sea": 0.7, "walk": 0.3, "landmark": 0.3, "theme": 0.2, "food": 0.2,
    },
    "friends": {
        "thrill": 1.6, "theme": 1.0, "food": 0.9, "night": 0.7, "shopping": 0.4,
        "photo": 0.3, "animals": 0.2, "history": 0.2,
    },
    "solo": {"museum": 0.4, "history": 0.3, "photo": 0.3, "walk": 0.3, "food": 0.2, "nature": 0.2},
}
TRAVELER_PENALTY = {
    "parents": {"thrill": 4.2, "theme": 1.2},
    "kids": {"temple": 0.6, "night": 0.35, "shopping": 0.2},
    "couple": {"temple": 0.15},
    "friends": {"temple": 0.25},
    "solo": {},
}

THEME_WORDS = {
    "theme": "乐园", "animals": "萌宠", "sea": "亲海", "nature": "自然", "history": "人文",
    "museum": "看展", "night": "夜景", "food": "寻味", "temple": "祈福", "thrill": "嗨玩",
    "landmark": "地标", "shopping": "逛街", "photo": "影像", "walk": "漫步", "family": "亲子",
    "indoor": "室内", "hiking": "登高",
}


def effective_pace(state: dict[str, Any]) -> str:
    if state.get("pace_explicit"):
        return state.get("pace", "balanced")
    if "parents" in (state.get("travelers") or []):
        return "relaxed"
    return state.get("pace", "balanced")


def _score_attraction(record: dict[str, Any], state: dict[str, Any], pace: str) -> tuple[float, list[str]]:
    meta = record["_meta"]
    tags = set(meta["tags"])
    score = float(meta.get("appeal", 2.5))
    matched: list[str] = []

    for key in state.get("interests") or []:
        spec = INTERESTS.get(key)
        if spec and tags.intersection(spec["tags"]):
            score += 2.3
            matched.append(spec["label"])

    for traveler in state.get("travelers") or []:
        for tag, bonus in TRAVELER_BONUS.get(traveler, {}).items():
            if tag in tags:
                score += bonus
        for tag, penalty in TRAVELER_PENALTY.get(traveler, {}).items():
            if tag in tags:
                score -= penalty
        if traveler == "parents":
            if meta["energy"] >= 3:
                score -= 1.0
            elif meta["energy"] <= 1.5:
                score += 0.7
            if meta["full_day"]:
                score -= 0.5

    budget = state.get("budget", "any")
    if budget == "value":
        score += {0: 1.5, 1: 0.9, 2: -0.15, 3: -1.5}.get(meta["tier"], 0)
    elif budget == "free_only" and meta["tier"] != 0:
        score -= 20

    if pace == "relaxed":
        if meta["energy"] <= 1.5:
            score += 0.35
        elif meta["energy"] >= 2.5:
            score -= 0.7
        if meta["full_day"]:
            score -= 0.3
    elif pace == "packed":
        if meta["energy"] >= 2.5:
            score += 0.25
        if meta["full_day"]:
            score += 0.2
    return score, matched


def _period_rank(slot: str) -> float:
    if "全天" in slot:
        return 0.0
    if "上午—中午" in slot:
        return 0.5
    if "中午—下午" in slot:
        return 1.2
    if "上午" in slot:
        return 0.0
    if "中午" in slot:
        return 1.0
    if "午后" in slot:
        return 1.4
    if "下午" in slot:
        return 2.0
    if "傍晚" in slot:
        return 3.0
    if "晚上" in slot or "夜" in slot:
        return 4.0
    return 2.5


def _preferred_start(slot: str) -> int:
    """返回推荐的开始时刻（距零点分钟）。仅用于自选串联的时段提示。"""
    if "上午—中午" in slot:
        return 570
    if "中午—下午" in slot:
        return 750
    if "上午" in slot:
        return 540
    if "中午" in slot:
        return 720
    if "午后" in slot:
        return 810
    if "下午" in slot:
        return 840
    if "傍晚" in slot:
        return 1050
    if "晚上" in slot or "夜" in slot:
        return 1110
    return 840


def _item_period_rank(item: dict[str, Any]) -> float:
    """白天项目即使原表排在傍晚，到了自选串联里也按白天处理。"""
    slot = item["_plain_slot"]
    if "傍晚" in slot and "night" not in item["_meta"]["tags"]:
        return 2.0
    return _period_rank(slot)


def _item_preferred_start(item: dict[str, Any]) -> int:
    slot = item["_plain_slot"]
    if "傍晚" in slot and "night" not in item["_meta"]["tags"]:
        return 840
    return _preferred_start(slot)


def _label_for_start(minutes: int) -> str:
    if minutes < 690:
        return "上午"
    if minutes < 810:
        return "中午"
    if minutes < 1020:
        return "下午"
    if minutes < 1140:
        return "傍晚"
    return "晚上"


def _format_hours(hours: float) -> str:
    if abs(hours - round(hours)) < 0.05:
        return str(int(round(hours)))
    return f"{hours:.1f}".rstrip("0").rstrip(".")


def _group_feasible(items: list[dict[str, Any]], pace: str) -> bool:
    params = PACE_PARAMS[pace]
    if len(items) > params["stops"]:
        return False
    full_items = [item for item in items if item["_meta"]["full_day"]]
    if full_items:
        if len(items) == 1:
            return True
        # 全天项目只有一种例外：原路线本来就安排在同一天（如东部华侨城＋大梅沙傍晚）。
        if pace == "relaxed":
            return False
        if len({item["_base_day"] for item in items}) != 1:
            return False
    # 昂坪在大屿山上，原路线只与回城后的庙街夜市同日；不把它和市区日间景点硬拼。
    for item in items:
        if item["景点名称"] == "昂坪360·天坛大佛" and len(items) > 1:
            companions = [other for other in items if other is not item]
            if any(other["_base_day"] != item["_base_day"] and other["_plain_slot"] != "晚上" for other in companions):
                return False
    hours = sum(item["_meta"]["hours"] for item in items)
    energy = sum(item["_meta"]["energy"] for item in items)
    return hours <= params["hours"] + 1e-9 and energy <= params["energy"] + 1e-9


def _partition_bonus(groups: list[list[dict[str, Any]]], pace: str, days: int) -> float:
    bonus = 0.0
    total_hours = sum(item["_meta"]["hours"] for group in groups for item in group)
    target = total_hours / max(1, days)
    for group in groups:
        for left, right in zip(group, group[1:]):
            if left["_base_day"] == right["_base_day"]:
                bonus += 1.35
            else:
                # 跨原路线日期拼组会牺牲顺路程度；只有在天数明显少于原路线时才值得。
                bonus -= 0.35
        hours = sum(item["_meta"]["hours"] for item in group)
        bonus -= 0.025 * (hours - target) ** 2
        # 同片区串联更顺路
        areas = [item["_meta"]["area"] for item in group]
        bonus += 0.08 * sum(1 for a, b in zip(areas, areas[1:]) if a == b)
    return bonus


def _best_partition(selected: list[dict[str, Any]], days: int, pace: str) -> dict[str, Any] | None:
    k = len(selected)
    if k == 0:
        return None
    g = min(days, k)
    if g == 1:
        groups = [selected]
        if not _group_feasible(groups[0], pace):
            return None
        return {"groups": groups, "bonus": _partition_bonus(groups, pace, days)}

    best: dict[str, Any] | None = None
    for cuts in combinations(range(1, k), g - 1):
        bounds = (0,) + cuts + (k,)
        groups = [selected[bounds[i]:bounds[i + 1]] for i in range(g)]
        if not all(_group_feasible(group, pace) for group in groups):
            continue
        bonus = _partition_bonus(groups, pace, days)
        if best is None or bonus > best["bonus"] + 1e-9:
            best = {"groups": [list(group) for group in groups], "bonus": bonus}
    return best


def _schedule_group(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """给一天的景点排序并给出时段提示。"""
    if len(items) == 1:
        item = items[0]
        slot = item["_plain_slot"]
        # 从原路线中单独拆出的白天项目，不再拘泥于原来的“傍晚”站位。
        if "傍晚" in slot and "night" not in item["_meta"]["tags"]:
            slot = "午后"
        return [{**item, "_slot_label": slot}]
    if len({item["_base_day"] for item in items}) == 1:
        # 原路线的同一天：保留表中给出的时段。
        return [{**item, "_slot_label": item["_plain_slot"]} for item in items]
    ordered = sorted(items, key=lambda item: (_item_period_rank(item), item["_route_order"]))
    clock: int = 540  # 自选串联从上午 9:00 开始估算
    result: list[dict[str, Any]] = []
    for item in ordered:
        if item["_meta"]["full_day"]:
            result.append({**item, "_slot_label": "全天"})
            continue
        preferred = _item_preferred_start(item)
        # 只有夜景/夜市类项目需要等到傍晚；白天的项目按串联顺序顺延。
        start = max(clock, preferred) if preferred >= 1050 else clock
        label = _label_for_start(start)
        # 4 小时以上的大项从中午才开始不合常理，按午后项目处理。
        if item["_meta"]["hours"] >= 4 and label == "中午":
            label = "下午"
            start = max(start, 810)
        result.append({**item, "_slot_label": label})
        clock = start + int(round(item["_meta"]["hours"] * 60)) + 45
    return result


def _custom_theme(items: list[dict[str, Any]]) -> str:
    counts: dict[str, int] = {}
    for item in items:
        for tag in item["_meta"]["tags"]:
            if tag in ("indoor", "photo", "walk", "family"):
                continue
            counts[tag] = counts.get(tag, 0) + 1
    if not counts:
        for item in items:
            for tag in item["_meta"]["tags"]:
                if tag == "photo":
                    counts[tag] = counts.get(tag, 0) + 1
    order = ["theme", "animals", "sea", "nature", "history", "museum", "night", "food", "temple", "thrill", "landmark", "shopping", "photo", "walk", "family", "hiking"]
    # 只在有区分度的标签里选两个；photo/family 这类泛标签靠后。
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], order.index(pair[0]) if pair[0] in order else 99))
    picked = [tag for tag, _ in ranked[:2]]
    if not picked:
        return "城市精选 · 自在漫游"
    words = [THEME_WORDS.get(tag, TAG_LABELS[tag]) for tag in picked]
    return "与".join(words) + " · 精选一日"


def _stop_payload(item: dict[str, Any], index: int, matched: list[str]) -> dict[str, Any]:
    meta = item["_meta"]
    return {
        "order": index,
        "name": item["景点名称"],
        "city": item["_city"],
        "slot": item["_slot_label"],
        "original_slot": item.get("建议时段", ""),
        "original_order_text": item.get("城市内推荐游览次序", ""),
        "route_order": item["_route_order"],
        "base_day": item["_base_day"],
        "area": meta["area"],
        "duration": item.get("建议游玩时长", ""),
        "hours": meta["hours"],
        "price_tier": meta["tier"],
        "tags": [TAG_LABELS[t] for t in meta["tags"] if t in TAG_LABELS],
        "tag_keys": meta["tags"],
        "matched": matched,
        "reason": item.get("推荐理由", ""),
        "ticket": item.get("门票信息", ""),
        "notes": item.get("注意事项", ""),
        "food": item.get("美食推荐", ""),
        "transport": item.get("交通衔接", ""),
        "source": item.get("数据来源（备注）", ""),
    }


def score_catalog(city: str, state: dict[str, Any]) -> list[dict[str, Any]]:
    pace = effective_pace(state)
    rows: list[dict[str, Any]] = []
    for record in load_attractions()[city]:
        score, matched = _score_attraction(record, state, pace)
        rows.append({"record": record, "score": score, "matched": matched})
    return rows


def recommend(city: str, state: dict[str, Any], limit: int | None = None, route_order_if_plain: bool = False) -> dict[str, Any]:
    """按偏好筛选景点，不排具体日程。"""
    pace = effective_pace(state)
    rows = score_catalog(city, state)
    exclude = set(state.get("exclude") or [])
    avoid_tags = set(state.get("avoid_tags") or [])
    free_only = state.get("budget") == "free_only"
    must = set(state.get("must_go") or [])
    filtered: list[dict[str, Any]] = []
    removed: list[dict[str, str]] = []
    for row in rows:
        record, score, matched = row["record"], row["score"], row["matched"]
        name, meta = record["景点名称"], record["_meta"]
        reason = ""
        if name in exclude:
            reason = "按你的要求避开"
        elif free_only and meta["tier"] != 0 and name not in must:
            reason = "超出免费范围"
        elif avoid_tags.intersection(meta["tags"]) and name not in must:
            reason = "与避坑偏好冲突"
        if reason:
            removed.append({"name": name, "reason": reason})
            continue
        filtered.append({**row, "effective_score": score})

    plain = not (state.get("interests") or state.get("travelers") or state.get("budget", "any") != "any" or state.get("must_go") or state.get("exclude"))
    if route_order_if_plain and plain:
        selected = filtered
        if limit is not None:
            selected = selected[:limit]
    else:
        selected = sorted(filtered, key=lambda r: (-r["effective_score"], r["record"]["_route_order"]))
        if limit is not None:
            selected = selected[:limit]
        else:
            selected = [r for r in selected if r["effective_score"] > 0]
            if not selected and filtered:
                selected = sorted(filtered, key=lambda r: (-r["effective_score"], r["record"]["_route_order"]))[:max(1, min(3, limit or 3))]
    # 有明确主题时按得分排序；无主题的“有哪些景点”保留推荐动线顺序。
    if not plain:
        selected = sorted(selected, key=lambda r: (-r["effective_score"], r["record"]["_route_order"]))
    elif route_order_if_plain:
        selected = sorted(selected, key=lambda r: r["record"]["_route_order"])
    items = []
    for row in selected:
        record = row["record"]
        items.append({
            "name": record["景点名称"],
            "city": city,
            "reason": record.get("推荐理由", ""),
            "duration": record.get("建议游玩时长", ""),
            "ticket": record.get("门票信息", ""),
            "slot": record.get("城市内推荐游览次序", ""),
            "route_order": record["_route_order"],
            "area": record["_meta"]["area"],
            "tags": [TAG_LABELS[t] for t in record["_meta"]["tags"] if t in TAG_LABELS],
            "matched": row["matched"],
            "food": record.get("美食推荐", ""),
        })
    return {"mode": "recommendations", "city": city, "items": items, "removed": removed, "free_only": free_only, "pace": pace}


def plan_city(city: str, days: int, state: dict[str, Any]) -> dict[str, Any]:
    """为单个城市生成 1–N 天行程（不修改 state）。"""
    days = max(1, min(int(days), 15))
    records = load_attractions()[city]
    n = len(records)
    pace = effective_pace(state)
    params = PACE_PARAMS[pace]
    max_total = min(params["cap"], max(1, ceil(days * params["factor"])))
    if pace in ("balanced", "packed"):
        # 按原路线密度补足容量：潮州 2 天、肇庆 3 天等紧密路线在推荐天数下可完整还原。
        dense_target = ceil(days * len(records) / CITY_BLURB[city]["recommended_days"])
        max_total = min(params["cap"], max(max_total, dense_target))

    scored = score_catalog(city, state)
    score_by_name = {row["record"]["景点名称"]: row for row in scored}
    exclude = set(state.get("exclude") or [])
    avoid_tags = set(state.get("avoid_tags") or [])
    free_only = state.get("budget") == "free_only"
    must = set(state.get("must_go") or [])

    eligible: list[dict[str, Any]] = []
    fixed_removed: dict[str, str] = {}
    for idx, record in enumerate(records):
        name, meta = record["景点名称"], record["_meta"]
        if name in exclude and name not in must:
            fixed_removed[name] = "按你的要求避开"
        elif free_only and meta["tier"] != 0 and name not in must:
            fixed_removed[name] = "超出免费范围"
        elif avoid_tags.intersection(meta["tags"]) and name not in must:
            fixed_removed[name] = "与避坑偏好冲突"
        else:
            row = score_by_name[name]
            # 明确指定的景点即使与同行人偏好略有冲突也要保留。
            effective_score = row["score"] + (50.0 if name in must else 0.0)
            eligible.append({**record, "_score": effective_score, "_matched": row["matched"]})

    forced_mask = 0
    for bit, item in enumerate(eligible):
        if item["景点名称"] in must:
            forced_mask |= 1 << bit
    m = len(eligible)
    best: dict[str, Any] | None = None
    for mask in range(1, 1 << m):
        if (mask & forced_mask) != forced_mask:
            continue
        k = mask.bit_count()
        if k > max_total:
            continue
        chosen = [eligible[bit] for bit in range(m) if mask & (1 << bit)]
        total_score = sum(item["_score"] for item in chosen)
        # 负效用的非必去项目不必硬塞；必去项目保留。
        optional_negative = sum(item["_score"] for item in chosen if item["_score"] < 0 and item["景点名称"] not in must)
        if optional_negative < 0:
            continue
        # 按原推荐顺序排列后，再切成 D 天。
        chosen_sorted = sorted(chosen, key=lambda item: item["_route_order"])
        partition = _best_partition(chosen_sorted, days, pace)
        if partition is None:
            continue
        objective = total_score + partition["bonus"]
        if best is None or objective > best["objective"] + 1e-9:
            best = {"objective": objective, "chosen": chosen_sorted, "partition": partition}

    plan: dict[str, Any] = {
        "city": city,
        "requested_days": days,
        "days": [],
        "pace": pace,
        "selected_count": 0,
        "candidate_count": len(records),
        "total_hours": 0.0,
        "not_included": [],
        "warnings": [],
    }
    groups: list[list[dict[str, Any]]] = []
    if best:
        groups = best["partition"]["groups"]
    # 若约束过严导致空集，至少给出一处得分最高的可安排景点，避免空白页。
    if not groups and eligible:
        fallback = max(eligible, key=lambda item: (item["_score"], -item["_route_order"]))
        groups = [[fallback]]

    chosen_names = {item["景点名称"] for group in groups for item in group}
    for local_day in range(1, days + 1):
        if local_day <= len(groups):
            scheduled = _schedule_group(groups[local_day - 1])
            stops = [_stop_payload(item, i + 1, item["_matched"]) for i, item in enumerate(scheduled)]
            base_days = {item["_base_day"] for item in scheduled}
            original_group = {r["景点名称"] for r in records if r["_base_day"] in base_days} if len(base_days) == 1 else set()
            if len(base_days) == 1 and {item["景点名称"] for item in scheduled} == original_group:
                theme = THEMES[city].get(next(iter(base_days)), "城市精选 · 自在漫游")
            else:
                theme = _custom_theme(scheduled)
            hours = sum(stop["hours"] for stop in stops)
            plan["days"].append({
                "city": city,
                "city_day": local_day,
                "theme": theme,
                "stops": stops,
                "hours": hours,
                "blank": False,
                "summary": f"{len(stops)} 个景点 · 停留约 {_format_hours(hours)} 小时",
                "is_original_day": len(base_days) == 1 and {item["景点名称"] for item in scheduled} == original_group,
            })
            plan["selected_count"] += len(stops)
            plan["total_hours"] += hours
        else:
            plan["days"].append({
                "city": city,
                "city_day": local_day,
                "theme": "自由留白日",
                "stops": [],
                "hours": 0.0,
                "blank": True,
                "summary": "没有更多符合硬性条件的候选景点",
                "is_original_day": False,
            })
    plan["total_hours"] = round(plan["total_hours"], 2)

    # 透明说明哪些候选没有进入行程。
    for record in records:
        name = record["景点名称"]
        if name in chosen_names:
            continue
        if name in fixed_removed:
            reason = fixed_removed[name]
        else:
            row = score_by_name[name]
            if name in must:
                reason = "受体力、天数或全天项目限制未能排入"
            elif state.get("interests") or state.get("travelers") or state.get("budget", "any") != "any":
                reason = "匹配度或日程容量不足"
            else:
                reason = "日程容量有限，本次先留白"
            if row["score"] < 0.8 and not (state.get("interests") or state.get("travelers")):
                reason = "与当前偏好不太匹配"
        plan["not_included"].append({"name": name, "reason": reason})

    blank_days = sum(1 for d in plan["days"] if d["blank"])
    if blank_days:
        if free_only:
            plan["warnings"].append(f"严格筛选免费景点后，有 {blank_days} 天没有足够候选，已安排为自由留白日；可以放宽预算获得更完整的路线。")
        elif exclude or avoid_tags:
            plan["warnings"].append(f"当前避坑条件较多，有 {blank_days} 天留白，可在对话里减少排除项。")
        else:
            plan["warnings"].append(f"有 {blank_days} 天留白，适合休息或自由探索。")
    if free_only:
        paid_must = [name for name in must if name in chosen_names and score_by_name[name]["record"]["_meta"]["tier"] != 0]
        if paid_must:
            plan["warnings"].append("你点名的 " + "、".join(paid_must) + " 不是免费项目，已按明确要求保留。")
    # 如果用户强制指定了被排除/避坑的项目，给出温和冲突提示。
    conflicts = [name for name in must if name in exclude]
    if conflicts:
        plan["warnings"].append("你既提到想去又提到避开 " + "、".join(conflicts) + "，本次以“想去”为准。")
    if pace == "relaxed" and plan["selected_count"]:
        plan["warnings"].append("轻松节奏下每天最多安排 2 站，全天乐园原则上单独占一天。")
    return plan


def build_plan(state: dict[str, Any]) -> dict[str, Any]:
    """按 state['cities'] 的多城分配，生成完整逐日行程。"""
    allocations = [item for item in state.get("cities") or [] if item.get("city") in CITIES and item.get("days")]
    if not allocations:
        raise ValueError("缺少城市或天数")
    pace = effective_pace(state)
    combined_days: list[dict[str, Any]] = []
    not_included: list[dict[str, str]] = []
    warnings: list[str] = []
    city_plans: list[dict[str, Any]] = []
    day_offset = 0
    total_selected = 0
    total_candidates = 0
    total_hours = 0.0
    for allocation in allocations:
        city, days = allocation["city"], allocation["days"]
        cp = plan_city(city, days, state)
        city_plans.append(cp)
        total_candidates += cp["candidate_count"]
        total_selected += cp["selected_count"]
        total_hours += cp["total_hours"]
        not_included.extend({"city": city, **item} for item in cp["not_included"])
        warnings.extend(f"{city}：{w}" for w in cp["warnings"] if w)
        for d in cp["days"]:
            day = dict(d)
            day["city_day"] = d["city_day"]
            day["day"] = day_offset + d["city_day"]
            day["label"] = f"D{day['day']}"
            combined_days.append(day)
        day_offset += days

    total_days = sum(a["days"] for a in allocations)
    if len(allocations) == 1:
        title = f"{allocations[0]['city']} {allocations[0]['days']} 天之旅"
    else:
        title = " + ".join(f"{a['city']} {a['days']} 天" for a in allocations) + " · 联游"
    plan = {
        "mode": "plan",
        "title": title,
        "allocations": allocations,
        "total_days": total_days,
        "days": combined_days,
        "pace": pace,
        "pace_label": PACE_LABELS[pace],
        "travelers": list(state.get("travelers") or []),
        "traveler_labels": [TRAVELER_LABELS[t] for t in state.get("travelers") or [] if t in TRAVELER_LABELS],
        "interests": list(state.get("interests") or []),
        "interest_labels": [INTERESTS[k]["label"] for k in state.get("interests") or [] if k in INTERESTS],
        "budget": state.get("budget", "any"),
        "budget_label": BUDGET_LABELS.get(state.get("budget", "any"), "预算不限"),
        "must_go": list(state.get("must_go") or []),
        "exclude": list(state.get("exclude") or []),
        "avoid_tags": list(state.get("avoid_tags") or []),
        "selected_count": total_selected,
        "candidate_count": total_candidates,
        "total_hours": round(total_hours, 2),
        "not_included": not_included,
        "warnings": warnings,
        "city_plans": [{"city": cp["city"], "requested_days": cp["requested_days"], "selected_count": cp["selected_count"], "total_hours": cp["total_hours"]} for cp in city_plans],
        "basis_note": "路线与事实字段来自《景点种子库》工作簿导出的候选景点数据；门票为资料中的参考信息，出行前请以官方当日公告为准。",
        "snapshot_date": SNAPSHOT_DATE,
    }
    return plan
