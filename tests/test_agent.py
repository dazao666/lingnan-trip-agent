from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request

from agent.agent import TravelAgent
from agent.data import CITIES, CITY_BLURB, INTERESTS, META, SNAPSHOT_DATE, THEMES, TRAVELER_LABELS, load_attractions
from agent.nlu import parse_message
from agent.planner import build_plan, recommend


class DataIntegrityTests(unittest.TestCase):
    def test_eight_cities_ten_attractions_each(self) -> None:
        self.assertEqual(CITIES, ("深圳", "广州", "香港", "佛山", "珠海", "惠州", "潮州", "肇庆"))
        self.assertEqual(SNAPSHOT_DATE, "2026-12-26")
        catalog = load_attractions()
        for city in CITIES:
            records = catalog[city]
            self.assertEqual(len(records), 10, city)
            self.assertEqual([r["建议顺序"] for r in records], list(range(1, 11)), city)
            self.assertEqual(len({r["景点名称"] for r in records}), 10, city)
        self.assertEqual(sum(len(records) for records in catalog.values()), 80)

    def test_required_fact_fields_are_present(self) -> None:
        fields = ("城市", "景点名称", "推荐理由", "建议游玩时长", "门票信息", "注意事项", "美食推荐", "城市内推荐游览次序", "数据来源（备注）", "建议顺序", "建议时段", "交通衔接")
        for city, records in load_attractions().items():
            for record in records:
                for field in fields:
                    self.assertTrue(str(record.get(field, "")).strip(), f"{city}/{record.get('景点名称')}/{field}")
                self.assertEqual(record["城市"], city)
                self.assertEqual(record["_meta"], META[city][record["景点名称"]])
                valid_tags = set(TAG_LABEL_KEYS)
                self.assertTrue(set(record["_meta"]["tags"]).issubset(valid_tags), record["景点名称"])

    def test_original_route_days_have_themes(self) -> None:
        for city, records in load_attractions().items():
            days = {r["_base_day"] for r in records}
            self.assertEqual(days, set(THEMES[city]), city)


TAG_LABEL_KEYS = {
    "landmark", "theme", "family", "nature", "sea", "photo", "history", "museum",
    "food", "night", "thrill", "temple", "animals", "shopping", "walk", "indoor", "hiking",
}


