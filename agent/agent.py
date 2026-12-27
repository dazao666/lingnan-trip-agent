"""对话编排：合并偏好、调用工具、生成可解释回复。"""
from __future__ import annotations

import copy
import re
from typing import Any

from .data import (
    BUDGET_LABELS, CITIES, CITY_BLURB, INTERESTS, PACE_LABELS, TRAVELER_LABELS,
    TAG_LABELS, load_attractions,
)
from .nlu import parse_message, public_state_defaults
from .planner import build_plan, effective_pace, recommend

NAME_TO_CITY: dict[str, str] = {
    record["景点名称"]: city for city, records in load_attractions().items() for record in records
}
COVERED_LABEL = "、".join(CITIES)


class TravelAgent:
    def __init__(self, llm: Any | None = None) -> None:
        self.llm = llm

    # ------------------------------------------------------------------ state
    def _normalize(self, incoming: dict[str, Any] | None) -> dict[str, Any]:
        state = public_state_defaults()
        if not isinstance(incoming, dict):
            return state
        for key, default in state.items():
            value = incoming.get(key, default)
            if isinstance(default, list):
                state[key] = list(value) if isinstance(value, list) else []
            elif key == "last_plan":
                state[key] = value if isinstance(value, dict) else None
            elif isinstance(default, bool):
                state[key] = bool(value)
            else:
                state[key] = value if isinstance(value, str) else default
        # 清理不合法或重复的城市分配
        cleaned: list[dict[str, Any]] = []
        seen: set[str] = set()
        if isinstance(state["cities"], list):
            for entry in state["cities"]:
                if not isinstance(entry, dict) or entry.get("city") not in CITIES:
                    continue
                city = entry["city"]
                if city in seen:
                    continue
                seen.add(city)
                days = entry.get("days")
                if isinstance(days, str) and days.isdigit():
                    days = int(days)
                if not isinstance(days, int) or isinstance(days, bool) or not (1 <= days <= 15):
                    days = None
                cleaned.append({"city": city, "days": days})
        state["cities"] = cleaned
        state["travelers"] = [t for t in state["travelers"] if t in TRAVELER_LABELS]
        state["interests"] = [i for i in state["interests"] if i in INTERESTS]
        for key in ("must_go", "exclude"):
            state[key] = list(dict.fromkeys(str(name) for name in state[key] if str(name) in NAME_TO_CITY))
        state["avoid_tags"] = list(dict.fromkeys(str(tag) for tag in state["avoid_tags"] if isinstance(tag, str)))
        if state.get("pace") not in PACE_LABELS:
            state["pace"] = "balanced"
        if state.get("budget") not in BUDGET_LABELS:
            state["budget"] = "any"
        return state

    # --------------------------------------------------------------- responses
    def _response(
        self,
        reply: str,
        state: dict[str, Any],
        *,
        plan: dict[str, Any] | None = None,
        rec: dict[str, Any] | None = None,
        chips: list[str] | None = None,
        intent: str = "chat",
    ) -> dict[str, Any]:
        return {
            "reply": reply,
            "state": state,
            "plan": plan,
            "recommendations": rec,
            "chips": chips or [],
            "meta": {"intent": intent, "engine": "local+nlu", "coverage": list(CITIES)},
        }

    def welcome(self, state: dict[str, Any] | None = None) -> dict[str, Any]:
        state = self._normalize(state)
        reply = (
            "你好，我是**岭南行记**，你的湾区行程搭子。\n\n"
            "我把粤港澳八城——深圳、广州、香港、佛山、珠海、惠州、潮州、肇庆的 **80 个候选景点**整理成了可查询、可排期的旅行资料库。"
            "你可以告诉我：去哪个城市、玩几天、和谁一起、喜欢什么、想避开什么，我会把动线、美食和行前提醒一起排好。\n\n"
            "试试直接说：**“潮州2天，逛古城、吃小吃、拍照片。”** 或 **“珠海3天，带孩子看海。”**"
        )
        chips = ["深圳3天，带父母轻松游", "广州2天，想吃喝和拍照", "潮州2天，逛古城寻味", "珠海3天，带孩子看海"]
        return self._response(reply, state, chips=chips, intent="welcome")

    def _capability(self, state: dict[str, Any]) -> dict[str, Any]:
        reply = (
            "我目前是一个专注**粤港澳八城**的行程规划智能体，可以：\n\n"
            "• **查景点**：例如“香港有哪些免费景点？”\n"
            "• **按偏好推荐**：看海、拍照、历史人文、博物馆、主题乐园、亲子、夜景、祈福……\n"
            "• **排逐日行程**：根据天数、同行人、节奏和预算，组合上午到晚上的动线\n"
            "• **回答行前问题**：例如“第二天吃什么？”“整个行程门票大概多少？”“有哪些要预约？”\n"
            "• **继续修改**：如“再轻松一点”“只看免费”“改成4天”“加上香港2天”\n\n"
            "我的事实信息只来自工作簿导出的候选库，不会给你编造库外的门票或开放时间。"
        )
        return self._response(reply, state, chips=["潮州2天，逛古城寻味", "珠海3天，带孩子看海", "佛山3天，想体验陶艺和美食", "肇庆3天，想看山水和古迹"], intent="capability")

    def _cities_overview(self, state: dict[str, Any]) -> dict[str, Any]:
        lines = []
        for city in CITIES:
            records = load_attractions()[city]
            lines.append(f"• **{city}**：{len(records)} 个候选，建议游玩约 {CITY_BLURB[city]['recommended_days']} 天 — {CITY_BLURB[city]['tagline']}")
        reply = "我目前收录了这八座城市：\n\n" + "\n".join(lines) + "\n\n告诉我想去的城市和天数，我就能开始排路线。"
        return self._response(reply, state, chips=["潮州2天", "珠海3天", "佛山3天", "肇庆3天"], intent="cities")

    def _out_of_scope(self, parsed: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        names = "、".join(parsed.get("unsupported") or [])
        reply = (
            f"目前我的候选库还没有收录 **{names}**，暂时不能负责任地给你排那里具体的景点路线。\n\n"
            f"我目前专注粤港澳八城：**{COVERED_LABEL}**。如果你愿意，也可以让我先帮你规划其中一座城市。"
        )
        return self._response(reply, state, chips=["潮州2天", "珠海3天", "佛山3天", "肇庆3天"], intent="out_of_scope")

    # ------------------------------------------------------------- preferences
    def _apply_preferences(self, state: dict[str, Any], prefs: dict[str, Any]) -> bool:
        dirty = False
        for traveler in prefs.get("travelers") or []:
            if traveler not in state["travelers"]:
                state["travelers"].append(traveler)
            dirty = True
        for interest in prefs.get("interests") or []:
            if interest not in state["interests"]:
                state["interests"].append(interest)
            dirty = True
        for negated in prefs.get("negated_interests") or []:
            if negated in state["interests"]:
                state["interests"].remove(negated)
            dirty = True
        for tag in prefs.get("avoid_tags") or []:
            if tag not in state["avoid_tags"]:
                state["avoid_tags"].append(tag)
            dirty = True
        if "theme" in state["avoid_tags"] or "thrill" in state["avoid_tags"]:
            before = len(state["interests"])
            state["interests"] = [i for i in state["interests"] if i not in ("theme", "thrill")]
            dirty = dirty or len(state["interests"]) != before

        # 本轮明确的“不想去”优先覆盖过去的必去；本轮明确的“想去”再覆盖避雷。
        for name in prefs.get("exclude") or []:
            if name in state["must_go"]:
                state["must_go"].remove(name)
            if name not in state["exclude"]:
                state["exclude"].append(name)
            dirty = True
        for name in prefs.get("must_go") or []:
            if name in state["exclude"]:
                state["exclude"].remove(name)
            if name not in state["must_go"]:
                state["must_go"].append(name)
            dirty = True
        if prefs.get("pace"):
            state["pace"] = prefs["pace"]
            state["pace_explicit"] = True
            dirty = True
        if prefs.get("budget"):
            state["budget"] = prefs["budget"]
            dirty = True
        return dirty

    def _merge(self, state: dict[str, Any], parsed: dict[str, Any], text: str) -> dict[str, Any]:
        """合并本轮城市与天数，返回 {"dirty": bool, "error": str|None, "allocation_note": ...}。"""
        dur = parsed["duration"]
        new_cities: list[str] = parsed["cities"]
        existing: list[dict[str, Any]] = state["cities"]
        existing_names = [e["city"] for e in existing]
        dirty = False
        error: str | None = None
        allocation_changed = False

        def clean_days(value: Any) -> int | None:
            if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 15:
                return value
            return None

        # “去掉香港/别安排广州”是移除已有多城行程中的一座城市。
        removal = [
            "佛山" if name == "顺德" else name
            for name in re.findall(r"(?:去掉|删掉|删除|取消|不要安排|不去|别去|不用去)\s*(深圳|广州|香港|佛山|顺德|珠海|惠州|潮州|肇庆)", text)
        ]
        if removal and existing:
            remaining_removed = [c for c in removal if c in existing_names]
            if remaining_removed:
                remaining = [e for e in existing if e["city"] not in remaining_removed]
                if not remaining:
                    return {"dirty": False, "error": "ALL_CITIES_REMOVED", "allocation_changed": False}
                state["cities"] = remaining
                existing = remaining
                existing_names = [e["city"] for e in existing]
                allowed = set(existing_names)
                state["must_go"] = [n for n in state["must_go"] if NAME_TO_CITY.get(n) in allowed]
                state["exclude"] = [n for n in state["exclude"] if NAME_TO_CITY.get(n) in allowed]
                new_cities = [c for c in new_cities if c not in removal]
                allocation_changed = True
                dirty = True
            elif set(removal).issubset(set(new_cities)):
                return {"dirty": False, "error": "NOT_IN_PLAN", "allocation_changed": False}

        if new_cities:
            restated_all = bool(existing_names) and set(existing_names).issubset(set(new_cities))
            updating_existing = bool(existing_names) and set(new_cities).issubset(set(existing_names))
            append_mode = (parsed["append_city"] or restated_all or updating_existing) and not re_prefer_replace(text)
            if existing and append_mode:
                for city in new_cities:
                    days = clean_days(dur["city_days"].get(city))
                    if days is None and len(new_cities) == 1:
                        days = clean_days(dur["total_days"])
                    entry = next((e for e in existing if e["city"] == city), None)
                    if entry is None:
                        existing.append({"city": city, "days": days})
                        allocation_changed = True
                        dirty = True
                    elif days is not None:
                        if entry["days"] != days:
                            entry["days"] = days
                            allocation_changed = True
                        dirty = True
                    elif len(new_cities) == 1 and parsed["append_city"] and entry["days"] is None:
                        # “再加上香港”没有说天数：保留待询问状态；已经排好的天数不被清空。
                        allocation_changed = True
                        dirty = True
            else:
                carried: int | None = None
                if (
                    len(new_cities) == 1
                    and clean_days(dur["city_days"].get(new_cities[0])) is None
                    and dur["total_days"] is None
                    and dur["day_delta"] is None
                    and len(existing) == 1
                ):
                    carried = existing[0].get("days")
                new_alloc: list[dict[str, Any]] = []
                for city in new_cities:
                    days = clean_days(dur["city_days"].get(city))
                    if days is None and len(new_cities) == 1:
                        days = clean_days(dur["total_days"]) or carried
                    new_alloc.append({"city": city, "days": days})
                if new_alloc != existing:
                    state["cities"] = new_alloc
                    allocation_changed = True
                    dirty = True
                    # 换城市时清掉上一座城市的点名约束，保留通用偏好。
                    allowed = set(new_cities)
                    state["must_go"] = [n for n in state["must_go"] if NAME_TO_CITY.get(n) in allowed]
                    state["exclude"] = [n for n in state["exclude"] if NAME_TO_CITY.get(n) in allowed]
                if any(clean_days(d) for d in dur["city_days"].values()) or dur["total_days"] is not None:
                    dirty = True
        else:
            if existing:
                if dur["day_delta"] is not None:
                    if len(existing) == 1:
                        target = existing[0]
                    else:
                        missing = [e for e in existing if e["days"] is None]
                        target = missing[0] if len(missing) == 1 else existing[-1]
                    if target.get("days") is not None:
                        new_days = target["days"] + dur["day_delta"]
                        if not 1 <= new_days <= 15:
                            error = "行程天数需要在 1–15 天之间。"
                        else:
                            target["days"] = new_days
                            allocation_changed = True
                            dirty = True
                elif dur["total_days"] is not None:
                    if len(existing) == 1:
                        if existing[0]["days"] != dur["total_days"]:
                            existing[0]["days"] = dur["total_days"]
                            allocation_changed = True
                        dirty = True
                    else:
                        missing = [e for e in existing if e["days"] is None]
                        if len(missing) == 1:
                            missing[0]["days"] = dur["total_days"]
                            allocation_changed = True
                            dirty = True
                        else:
                            error = "MULTI_TOTAL_AMBIGUOUS"
        if allocation_changed or dirty and new_cities:
            if allocation_changed:
                state["last_plan"] = None
        return {"dirty": dirty, "error": error, "allocation_changed": allocation_changed}

    # ------------------------------------------------------------- plan output
    def _plan_chips(self, state: dict[str, Any], plan: dict[str, Any]) -> list[str]:
        chips: list[str] = []
        pace = plan["pace"]
        if pace == "relaxed":
            chips.append("改成均衡节奏")
        elif pace == "balanced":
            chips.extend(["再轻松一点", "想更充实些"])
        else:
            chips.append("改成均衡节奏")
        if state["budget"] != "free_only":
            chips.append("只看免费景点")
        else:
            chips.append("放宽预算")
        chips.append("整理预约提醒")
        if len(plan["allocations"]) == 1:
            city = plan["allocations"][0]["city"]
            chips.append("加上深圳2天" if city == "香港" else "加上香港2天")
        # 去重并控制在四枚，保留最重要的修改动作。
        return list(dict.fromkeys(chips))[:4]

    def _plan_reply(self, state: dict[str, Any], plan: dict[str, Any]) -> str:
        profile: list[str] = []
        if plan["traveler_labels"]:
            profile.append("、".join(plan["traveler_labels"]))
        if plan["interest_labels"]:
            profile.append("偏好" + "、".join(plan["interest_labels"]))
        if state["budget"] != "any":
            profile.append(plan["budget_label"])
        profile.append(plan["pace_label"])
        lines = [
            f"已经根据你的需求排好了：**{plan['title']}**。",
            f"从 {plan['candidate_count']} 个候选里选入 **{plan['selected_count']} 个**，整体按「{' · '.join(profile)}」来安排。",
            "",
        ]
        for day in plan["days"]:
            prefix = f"**D{day['day']}**"
            if len(plan["allocations"]) > 1:
                prefix += f" · {day['city']}"
            if day["blank"]:
                lines.append(f"{prefix}｜自由留白日：暂时没有更多符合当前硬条件的候选")
            else:
                names = " → ".join(stop["name"] for stop in day["stops"])
                lines.append(f"{prefix}｜{day['theme']}：{names}")
        important_warnings = [w for w in plan["warnings"] if any(k in w for k in ("留白", "免费", "点名", "冲突", "较多"))]
        if important_warnings:
            lines.extend(["", "小提醒：" + " ".join(important_warnings)])
        if plan["not_included"]:
            skipped = "、".join(item["name"] for item in plan["not_included"][:3])
            more = "等" if len(plan["not_included"]) > 3 else ""
            lines.extend(["", f"这次先舍去了 {skipped}{more}，右侧行程单里可以展开每一站的推荐理由、美食、提醒和路线衔接。"])
        lines.extend(["", "门票为资料库中的参考信息，开放时间、预约和价格请在出发前以官方当日公告为准。"])
        return "\n".join(lines)

    def _deliver_plan(self, state: dict[str, Any], parsed: dict[str, Any]) -> dict[str, Any]:
        plan = build_plan(state)
        state["last_plan"] = plan
        reply = self._plan_reply(state, plan)
        enhanced = False
        if self.llm is not None:
            enriched = self.llm.polish_plan(reply, plan, state)
            if enriched:
                reply = enriched
                enhanced = True
        response = self._response(reply, state, plan=plan, chips=self._plan_chips(state, plan), intent="plan")
        if enhanced:
            response["meta"]["engine"] = "local+llm"
        return response

    # ----------------------------------------------------------- recommendations
    def _rec_chips(self, state: dict[str, Any], parsed: dict[str, Any], ask_days: bool) -> list[str]:
        city = state["cities"][0]["city"]
        recommended = CITY_BLURB[city]["recommended_days"]
        if ask_days:
            chips = [f"{d}天" for d in self._day_options(recommended)]
            chips.append("只看免费景点" if state["budget"] != "free_only" else "带父母轻松玩3天")
            return chips[:4]
        when = state["cities"][0]["days"] or recommended
        chips = [f"帮我排成{when}天行程"]
        alt = 3 if when != 3 else 4
        chips.append(f"换成{alt}天")
        chips.append("只看免费景点" if state["budget"] != "free_only" else "放宽预算")
        chips.append("带父母轻松玩3天")
        return list(dict.fromkeys(chips))[:4]

    def _deliver_recommendation(self, state: dict[str, Any], parsed: dict[str, Any], ask_days: bool) -> dict[str, Any]:
        city = state["cities"][0]["city"]
        limit = None if parsed.get("asks_all") else 6
        rec = recommend(city, state, limit=limit, route_order_if_plain=True)
        labels: list[str] = []
        labels.extend(TRAVELER_LABELS.get(t, "") for t in state["travelers"])
        labels.extend(INTERESTS.get(i, {}).get("label", "") for i in state["interests"])
        if state["budget"] == "free_only":
            labels.append("只看免费")
        elif state["budget"] == "value":
            labels.append("讲究性价比")
        labels = [x for x in labels if x]
        if not rec["items"]:
            reply = (
                f"按当前条件筛选后，{city}暂时没有剩下可推荐的候选景点。"
                "可能是“只看免费”、避坑条件和排除项叠加得太严格，可以放宽其中一项再试试。"
            )
            return self._response(reply, state, rec=rec, chips=["放宽预算"], intent="recommend")
        intro = f"先给你一份「{city}」的灵感清单"
        if labels:
            intro += f"（已参考：{'、'.join(labels)}）"
        intro += f"，共 **{len(rec['items'])} 处**："
        lines = [intro, ""]
        for idx, item in enumerate(rec["items"], 1):
            lines.append(f"{idx}. **{item['name']}**｜{item['duration']} — {item['reason']}")
        if rec["removed"]:
            lines.extend(["", f"另有 {len(rec['removed'])} 处因当前硬性条件未列入。"])
        if ask_days:
            lines.extend(["", f"如果准备出发，告诉我计划玩几天、和谁一起，我就能把这些灵感排成逐日行程。"])
        else:
            lines.extend(["", "想把这些喜欢的地方排进具体日程，直接点下面的按钮或告诉我天数即可。"])
        chips = self._rec_chips(state, parsed, ask_days)
        return self._response("\n".join(lines), state, rec=rec, chips=chips, intent="recommend")

    # ------------------------------------------------------------ follow-up QA
    def _answer_plan_question(self, state: dict[str, Any], parsed: dict[str, Any]) -> dict[str, Any]:
        plan = state["last_plan"]
        q = parsed["plan_question"]
        day_no = q["day"]
        topics = list(q["topics"])
        total = len(plan["days"])
        if day_no == -1:
            day_no = total
        if day_no is not None and not 1 <= day_no <= total:
            reply = f"这份行程一共 {total} 天，没有 D{day_no} 哦。你可以问我第1天到第{total}天的安排。"
            return self._response(reply, state, chips=self._plan_chips(state, plan), intent="followup")
        selected_days = [d for d in plan["days"] if day_no is None or d["day"] == day_no]
        if day_no is not None and not topics:
            topics = ["summary"]
        blocks: list[str] = []
        for topic in topics:
            if topic in ("summary", "transport"):
                lines = []
                for day in selected_days:
                    head = f"**D{day['day']}｜{day['theme']}**（{day['city']}）"
                    if day["blank"]:
                        lines.append(head + "\n这一天是自由留白日，没有安排候选景点。")
                        continue
                    lines.append(head)
                    for stop in day["stops"]:
                        if topic == "summary":
                            lines.append(f"• {stop['slot']}｜{stop['name']}（建议停留 {stop['duration']}）")
                        else:
                            lines.append(f"• {stop['slot']}·{stop['name']}：{stop['transport']}")
                    if topic == "transport" and not day.get("is_original_day"):
                        lines[-len(day["stops"]):] = []
                        route = " → ".join(stop["area"] for stop in day["stops"])
                        lines.append(f"• 自选串联动线：{route}。")
                        lines.append("  这一天是根据你的偏好重排的组合，候选库没有对应的点对点交通记录，请用实时地图规划转场。")
                blocks.append("\n".join(lines))
            elif topic == "food":
                lines = []
                for day in selected_days:
                    if day["blank"]:
                        lines.append(f"**D{day['day']}** 是留白日，没有配套的美食推荐。")
                        continue
                    lines.append(f"**D{day['day']}｜{day['theme']}**")
                    for stop in day["stops"]:
                        lines.append(f"• **{stop['name']}**：{stop['food']}")
                blocks.append("\n".join(lines))
            elif topic == "ticket":
                lines = []
                for day in selected_days:
                    if day["blank"]:
                        continue
                    lines.append(f"**D{day['day']}**")
                    for stop in day["stops"]:
                        lines.append(f"• **{stop['name']}**：{stop['ticket']}")
                blocks.append("\n".join(lines))
            elif topic == "tips":
                lines = []
                for day in selected_days:
                    if day["blank"]:
                        continue
                    lines.append(f"**D{day['day']}**")
                    for stop in day["stops"]:
                        lines.append(f"• **{stop['name']}**：{stop['notes']}")
                if not lines:
                    lines.append("留白日没有额外的景点预约提醒。")
                blocks.append("\n".join(lines))
        title = f"D{day_no}" if day_no is not None else "整段行程"
        prefix = f"这是{title}的相关信息：\n\n"
        suffix = "\n\n以上均来自候选库中的参考信息；场馆闭馆、预约名额和价格可能调整，请出发前再核对官方公告。"
        reply = prefix + "\n\n".join(blocks) + suffix
        return self._response(reply, state, chips=self._plan_chips(state, plan), intent="followup")

    def _why_reply(self, state: dict[str, Any]) -> dict[str, Any]:
        plan = state["last_plan"]
        reasons: list[str] = []
        if plan["traveler_labels"]:
            reasons.append("同行人：" + "、".join(plan["traveler_labels"]) + "，所以降低了高体力、强刺激项目的优先级。")
        if plan["interest_labels"]:
            reasons.append("兴趣：" + "、".join(plan["interest_labels"]) + "，匹配这些主题的景点会排得更靠前。")
        if state["must_go"]:
            reasons.append("点名想去：" + "、".join(state["must_go"]) + "，这些项目被优先保留。")
        if state["exclude"]:
            reasons.append("明确避开：" + "、".join(state["exclude"]) + "，不会进入行程。")
        reasons.append(f"节奏：{plan['pace_label']}，同时参考了原路线中同一天的顺路组合；全天乐园原则上单独占一天。")
        reply = "我这样排的原因是：\n\n" + "\n".join(f"• {line}" for line in reasons)
        return self._response(reply, state, chips=self._plan_chips(state, plan), intent="why")

    def _ask_days(self, state: dict[str, Any], parsed: dict[str, Any], error: str | None = None) -> dict[str, Any]:
        missing = [e for e in state["cities"] if e["days"] is None]
        names = "、".join(e["city"] for e in missing) or "、".join(e["city"] for e in state["cities"])
        if error == "MULTI_TOTAL_AMBIGUOUS":
            total = parsed["duration"]["total_days"]
            reply = (
                f"你想把 **{total} 天**分给 {' + '.join(e['city'] for e in state['cities'])}，对吗？"
                "多城联游需要先分配各城天数，例如“深圳2天 + 香港2天”，我就能分别排好再把动线接起来。"
            )
            return self._response(reply, state, chips=self._split_chips(state, total), intent="clarify")
        if len(state["cities"]) == 1:
            city = state["cities"][0]["city"]
            recommended = CITY_BLURB[city]["recommended_days"]
            prefs_text = ""
            if state["travelers"] == ["parents"]:
                prefs_text = "，也记下了你想带父母轻松一点"
            elif state["interests"]:
                prefs_text = "，也记下了你的兴趣偏好"
            reply = (
                f"{city}是个好选择！{prefs_text}。\n\n"
                f"候选库里为{city}准备了约 **{recommended} 天**的完整动线，也可以压缩成 2–3 天精华版。"
                "你想玩几天？直接选一个或告诉我，我马上排给你。"
            )
            return self._response(reply, state, chips=[f"{d}天" for d in self._day_options(recommended)], intent="clarify")
        chips = []
        for entry in missing:
            recommended = CITY_BLURB[entry["city"]]["recommended_days"]
            options = [2, 4] if recommended == 4 else [2, 3, 4]
            chips.extend([f"{entry['city']}{d}天" for d in options])
        if len(missing) == 1:
            reply = f"好的，还差一座城市的天数：**{names}想玩几天？** 选一个或直接告诉我就可以。"
        else:
            reply = f"好的，{names}我来排。还需要知道 **{names}分别玩几天**，例如“深圳2天 + 香港3天”。总数也可以告诉我，我再帮你分配。"
        return self._response(reply, state, chips=list(dict.fromkeys(chips))[:4], intent="clarify")

    @staticmethod
    def _day_options(recommended: int) -> list[int]:
        return {2: [1, 2, 3], 3: [2, 3, 4], 4: [2, 3, 4], 5: [3, 4, 5]}.get(recommended, [2, 3, 4])

    def _split_chips(self, state: dict[str, Any], total: int | None) -> list[str]:
        cities = [e["city"] for e in state["cities"]]
        chips: list[str] = []
        if total is None:
            total = sum(e["days"] for e in state["cities"] if e["days"]) or 5
        if len(cities) == 2 and total >= 2:
            first = max(1, min(total - 1, 2))
            chips.append(f"{cities[0]}{first}天 + {cities[1]}{total - first}天")
            for second in (max(1, min(total - 1, total // 2)), total - first):
                candidate = f"{cities[0]}{second}天 + {cities[1]}{total - second}天"
                if candidate not in chips:
                    chips.append(candidate)
        return chips[:3]

    # -------------------------------------------------------------------- main
    def handle(self, message: str, incoming_state: dict[str, Any] | None = None) -> dict[str, Any]:
        state = self._normalize(incoming_state)
        text = (message or "").strip()
        if not text:
            return self.welcome(None)

        parsed = parse_message(text)
        dur = parsed["duration"]
        prefs = parsed["prefs"]
        q = parsed["plan_question"]

        if parsed["is_reset"]:
            return self.welcome(None)

        has_plan = isinstance(state.get("last_plan"), dict) and state["last_plan"].get("mode") == "plan"
        pref_touches = any(prefs.get(k) for k in ("travelers", "interests", "must_go", "exclude", "avoid_tags", "negated_interests", "pace", "budget"))

        # 针对当前行程的追问：不修改偏好。
        plan_cities = {a["city"] for a in (state.get("last_plan") or {}).get("allocations", [])} if has_plan else set()
        qa_city_ok = not parsed["cities"] or set(parsed["cities"]).issubset(plan_cities)
        if has_plan and (q["topics"] or q["day"] is not None) and qa_city_ok and dur["total_days"] is None and dur["day_delta"] is None and not prefs.get("must_go") and not prefs.get("exclude"):
            return self._answer_plan_question(state, parsed)

        has_update = bool(parsed["cities"] or dur["total_days"] is not None or dur["city_days"] or dur["day_delta"] is not None or pref_touches)
        if parsed.get("asks_cities") and not has_update:
            return self._cities_overview(state)
        if parsed["is_capability"] and not has_update:
            return self._capability(state)
        if parsed["is_greeting"] and not has_update:
            if has_plan or state["cities"]:
                reply = "你好，我在。我们刚才的偏好和行程都还留着。想调整节奏、天数、预算，或者问某一天吃什么、怎么走，直接说就好。"
                return self._response(reply, state, chips=self._plan_chips(state, state["last_plan"]) if has_plan else [], intent="greeting")
            return self.welcome(None)
        if parsed["is_thanks"] and not has_update:
            reply = "不客气，希望这份岭南行程对你有帮助。出发前记得再核对一下场馆预约和门票信息；想调整随时叫我。"
            return self._response(reply, state, chips=self._plan_chips(state, state["last_plan"]) if has_plan else [], intent="thanks")

        if parsed["unsupported"] and not parsed["cities"]:
            return self._out_of_scope(parsed, state)

        merged = self._merge(state, parsed, text)
        if merged["error"] == "ALL_CITIES_REMOVED":
            reply = "至少给这次旅行留一座城市呀。当前行程可以只保留其中一座，或者换一座城市重新安排。"
            return self._response(reply, state, chips=[f"{e['city']}{e['days']}天" for e in state["cities"] if e.get("days")], intent="clarify")
        if merged["error"] == "NOT_IN_PLAN":
            reply = "当前行程里本来就没有这座城，不需要移除。你是想换一座城市，还是调整现有行程？"
            return self._response(reply, state, chips=self._plan_chips(state, state["last_plan"]) if has_plan else [], intent="clarify")
        if merged["error"] == "MULTI_TOTAL_AMBIGUOUS":
            # 对多城总天数，保留原来的分配，只询问怎么拆分。
            probe = copy.deepcopy(state)
            return self._ask_days(probe, parsed, error="MULTI_TOTAL_AMBIGUOUS")
        if merged["error"]:
            return self._response(merged["error"], state, chips=[], intent="clarify")
        dirty_prefs = self._apply_preferences(state, prefs)
        dirty = bool(merged["dirty"] or dirty_prefs)
        if merged["allocation_changed"]:
            state["last_plan"] = None

        if has_plan and parsed["cities"] and not merged["allocation_changed"] and not dirty_prefs and any(k in text for k in ("为什么", "怎么选", "理由", "思路")):
            return self._why_reply(state)

        if parsed["unsupported"]:
            state.setdefault("_ignored_unsupported", [])

        if not state["cities"]:
            if pref_touches:
                bits = []
                if state["travelers"]:
                    bits.append("、".join(TRAVELER_LABELS[t] for t in state["travelers"]))
                if state["interests"]:
                    bits.append("、".join(INTERESTS[i]["label"] for i in state["interests"]))
                reply = "这些偏好我记下了" + (f"（{'；'.join(bits)}）" if bits else "") + f"。你想去粤港澳八城中的哪一座？可选：**{COVERED_LABEL}**。告诉我城市和大概天数，我就开始查候选库。"
            else:
                reply = parsed["raw"] and (
                    "我还没完全理解你想怎么玩，不过我很擅长排粤港澳八城的行程。你可以直接告诉我城市、天数和喜好，例如“潮州2天，逛古城和寻味”。"
                ) or "想去哪里？"
            return self._response(reply, state, chips=["潮州2天，逛古城寻味", "珠海3天，带孩子看海", "佛山3天，想体验陶艺和美食"], intent="clarify")

        missing = [e for e in state["cities"] if e["days"] is None]
        if missing:
            if len(state["cities"]) == 1:
                return self._deliver_recommendation(state, parsed, ask_days=True)
            if dur["total_days"] is not None and len(missing) == len(state["cities"]):
                # 从推荐词或闲聊里只得到一个总数，但多城未分配。
                if len(state["cities"]) >= 2:
                    probe = {"cities": state["cities"], "duration": dur}
                    return self._ask_days(state, parsed, error="MULTI_TOTAL_AMBIGUOUS")
            return self._ask_days(state, parsed)

        if dirty or not has_plan:
            if parsed["asks_recommendation"] and not dirty and has_plan:
                return self._deliver_recommendation(state, parsed, ask_days=False)
            return self._deliver_plan(state, parsed)

        # 有现成行程且没有需要重排的修改：若在问推荐，则切到灵感清单。
        if parsed["asks_recommendation"] and not dirty:
            return self._deliver_recommendation(state, parsed, ask_days=False)
        if has_plan and any(k in text for k in ("为什么", "怎么选", "理由", "思路")):
            return self._why_reply(state)
        # 兜底：保留原行程，给出可操作建议。
        reply = "现有行程还在。你可以继续修改，例如“再轻松一点”“改成4天”“只看免费景点”“不去欢乐谷”，或者问我“第二天吃什么”“整理预约提醒”。"
        chips = self._plan_chips(state, state["last_plan"]) if has_plan else []
        return self._response(reply, state, chips=chips, intent="help")


def re_prefer_replace(text: str) -> bool:
    """用户明确只去某地时，即使是已提及城市的子集，也应替换而不是局部更新。"""
    return bool(re.search(r"只去|只玩|只在|单去|改去|换成去|不去别的", text))