class NaturalLanguageTests(unittest.TestCase):
    def test_days_are_not_confused_with_ordinal_days(self) -> None:
        parsed = parse_message("第二天吃什么？")
        self.assertIsNone(parsed["duration"]["total_days"])
        self.assertEqual(parsed["plan_question"]["day"], 2)
        self.assertIn("food", parsed["plan_question"]["topics"])
        self.assertIsNone(parse_message("最后一天怎么安排")["duration"]["total_days"])

    def test_arabic_and_chinese_durations(self) -> None:
        self.assertEqual(parse_message("深圳3天，带父母轻松游")["duration"]["city_days"], {"深圳": 3})
        self.assertEqual(parse_message("在深圳玩两天，再看海")["duration"]["city_days"], {"深圳": 2})
        self.assertEqual(parse_message("香港四日游")["duration"]["city_days"], {"香港": 4})
        self.assertEqual(parse_message("周末去广州")["duration"]["city_days"], {"广州": 2})

    def test_multi_city_explicit_and_ambiguous_allocation(self) -> None:
        explicit = parse_message("深圳2天 + 香港3天")["duration"]
        self.assertEqual(explicit["city_days"], {"深圳": 2, "香港": 3})
        self.assertEqual(explicit["total_days"], 5)
        ambiguous = parse_message("我想去深圳和香港玩5天")["duration"]
        self.assertEqual(ambiguous["city_days"], {})
        self.assertEqual(ambiguous["shared_total"], 5)
        partial = parse_message("先去深圳玩两天，再去香港玩三天")["duration"]
        self.assertEqual(partial["city_days"], {"深圳": 2, "香港": 3})

    def test_preference_extraction(self) -> None:
        parsed = parse_message("深圳3天，带父母不去爬山，想看海和拍照，节奏轻松，预算尽量免费")
        prefs = parsed["prefs"]
        self.assertEqual(prefs["travelers"], ["parents"])
        self.assertEqual(prefs["pace"], "relaxed")
        self.assertEqual(prefs["budget"], "free_only")
        self.assertEqual(prefs["avoid_tags"], ["hiking"])
        self.assertEqual(set(prefs["interests"]), {"sea", "photo"})
        self.assertEqual(prefs["must_go"], [])

    def test_attraction_negation_and_positive_override(self) -> None:
        excluded = parse_message("深圳3天，不想去欢乐谷")["prefs"]
        self.assertEqual(excluded["exclude"], ["深圳欢乐谷"])
        self.assertNotIn("深圳欢乐谷", excluded["must_go"])
        wanted = parse_message("深圳3天，想去欢乐谷和世界之窗")["prefs"]
        self.assertEqual(set(wanted["must_go"]), {"深圳欢乐谷", "世界之窗"})
        self.assertIn("广州塔（小蛮腰）", parse_message("广州1天，想去小蛮腰和广东省博物馆")["prefs"]["must_go"])

    def test_no_false_temple_interest_from_city_addition(self) -> None:
        parsed = parse_message("加上香港2天")
        self.assertEqual(parsed["cities"], ["香港"])
        self.assertEqual(parsed["prefs"]["interests"], [])
        self.assertEqual(parsed["prefs"]["travelers"], [])
        self.assertTrue(parsed["append_city"])

    def test_attraction_query_does_not_force_spot(self) -> None:
        parsed = parse_message("深圳欢乐谷刺激吗？")
        self.assertEqual(parsed["prefs"]["must_go"], [])
        self.assertEqual(parsed["prefs"]["exclude"], [])

    def test_negated_interests(self) -> None:
        prefs = parse_message("深圳2天，不想看夜景，也不想逛吃")["prefs"]
        self.assertNotIn("night", prefs["interests"])
        self.assertNotIn("food", prefs["interests"])
        self.assertIn("night", prefs["negated_interests"])
        self.assertIn("food", prefs["negated_interests"])

    def test_unsupported_city_is_detected(self) -> None:
        self.assertEqual(parse_message("西安3天")["unsupported"], ["西安"])
        self.assertEqual(parse_message("想去成都")["cities"], [])
        self.assertEqual(parse_message("珠海3天")["unsupported"], [])
        self.assertEqual(parse_message("去潮州和肇庆")["unsupported"], [])

    def test_new_city_names_districts_and_english_aliases(self) -> None:
        self.assertEqual(parse_message("佛山3天")["cities"], ["佛山"])
        self.assertEqual(parse_message("顺德3天，想吃双皮奶")["cities"], ["佛山"])
        self.assertEqual(parse_message("珠海3天 + 惠州2天")["cities"], ["珠海", "惠州"])
        self.assertEqual(parse_message("Chaozhou 2 days")["cities"], ["潮州"])
        self.assertEqual(parse_message("Zhaoqing three days")["cities"], ["肇庆"])
        self.assertEqual(parse_message("FoShan 3天")["cities"], ["佛山"])

    def test_new_attraction_aliases_and_negation(self) -> None:
        parsed = parse_message("潮州1天，想去广济桥、牌坊街和开元寺，不去韩文公祠")
        self.assertEqual(set(parsed["prefs"]["must_go"]), {"广济桥", "牌坊街", "开元寺"})
        self.assertEqual(parsed["prefs"]["exclude"], ["韩文公祠"])
        zhuhai = parse_message("珠海2天，想去日月贝和海洋王国")
        self.assertEqual(set(zhuhai["prefs"]["must_go"]), {"珠海大剧院（日月贝）", "珠海长隆海洋王国"})
        foshan = parse_message("顺德2天，想去清晖园和长鹿")
        self.assertEqual(set(foshan["prefs"]["must_go"]), {"清晖园", "长鹿旅游休博园"})
        zhaoqing = parse_message("肇庆2天，想去鼎湖山和七星岩")
        self.assertEqual(set(zhaoqing["prefs"]["must_go"]), {"鼎湖山", "七星岩"})

    def test_extended_interest_vocabulary(self) -> None:
        self.assertIn("sea", parse_message("珠海3天，想去看海岛")["prefs"]["interests"])
        self.assertIn("history", parse_message("佛山3天，想体验陶艺")["prefs"]["interests"])
        both = parse_message("肇庆3天，想看山水和古迹")["prefs"]["interests"]
        self.assertIn("nature", both)
        self.assertIn("history", both)
        self.assertIn("walk", parse_message("潮州2天，逛古城寻味")["prefs"]["interests"])

    def test_relative_day_delta(self) -> None:
        self.assertEqual(parse_message("深圳3天，想多玩两天")["duration"]["day_delta"], 2)
        parsed = parse_message("把深圳行程少玩一天")
        self.assertEqual(parsed["duration"]["day_delta"], -1)
        self.assertIsNone(parsed["duration"]["total_days"])


class PlannerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TravelAgent()

    def _plan(self, text: str) -> dict:
        response = self.agent.handle(text, None)
        self.assertIsNotNone(response["plan"], response["reply"])
        return response["plan"]

    def test_full_recommended_routes_match_workbook_clusters(self) -> None:
        for city in CITIES:
            days = CITY_BLURB[city]["recommended_days"]
            plan = self._plan(f"{city}{days}天")
            self.assertEqual(plan["snapshot_date"], "2026-12-26")
            self.assertEqual(plan["selected_count"], 10, city)
            self.assertEqual(plan["total_days"], days)
            self.assertTrue(all(day["is_original_day"] for day in plan["days"]), city)
            expected = {}
            for record in load_attractions()[city]:
                expected.setdefault(record["_base_day"], []).append(record["景点名称"])
            for day in plan["days"]:
                self.assertEqual([s["name"] for s in day["stops"]], expected[day["city_day"]], f"{city} D{day['day']}")
                self.assertEqual(day["theme"], THEMES[city][day["city_day"]])
                self.assertFalse(day["blank"])

    def test_parents_relaxed_avoids_thrill_and_heavy_days(self) -> None:
        plan = self._plan("深圳3天，带父母轻松游")
        self.assertEqual(plan["pace"], "relaxed")
        names = [s["name"] for d in plan["days"] for s in d["stops"]]
        self.assertNotIn("深圳欢乐谷", names)
        self.assertLessEqual(len(names), 5)
        for day in plan["days"]:
            self.assertLessEqual(len(day["stops"]), 2)
            if not day["blank"]:
                self.assertLessEqual(day["hours"], 6.5 + 1e-9)
                self.assertLessEqual(sum(s["hours"] for s in day["stops"]), 6.5 + 1e-9)
        self.assertTrue(all(s["slot"] for d in plan["days"] for s in d["stops"]))

    def test_kids_theme_and_animals(self) -> None:
        plan = self._plan("深圳2天，带娃，想玩主题乐园和看动物")
        names = [s["name"] for d in plan["days"] for s in d["stops"]]
        self.assertIn("深圳野生动物园", names)
        self.assertTrue({"世界之窗", "锦绣中华·中国民俗文化村"} & set(names))
        self.assertEqual(plan["traveler_labels"], ["亲子同行"])

    def test_free_only_is_a_hard_filter(self) -> None:
        plan = self._plan("香港5天，只看免费景点")
        chosen = [s for d in plan["days"] for s in d["stops"]]
        self.assertEqual(plan["selected_count"], 3)
        self.assertTrue(all(s["price_tier"] == 0 for s in chosen))
        self.assertEqual(sum(1 for d in plan["days"] if d["blank"]), 2)
        self.assertTrue(any("留白" in warning for warning in plan["warnings"]))
        rec = recommend("香港", {"interests": [], "travelers": [], "budget": "free_only", "pace": "balanced", "pace_explicit": False, "must_go": [], "exclude": [], "avoid_tags": []}, limit=None)
        self.assertTrue(rec["items"])
        self.assertTrue(all("免费" in item["ticket"] for item in rec["items"]))

    def test_named_paid_spot_survives_free_filter_with_warning(self) -> None:
        plan = self._plan("香港2天，只看免费景点，但一定要去香港迪士尼乐园")
        names = [s["name"] for d in plan["days"] for s in d["stops"]]
        self.assertIn("香港迪士尼乐园", names)
        self.assertTrue(any("不是免费项目" in warning for warning in plan["warnings"]))

    def test_explicit_exclusion_and_must_go(self) -> None:
        excluded = self._plan("深圳3天，带父母轻松游，不想去仙湖植物园")
        self.assertNotIn("仙湖植物园", [s["name"] for d in excluded["days"] for s in d["stops"]])
        item = next(i for i in excluded["not_included"] if i["name"] == "仙湖植物园")
        self.assertEqual(item["reason"], "按你的要求避开")
        forced = self._plan("深圳2天，带父母，一定要去深圳欢乐谷")
        self.assertIn("深圳欢乐谷", [s["name"] for d in forced["days"] for s in d["stops"]])

    def test_custom_combination_timing_and_geography(self) -> None:
        plan = self._plan("深圳2天，带娃，想玩主题乐园和看动物")
        last_day = plan["days"][1]
        self.assertFalse(last_day["is_original_day"])
        by_name = {s["name"]: s for s in last_day["stops"]}
        self.assertEqual(by_name["深圳湾公园"]["slot"], "上午")
        self.assertEqual(by_name["深圳野生动物园"]["slot"], "下午")
        self.assertEqual(by_name["海上世界"]["slot"], "晚上")
        self.assertTrue(all(by_name[n]["order"] == i + 1 for i, n in enumerate(["深圳湾公园", "深圳野生动物园", "海上世界"])))

    def test_ngong_ping_is_not_stacked_with_urban_daytime_sights(self) -> None:
        plan = self._plan("香港3天，想看海、拍照，节奏紧凑一点")
        for day in plan["days"]:
            names = [s["name"] for s in day["stops"]]
            if "昂坪360·天坛大佛" in names and len(names) > 1:
                self.assertEqual(names, ["昂坪360·天坛大佛", "庙街夜市"])
        self.assertTrue(all(not d["blank"] for d in plan["days"]))

    def test_multi_city_global_numbering(self) -> None:
        plan = self._plan("深圳2天 + 香港3天")
        self.assertEqual(plan["total_days"], 5)
        self.assertEqual([d["day"] for d in plan["days"]], [1, 2, 3, 4, 5])
        self.assertEqual([d["city"] for d in plan["days"]], ["深圳", "深圳", "香港", "香港", "香港"])
        self.assertEqual(plan["allocations"], [{"city": "深圳", "days": 2}, {"city": "香港", "days": 3}])
        self.assertEqual(plan["candidate_count"], 20)
        self.assertIn("深圳 2 天 + 香港 3 天", plan["title"])

    def test_more_days_than_route_spreads_without_duplicates(self) -> None:
        plan = self._plan("广州7天，带父母轻松游")
        names = [s["name"] for d in plan["days"] for s in d["stops"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(plan["days"]), 7)
        self.assertTrue(7 <= len(names) <= 10)
        # 七天比原路线四天宽裕，行程被摊开：多数天只安排一处。
        self.assertGreaterEqual(sum(1 for d in plan["days"] if len(d["stops"]) == 1), 4)
        self.assertTrue(all(len(d["stops"]) <= 2 for d in plan["days"]))

    def test_value_budget_prefers_free_and_low_cost(self) -> None:
        plan = self._plan("广州3天，喜欢历史和博物馆，预算有限")
        chosen = [s for d in plan["days"] for s in d["stops"]]
        self.assertTrue(chosen)
        self.assertTrue(all(s["price_tier"] <= 1 for s in chosen), [(s["name"], s["price_tier"]) for s in chosen])

    def test_all_fact_fields_are_grounded_in_source(self) -> None:
        plan = self._plan("广州4天")
        source = {r["景点名称"]: r for r in load_attractions()["广州"]}
        for day in plan["days"]:
            for stop in day["stops"]:
                original = source[stop["name"]]
                self.assertEqual(stop["reason"], original["推荐理由"])
                self.assertEqual(stop["ticket"], original["门票信息"])
                self.assertEqual(stop["notes"], original["注意事项"])
                self.assertEqual(stop["food"], original["美食推荐"])
                self.assertEqual(stop["transport"], original["交通衔接"])
                self.assertEqual(stop["source"], original["数据来源（备注）"])

    def test_new_city_dense_routes_keep_workbook_order_and_slots(self) -> None:
        chaozhou = self._plan("潮州2天")
        self.assertEqual(len(chaozhou["days"][0]["stops"]), 6)
        self.assertEqual([s["slot"] for s in chaozhou["days"][0]["stops"]], ["上午", "中午", "下午", "下午", "下午", "傍晚"])
        zhuhai = self._plan("珠海5天")
        self.assertEqual(len(zhuhai["days"][0]["stops"]), 5)
        foshan = self._plan("佛山4天")
        self.assertEqual([d["theme"] for d in foshan["days"]], [THEMES["佛山"][i] for i in range(1, 5)])
        zhaoqing = self._plan("肇庆3天")
        self.assertEqual(zhaoqing["days"][0]["stops"][-1]["slot"], "晚上")

    def test_zhuhai_family_sea_plan(self) -> None:
        plan = self._plan("珠海3天，带孩子看海")
        names = [s["name"] for d in plan["days"] for s in d["stops"]]
        self.assertIn("珠海长隆海洋王国", names)
        self.assertIn("情侣路", names)
        self.assertTrue({"海龟湾", "大亚湾", "东澳岛", "外伶仃岛", "淇澳岛"}.intersection(names))
        self.assertEqual(plan["traveler_labels"], ["亲子同行"])
        self.assertEqual(plan["interest_labels"], ["看海"])
        self.assertEqual(plan["selected_count"], 8)

    def test_huizhou_parents_sea_is_relaxed(self) -> None:
        plan = self._plan("惠州2天，带父母轻松游，想看海")
        self.assertEqual(plan["pace"], "relaxed")
        self.assertEqual(plan["selected_count"], 4)
        names = [s["name"] for d in plan["days"] for s in d["stops"]]
        self.assertTrue({"双月湾", "海龟湾", "大亚湾"}.issubset(set(names)))
        self.assertTrue(all(len(d["stops"]) <= 2 for d in plan["days"]))
        self.assertFalse(any("罗浮山" == n for n in names))

    def test_foshan_food_craft_and_shunde_district(self) -> None:
        plan = self._plan("佛山3天，想体验陶艺和美食")
        names = [s["name"] for d in plan["days"] for s in d["stops"]]
        self.assertIn("南风古灶", names)
        self.assertIn("岭南天地", names)
        self.assertIn("清晖园", names)
        self.assertEqual(plan["selected_count"], 8)
        self.assertIn("food", plan["interests"])
        self.assertIn("history", plan["interests"])
        shunde = self._plan("顺德3天，朋友同行，想吃喝和拍照")
        self.assertEqual(shunde["allocations"], [{"city": "佛山", "days": 3}])
        self.assertIn("顺德欢乐海岸PLUS", [s["name"] for d in shunde["days"] for s in d["stops"]])

    def test_chaozhou_must_go_exclusion_and_timing(self) -> None:
        plan = self._plan("潮州1天，想去广济桥和牌坊街，不去开元寺")
        names = [s["name"] for d in plan["days"] for s in d["stops"]]
        self.assertIn("广济桥", names)
        self.assertIn("牌坊街", names)
        self.assertNotIn("开元寺", names)
        self.assertEqual(plan["selected_count"], 5)
        excluded = next(item for item in plan["not_included"] if item["name"] == "开元寺")
        self.assertEqual(excluded["reason"], "按你的要求避开")

    def test_zhaoqing_nature_history_and_evening_slot(self) -> None:
        plan = self._plan("肇庆3天，想看山水和古迹")
        names = [s["name"] for d in plan["days"] for s in d["stops"]]
        self.assertTrue({"七星岩", "鼎湖山", "宋城墙", "端砚博物馆"}.issubset(set(names)))
        self.assertEqual(plan["selected_count"], 10)
        self.assertTrue({"nature", "history"}.issubset(set(plan["interests"])))
        self.assertEqual([s["slot"] for s in plan["days"][0]["stops"]], ["上午", "中午", "傍晚", "晚上"])

    def test_zhuhai_free_only_excludes_paid_and_mandatory_ferry_islands(self) -> None:
        plan = self._plan("珠海2天，只看免费景点")
        chosen = [s for d in plan["days"] for s in d["stops"]]
        self.assertTrue(chosen)
        self.assertTrue(all(s["price_tier"] == 0 for s in chosen))
        names = {s["name"] for s in chosen}
        for paid in ("珠海长隆海洋王国", "东澳岛", "外伶仃岛"):
            self.assertNotIn(paid, names)
        self.assertEqual(plan["selected_count"], 5)

    def test_multi_city_with_new_destinations(self) -> None:
        plan = self._plan("深圳2天 + 潮州2天")
        self.assertEqual(plan["total_days"], 4)
        self.assertEqual([d["city"] for d in plan["days"]], ["深圳", "深圳", "潮州", "潮州"])
        self.assertEqual([d["day"] for d in plan["days"]], [1, 2, 3, 4])
        self.assertEqual(plan["candidate_count"], 20)

    def test_recommendations_cover_new_cities(self) -> None:
        state = {"interests": ["sea"], "travelers": [], "budget": "any", "pace": "balanced", "pace_explicit": False, "must_go": [], "exclude": [], "avoid_tags": []}
        result = recommend("珠海", state, limit=None)
        names = [i["name"] for i in result["items"]]
        self.assertEqual(len(names), 10)
        self.assertIn("情侣路", names)
        # “看海”偏好会把带 sea 标签的目的地排到前面。
        self.assertTrue({"情侣路", "珠海渔女", "珠海长隆海洋王国"}.intersection(names[:4]))
        self.assertEqual(len(recommend("潮州", state, limit=None)["items"]), 10)


class ConversationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TravelAgent()

    def _send(self, message: str, state=None):
        return self.agent.handle(message, state)

    def test_empty_message_returns_welcome(self) -> None:
        r = self._send("", None)
        self.assertEqual(r["meta"]["intent"], "welcome")
        self.assertIn("岭南", r["reply"])
        self.assertIn("80", r["reply"])
        self.assertIn("潮州", r["reply"])
        self.assertEqual(len(r["chips"]), 4)
        self.assertEqual(r["state"]["cities"], [])

    def test_recommend_then_supply_days(self) -> None:
        r = self._send("深圳有什么好玩的？", None)
        self.assertEqual(r["meta"]["intent"], "recommend")
        self.assertEqual(len(r["recommendations"]["items"]), 6)
        self.assertEqual(r["state"]["cities"], [{"city": "深圳", "days": None}])
        self.assertIn("3天", r["chips"])
        r2 = self._send("3天", r["state"])
        self.assertEqual(r2["meta"]["intent"], "plan")
        self.assertEqual(r2["plan"]["title"], "深圳 3 天之旅")
        self.assertEqual(r2["plan"]["total_days"], 3)

    def test_free_recommendation_and_plain_all_query(self) -> None:
        r = self._send("香港有哪些免费景点", None)
        self.assertEqual(r["state"]["budget"], "free_only")
        self.assertEqual({i["name"] for i in r["recommendations"]["items"]}, {"尖沙咀海滨长廊·星光大道", "庙街夜市", "黄大仙祠"})
        r2 = self._send("广州有哪些景点", None)
        self.assertEqual(len(r2["recommendations"]["items"]), 10)

    def test_followups_do_not_mutate_preferences_or_plan(self) -> None:
        r1 = self._send("深圳3天，带父母轻松游", None)
        state = r1["state"]
        interests_before = list(state["interests"])
        r2 = self._send("第二天吃什么？", state)
        self.assertEqual(r2["meta"]["intent"], "followup")
        self.assertIsNone(r2["plan"])
        self.assertIn("仙湖植物园", r2["reply"])
        self.assertIn("海上世界", r2["reply"])
        self.assertEqual(r2["state"]["interests"], interests_before)
        self.assertEqual(r2["state"]["last_plan"], state["last_plan"])
        r3 = self._send("门票大概多少", r2["state"])
        self.assertIn("免费开放", r3["reply"])
        self.assertIn("20元", r3["reply"])

    def test_transport_followup_distinguishes_original_and_custom_days(self) -> None:
        r = self._send("深圳2天，带娃，想玩主题乐园和看动物", None)
        qa = self._send("整个行程交通怎么衔接", r["state"])
        self.assertIn("华侨城线", qa["reply"])
        self.assertIn("自选串联动线", qa["reply"])
        self.assertIn("实时地图", qa["reply"])

    def test_append_city_preserves_profile_and_avoids_false_preferences(self) -> None:
        r = self._send("深圳3天，带父母轻松游", None)
        self.assertEqual(r["state"]["interests"], [])
        r2 = self._send("加上香港2天", r["state"])
        self.assertEqual(r2["state"]["interests"], [])
        self.assertEqual(r2["state"]["travelers"], ["parents"])
        self.assertEqual(r2["state"]["cities"], [{"city": "深圳", "days": 3}, {"city": "香港", "days": 2}])
        self.assertEqual([d["city"] for d in r2["plan"]["days"]], ["深圳"] * 3 + ["香港"] * 2)

    def test_modify_pace_budget_and_days(self) -> None:
        r = self._send("深圳3天，带父母", None)
        self.assertEqual(r["plan"]["pace"], "relaxed")  # 带父母时默认轻松
        r = self._send("改成均衡节奏", r["state"])
        self.assertEqual(r["plan"]["pace"], "balanced")
        before = r["plan"]["selected_count"]
        r = self._send("只看免费景点", r["state"])
        self.assertEqual(r["state"]["budget"], "free_only")
        self.assertTrue(all(s["price_tier"] == 0 for d in r["plan"]["days"] for s in d["stops"]))
        r = self._send("放宽预算", r["state"])
        self.assertEqual(r["state"]["budget"], "any")
        self.assertGreaterEqual(r["plan"]["selected_count"], before)
        r = self._send("再轻松一点", r["state"])
        self.assertEqual(r["state"]["pace"], "relaxed")
        r = self._send("多玩一天", r["state"])
        self.assertEqual(r["state"]["cities"], [{"city": "深圳", "days": 4}])

    def test_exclude_then_must_override_and_city_removal(self) -> None:
        r = self._send("深圳3天，带父母轻松游，不想去深圳欢乐谷", None)
        self.assertIn("深圳欢乐谷", r["state"]["exclude"])
        r = self._send("想去欢乐谷", r["state"])
        self.assertIn("深圳欢乐谷", r["state"]["must_go"])
        self.assertNotIn("深圳欢乐谷", r["state"]["exclude"])
        self.assertIn("深圳欢乐谷", [s["name"] for d in r["plan"]["days"] for s in d["stops"]])
        r = self._send("加上香港2天", r["state"])
        r = self._send("去掉香港", r["state"])
        self.assertEqual(r["state"]["cities"], [{"city": "深圳", "days": 3}])
        self.assertEqual(r["plan"]["title"], "深圳 3 天之旅")
        # 香港被移除，但深圳仍在，所以用户对深圳欢乐谷的点名仍然保留。
        self.assertIn("深圳欢乐谷", r["state"]["must_go"])
        r2 = self._send("去掉深圳", r["state"])
        self.assertEqual(r2["meta"]["intent"], "clarify")
        self.assertIn("至少", r2["reply"])
        r3 = self._send("去掉香港", r["state"])
        self.assertIn("本来就没有", r3["reply"])

    def test_switch_city_clears_city_specific_constraints_but_keeps_style(self) -> None:
        r = self._send("深圳3天，带父母，想去世界之窗", None)
        r = self._send("换成香港3天", r["state"])
        self.assertEqual(r["state"]["cities"], [{"city": "香港", "days": 3}])
        self.assertEqual(r["state"]["must_go"], [])
        self.assertEqual(r["state"]["travelers"], ["parents"])
        self.assertEqual(r["plan"]["allocations"], [{"city": "香港", "days": 3}])

    def test_ambiguous_multi_city_gets_split_suggestions(self) -> None:
        r = self._send("我想去深圳和香港玩5天", None)
        self.assertEqual(r["meta"]["intent"], "clarify")
        self.assertEqual(r["state"]["cities"], [{"city": "深圳", "days": None}, {"city": "香港", "days": None}])
        self.assertIn("深圳2天 + 香港3天", r["chips"])
        self.assertIn("深圳3天 + 香港2天", r["chips"])
        self.assertIsNone(r["plan"])
        r2 = self._send(r["chips"][0], r["state"])
        self.assertEqual(r2["meta"]["intent"], "plan")
        self.assertEqual(r2["plan"]["title"], "深圳 2 天 + 香港 3 天 · 联游")

    def test_fill_missing_city_days(self) -> None:
        r = self._send("深圳2天 + 香港", None)
        self.assertEqual(r["state"]["cities"], [{"city": "深圳", "days": 2}, {"city": "香港", "days": None}])
        self.assertIn("香港", r["reply"])
        self.assertIn("香港3天", r["chips"])
        r2 = self._send("香港3天", r["state"])
        self.assertEqual(r2["state"]["cities"], [{"city": "深圳", "days": 2}, {"city": "香港", "days": 3}])
        self.assertIsNotNone(r2["plan"])

    def test_append_city_without_days_from_existing_plan_does_not_crash(self) -> None:
        r = self._send("深圳3天，带父母轻松游", None)
        r2 = self._send("加上香港", r["state"])
        self.assertEqual(r2["state"]["cities"], [{"city": "深圳", "days": 3}, {"city": "香港", "days": None}])
        self.assertEqual(r2["meta"]["intent"], "clarify")
        self.assertIn("香港", r2["reply"])
        r3 = self._send("香港2天", r2["state"])
        self.assertEqual(r3["state"]["cities"], [{"city": "深圳", "days": 3}, {"city": "香港", "days": 2}])
        self.assertEqual(r3["plan"]["total_days"], 5)
        # 已经排好的天数不应被一条含糊的“再加同一座城”清空。
        r4 = self._send("再加上深圳", r3["state"])
        self.assertEqual(r4["state"]["cities"], [{"city": "深圳", "days": 3}, {"city": "香港", "days": 2}])
        self.assertEqual(r4["state"]["last_plan"], r3["plan"])

    def test_out_of_scope_and_capabilities(self) -> None:
        r = self._send("西安3天", None)
        self.assertEqual(r["meta"]["intent"], "out_of_scope")
        self.assertIsNone(r["plan"])
        self.assertEqual(r["state"]["cities"], [])
        r = self._send("你能做什么", None)
        self.assertEqual(r["meta"]["intent"], "capability")
        self.assertIn("查景点", r["reply"])
        r = self._send("有哪些城市", None)
        self.assertEqual(r["meta"]["intent"], "cities")
        self.assertIn("深圳", r["reply"])
        self.assertIn("香港", r["reply"])
        for city in ("佛山", "珠海", "惠州", "潮州", "肇庆"):
            self.assertIn(city, r["reply"])
        # 新加入的五座城市不应再被当成“不在服务范围”。
        self.assertEqual(self._send("潮州2天", None)["meta"]["intent"], "plan")

    def test_greeting_thanks_and_reset(self) -> None:
        r = self._send("你好", None)
        self.assertEqual(r["meta"]["intent"], "welcome")
        r = self._send("北京3天", None)
        self.assertEqual(r["meta"]["intent"], "out_of_scope")
        plan_r = self._send("广州2天，想吃喝和拍照", None)
        thank = self._send("谢谢", plan_r["state"])
        self.assertEqual(thank["meta"]["intent"], "thanks")
        self.assertEqual(thank["state"]["cities"], [{"city": "广州", "days": 2}])
        reset = self._send("重新开始", plan_r["state"])
        self.assertEqual(reset["state"]["cities"], [])
        self.assertIsNone(reset["state"]["last_plan"])

    def test_followup_after_recommendation_keeps_city(self) -> None:
        r = self._send("香港有哪些免费景点", None)
        r2 = self._send("带父母轻松玩3天", r["state"])
        self.assertEqual(r2["state"]["cities"], [{"city": "香港", "days": 3}])
        self.assertEqual(r2["state"]["travelers"], ["parents"])
        self.assertEqual(r2["state"]["budget"], "free_only")
        self.assertEqual(r2["meta"]["intent"], "plan")

    def test_state_normalization_rejects_malformed_client_data(self) -> None:
        malicious = {"cities": [{"city": "上海", "days": 2}, {"city": "深圳", "days": "999"}, {"city": "深圳", "days": 3}], "interest": "x", "budget": "unlimited", "travelers": ["hacker"], "must_go": ["<script>"], "last_plan": "not a plan"}
        r = self._send("你好", malicious)
        self.assertEqual(r["state"]["cities"], [{"city": "深圳", "days": None}])
        self.assertEqual(r["state"]["travelers"], [])
        self.assertEqual(r["state"]["budget"], "any")
        self.assertEqual(r["state"]["must_go"], [])
        self.assertIsNone(r["state"]["last_plan"])

    def test_new_city_followups_and_edits(self) -> None:
        r = self._send("潮州2天，逛古城寻味", None)
        self.assertEqual(r["meta"]["intent"], "plan")
        self.assertEqual(r["plan"]["selected_count"], 10)
        qa = self._send("第二天吃什么？", r["state"])
        self.assertEqual(qa["meta"]["intent"], "followup")
        self.assertIn("韩文公祠", qa["reply"])
        self.assertIn("龙湖古寨", qa["reply"])
        added = self._send("加上香港2天", r["state"])
        self.assertEqual(added["state"]["cities"], [{"city": "潮州", "days": 2}, {"city": "香港", "days": 2}])
        removed = self._send("去掉潮州", added["state"])
        self.assertEqual(removed["state"]["cities"], [{"city": "香港", "days": 2}])
        self.assertEqual(removed["plan"]["title"], "香港 2 天之旅")

    def test_zhuhai_kids_prompt_and_no_false_unsupported(self) -> None:
        r = self._send("珠海3天，带孩子看海", None)
        self.assertEqual(r["meta"]["intent"], "plan")
        self.assertEqual(r["state"]["travelers"], ["kids"])
        self.assertEqual(r["state"]["interests"], ["sea"])
        self.assertIn("珠海长隆海洋王国", [s["name"] for d in r["plan"]["days"] for s in d["stops"]])


class DummyLLM:
    def __init__(self, result: str | None) -> None:
        self.result = result

    def polish_plan(self, base_reply: str, plan: dict, state: dict) -> str | None:
        return self.result


class LLMHookTests(unittest.TestCase):
    def test_llm_only_rewrites_when_successful(self) -> None:
        r = TravelAgent(llm=DummyLLM("**润色后的回复**：第一天从莲花山公园开始。")).handle("深圳3天，带父母轻松游", None)
        self.assertEqual(r["reply"], "**润色后的回复**：第一天从莲花山公园开始。")
        self.assertEqual(r["meta"]["engine"], "local+llm")
        self.assertEqual(r["plan"]["selected_count"], 5)
        fallback = TravelAgent(llm=DummyLLM(None)).handle("深圳3天，带父母轻松游", None)
        self.assertIn("已经根据你的需求排好了", fallback["reply"])
        self.assertEqual(fallback["meta"]["engine"], "local+nlu")


class HttpApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from server import create_server

        cls.server = create_server("127.0.0.1", 0, use_llm=False)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def _url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def _post(self, payload: bytes, path: str = "/api/chat"):
        request = urllib.request.Request(self._url(path), data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.headers, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, error.headers, json.loads(error.read().decode("utf-8"))

    def test_status_and_static_assets(self) -> None:
        with urllib.request.urlopen(self._url("/api/status"), timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            self.assertEqual(data["engine"]["mode"], "local")
            self.assertEqual([c["count"] for c in data["catalog"]], [10] * 8)
            self.assertEqual(data["snapshot_date"], "2026-12-26")
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])
        for path, content_type in (("/", "text/html"), ("/styles.css", "text/css"), ("/app.js", "text/javascript"), ("/favicon.svg", "image/svg+xml")):
            with urllib.request.urlopen(self._url(path), timeout=5) as response:
                self.assertEqual(response.status, 200)
                self.assertIn(content_type, response.headers["Content-Type"])
                self.assertTrue(response.read())

    def test_chat_round_trip_and_state_continuation(self) -> None:
        status, headers, data = self._post(json.dumps({"message": "深圳3天，带父母轻松游", "state": None}, ensure_ascii=False).encode("utf-8"))
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertTrue(data["ok"])
        self.assertEqual(data["plan"]["title"], "深圳 3 天之旅")
        self.assertEqual(data["state"]["travelers"], ["parents"])
        status2, _, data2 = self._post(json.dumps({"message": "第二天吃什么", "state": data["state"]}, ensure_ascii=False).encode("utf-8"))
        self.assertEqual(status2, 200)
        self.assertEqual(data2["meta"]["intent"], "followup")
        self.assertIsNone(data2["plan"])
        self.assertIn("仙湖植物园", data2["reply"])

    def test_invalid_requests_and_path_traversal(self) -> None:
        status, _, data = self._post(b"{not-json")
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        status, _, data = self._post(json.dumps({"message": 123}).encode("utf-8"))
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["code"], "invalid_message")
        status, _, data = self._post(json.dumps({"message": "x" * 1300}).encode("utf-8"))
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["code"], "message_too_long")
        status, _, data = self._post(b"{}", path="/api/unknown")
        self.assertEqual(status, 404)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self._url("/..%2fserver.py"), timeout=5)
        self.assertEqual(ctx.exception.code, 404)

    def test_html_and_javascript_reference_expected_controls(self) -> None:
        with urllib.request.urlopen(self._url("/"), timeout=5) as response:
            html = response.read().decode("utf-8")
        with urllib.request.urlopen(self._url("/app.js"), timeout=5) as response:
            js = response.read().decode("utf-8")
        for control_id in ("chatMessages", "messageInput", "sendBtn", "boardContent", "mobileBoardToggle", "mobileBoardClose", "recentList", "newChatBtn"):
            self.assertIn(f'id="{control_id}"', html)
            self.assertIn(f'"{control_id}"', js)
        self.assertNotIn("http://", js)  # 前端不加载外部脚本或资源
        self.assertNotIn("https://", js)
        for city in CITIES:
            self.assertIn(city, js)
        self.assertIn("2026-12-26", js)


if __name__ == "__main__":
    unittest.main(verbosity=2)
