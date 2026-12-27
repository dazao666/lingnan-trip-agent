"""轻量中文理解层：把自然语言拆成可合并的旅行偏好。

不依赖云端模型即可工作；复杂、口语化的表达也可以交给可选的大模型补全。
"""
from __future__ import annotations

import re
from typing import Any

from .data import CITIES, INTERESTS, TRAVELER_LABELS, load_attractions

CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}

UNSUPPORTED = (
    "上海", "北京", "成都", "重庆", "杭州", "西安", "南京", "苏州", "武汉", "长沙",
    "厦门", "三亚", "澳门", "东莞", "中山", "江门", "汕头", "揭阳", "汕尾", "云浮", "阳江", "茂名", "湛江", "清远", "韶关", "梅州", "河源",
    "桂林", "大理", "丽江", "青岛", "天津", "郑州", "昆明", "拉萨", "哈尔滨", "沈阳", "大连",
    "乌鲁木齐", "贵阳", "南宁", "海口", "福州", "泉州", "宁波", "无锡", "常州", "扬州", "绍兴",
)

CITY_PATTERN = re.compile(
    r"深圳|鹏城|shenzhen|广州|羊城|guangzhou|香港特别行政区|香港|hong\s*kong|(?<![a-z])hk(?![a-z])"
    r"|佛山|顺德|foshan|珠海|zhuhai|惠州|huizhou|潮州|chaozhou|肇庆|zhaoqing",
    re.I,
)

ALIAS_MAP = {
    "深圳": "深圳", "鹏城": "深圳", "shenzhen": "深圳",
    "广州": "广州", "羊城": "广州", "guangzhou": "广州",
    "香港": "香港", "香港特别行政区": "香港", "hongkong": "香港", "hong kong": "香港", "hk": "香港",
    "佛山": "佛山", "顺德": "佛山", "foshan": "佛山",
    "珠海": "珠海", "zhuhai": "珠海",
    "惠州": "惠州", "huizhou": "惠州",
    "潮州": "潮州", "chaozhou": "潮州",
    "肇庆": "肇庆", "zhaoqing": "肇庆",
}

# 长别名优先，避免“香港迪士尼乐园”被短别名截断。
ATTRACTION_ALIASES: dict[str, list[tuple[str, str]]] = {
    "深圳": [
        ("世界之窗", "世界之窗"),
        ("深圳欢乐谷", "深圳欢乐谷"), ("欢乐谷", "深圳欢乐谷"),
        ("锦绣中华·中国民俗文化村", "锦绣中华·中国民俗文化村"), ("锦绣中华民俗村", "锦绣中华·中国民俗文化村"), ("锦绣中华", "锦绣中华·中国民俗文化村"), ("民俗村", "锦绣中华·中国民俗文化村"),
        ("东部华侨城", "东部华侨城（大侠谷·茶溪谷）"), ("大侠谷", "东部华侨城（大侠谷·茶溪谷）"), ("茶溪谷", "东部华侨城（大侠谷·茶溪谷）"),
        ("深圳湾公园", "深圳湾公园"), ("深圳湾", "深圳湾公园"),
        ("莲花山公园", "莲花山公园"), ("莲花山", "莲花山公园"),
        ("大梅沙海滨公园", "大梅沙海滨公园"), ("大梅沙", "大梅沙海滨公园"), ("梅沙", "大梅沙海滨公园"),
        ("深圳野生动物园", "深圳野生动物园"),
        ("海上世界", "海上世界"), ("海上世界文化艺术中心", "海上世界"),
        ("仙湖植物园", "仙湖植物园"), ("仙湖", "仙湖植物园"),
    ],
    "广州": [
        ("广州塔", "广州塔（小蛮腰）"), ("小蛮腰", "广州塔（小蛮腰）"),
        ("陈家祠", "陈家祠（广东民间工艺博物馆）"), ("广东民间工艺博物馆", "陈家祠（广东民间工艺博物馆）"),
        ("沙面", "沙面"),
        ("越秀公园", "越秀公园"), ("越秀山", "越秀公园"),
        ("白云山", "白云山"),
        ("长隆野生动物世界", "长隆野生动物世界"), ("长隆", "长隆野生动物世界"), ("野生动物世界", "长隆野生动物世界"),
        ("北京路步行街", "北京路步行街"), ("北京路", "北京路步行街"),
        ("黄埔军校旧址纪念馆", "黄埔军校旧址纪念馆"), ("黄埔军校", "黄埔军校旧址纪念馆"),
        ("南越王博物院", "南越王博物院（王墓展区）"), ("南越王墓", "南越王博物院（王墓展区）"), ("南越王", "南越王博物院（王墓展区）"),
        ("广东省博物馆", "广东省博物馆"), ("粤博", "广东省博物馆"), ("省博", "广东省博物馆"),
    ],
    "香港": [
        ("香港迪士尼乐园", "香港迪士尼乐园"), ("香港迪士尼", "香港迪士尼乐园"), ("迪士尼", "香港迪士尼乐园"),
        ("香港海洋公园", "香港海洋公园"), ("海洋公园", "香港海洋公园"),
        ("太平山顶", "太平山顶（山顶缆车·凌霄阁）"), ("山顶缆车", "太平山顶（山顶缆车·凌霄阁）"), ("凌霄阁", "太平山顶（山顶缆车·凌霄阁）"), ("太平山", "太平山顶（山顶缆车·凌霄阁）"),
        ("天星小轮", "天星小轮（中环—尖沙咀）"),
        ("尖沙咀海滨长廊", "尖沙咀海滨长廊·星光大道"), ("星光大道", "尖沙咀海滨长廊·星光大道"), ("尖沙咀海滨", "尖沙咀海滨长廊·星光大道"),
        ("昂坪360", "昂坪360·天坛大佛"), ("天坛大佛", "昂坪360·天坛大佛"), ("昂坪", "昂坪360·天坛大佛"),
        ("黄大仙祠", "黄大仙祠"), ("黄大仙", "黄大仙祠"),
        ("庙街夜市", "庙街夜市"), ("庙街", "庙街夜市"),
        ("m+博物馆", "M+博物馆（西九文化区）"), ("m+", "M+博物馆（西九文化区）"),
        ("香港故宫文化博物馆", "香港故宫文化博物馆"), ("香港故宫", "香港故宫文化博物馆"), ("故宫", "香港故宫文化博物馆"),
    ],
    "佛山": [
        ("佛山祖庙", "佛山祖庙"), ("祖庙", "佛山祖庙"),
        ("岭南天地", "岭南天地"),
        ("清晖园", "清晖园"),
        ("南风古灶", "南风古灶"),
        ("西樵山", "西樵山"),
        ("南海影视城", "南海影视城"),
        ("长鹿旅游休博园", "长鹿旅游休博园"), ("长鹿休博园", "长鹿旅游休博园"), ("长鹿", "长鹿旅游休博园"),
        ("顺德欢乐海岸PLUS", "顺德欢乐海岸PLUS"), ("欢乐海岸PLUS", "顺德欢乐海岸PLUS"), ("顺德欢乐海岸", "顺德欢乐海岸PLUS"),
        ("佛山梁园", "佛山梁园"), ("梁园", "佛山梁园"),
        ("逢简水乡", "逢简水乡"), ("逢简", "逢简水乡"),
    ],
    "珠海": [
        ("珠海长隆海洋王国", "珠海长隆海洋王国"), ("长隆海洋王国", "珠海长隆海洋王国"), ("珠海长隆", "珠海长隆海洋王国"), ("海洋王国", "珠海长隆海洋王国"),
        ("情侣路", "情侣路"), ("珠海渔女", "珠海渔女"), ("渔女", "珠海渔女"),
        ("珠海大剧院", "珠海大剧院（日月贝）"), ("日月贝", "珠海大剧院（日月贝）"), ("野狸岛", "珠海大剧院（日月贝）"),
        ("圆明新园", "圆明新园"),
        ("港珠澳大桥", "港珠澳大桥（珠海口岸）"), ("珠海口岸", "港珠澳大桥（珠海口岸）"),
        ("东澳岛", "东澳岛"), ("外伶仃岛", "外伶仃岛"),
        ("唐家古镇", "唐家古镇"), ("唐家湾古镇", "唐家古镇"),
        ("淇澳岛", "淇澳岛"), ("淇澳", "淇澳岛"),
    ],
    "惠州": [
        ("惠州西湖", "惠州西湖"), ("罗浮山", "罗浮山"), ("巽寮湾", "巽寮湾"), ("双月湾", "双月湾"), ("海龟湾", "海龟湾"),
        ("天后宫（岭南民俗文化街）", "天后宫（岭南民俗文化街）"), ("岭南民俗文化街", "天后宫（岭南民俗文化街）"), ("天后宫", "天后宫（岭南民俗文化街）"),
        ("水东街", "水东街"),
        ("惠州东坡祠", "惠州东坡祠"), ("东坡祠", "惠州东坡祠"),
        ("红花湖", "红花湖"), ("大亚湾", "大亚湾"),
    ],
    "潮州": [
        ("广济门城楼", "广济门城楼"), ("广济门", "广济门城楼"), ("广济桥", "广济桥"),
        ("牌坊街", "牌坊街"), ("开元寺", "开元寺"),
        ("己略黄公祠", "己略黄公祠"), ("黄公祠", "己略黄公祠"),
        ("古城墙·滨江长廊", "古城墙·滨江长廊"), ("滨江长廊", "古城墙·滨江长廊"), ("古城墙", "古城墙·滨江长廊"),
        ("韩文公祠", "韩文公祠"), ("北阁佛灯", "北阁佛灯"),
        ("潮州西湖", "潮州西湖"), ("龙湖古寨", "龙湖古寨"),
    ],
    "肇庆": [
        ("七星岩", "七星岩"), ("鼎湖山", "鼎湖山"), ("宋城墙", "宋城墙"), ("梅庵", "梅庵"), ("阅江楼", "阅江楼"),
        ("星湖湿地公园", "星湖湿地公园"), ("星湖湿地", "星湖湿地公园"),
        ("紫荆西堤文创街区", "紫荆西堤文创街区"), ("紫荆西堤", "紫荆西堤文创街区"),
        ("包公文化园", "包公文化园"), ("端砚博物馆", "端砚博物馆"), ("砚洲岛", "砚洲岛"),
    ],
}

_ALIAS_INDEX: list[tuple[str, str, str]] = []
for _city, _items in ATTRACTION_ALIASES.items():
    for _alias, _full in _items:
        _ALIAS_INDEX.append((_alias, _city, _full))
# M+ 等拉丁别名大小写不敏感；长度排序让长名优先。
_ALIAS_INDEX.sort(key=lambda item: len(item[0]), reverse=True)
_ALIAS_RE = re.compile("|".join(re.escape(alias) for alias, _, _ in _ALIAS_INDEX), re.I)
_ALIAS_LOOKUP = {(alias.lower(), city): full for alias, city, full in _ALIAS_INDEX}

_MUST_RE = re.compile(r"(?:一定要去|必须去|必去|不能错过|别错过|不要错过|想去|想要去|想去看|要去|要去打卡|想打卡|想玩|要玩|安排上|加上|再加|还要去|还想去|顺便去|顺道去|再去|重点安排)(?:一下|看看|逛逛|玩)?")
_EXCLUDE_RE = re.compile(r"(?:不想去|不想要去|不要去|别去|不去|不安排|不要安排|别安排|排除|避开|跳过|去掉|除了|除去|不感兴趣|不喜欢|不看|不玩|不逛)")


def chinese_to_int(text: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if all(ch in CN_NUM or ch == "十" for ch in text):
        if "十" in text:
            left, _, right = text.partition("十")
            tens = CN_NUM.get(left, 1) if left else 1
            ones = CN_NUM.get(right, 0) if right else 0
            return tens * 10 + ones
        if len(text) == 1:
            return CN_NUM.get(text)
        # “两三”之类模糊数不当作确定天数
        return None
    return None


NUM_TOKEN = r"(?:\d{1,2}|[一二两三四五六七八九十]{1,3})"
DURATION_RE = re.compile(rf"(?<!第)(?<!最后)(?<!每)(?<!隔)({NUM_TOKEN})\s*(?:天|日游|晚(?![餐上饭]))")
DELTA_PLUS_RE = re.compile(rf"(?:多(?:玩|待|留|住|安排)?|再(?:加|多玩|多待|多留|住)|加|增加|延长)({NUM_TOKEN})\s*天")
DELTA_MINUS_RE = re.compile(rf"(?:少(?:玩|待|留|住|安排)?|减(?:少)?|缩短)({NUM_TOKEN})\s*天")


def _find_city_mentions(text: str) -> list[dict[str, Any]]:
    mentions: list[dict[str, Any]] = []
    for m in CITY_PATTERN.finditer(text):
        raw = re.sub(r"\s+", "", m.group(0)).lower()
        city = ALIAS_MAP.get(raw)
        if city:
            mentions.append({"city": city, "start": m.start(), "end": m.end()})
    return mentions


def _parse_day_durations(text: str, mentions: list[dict[str, Any]]) -> dict[str, Any]:
    """解析总天数、分城市天数以及“多玩一天”这类相对调整。"""
    info: dict[str, Any] = {"city_days": {}, "total_days": None, "day_delta": None, "shared_total": None, "raw_duration": None}
    delta_sign = 0
    delta_value: int | None = None
    masked = text
    for regex, sign in ((DELTA_PLUS_RE, 1), (DELTA_MINUS_RE, -1)):
        for m in reversed(list(regex.finditer(masked))):
            value = chinese_to_int(m.group(1))
            if value is not None:
                delta_sign, delta_value = sign, value
                masked = masked[:m.start()] + ("　" * (m.end() - m.start())) + masked[m.end():]
    if delta_value is not None:
        info["day_delta"] = delta_sign * delta_value

    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for mention in mentions:
        if mention["city"] not in seen:
            seen.add(mention["city"])
            unique.append(mention)

    if not unique:
        m = DURATION_RE.search(masked)
        if m:
            value = chinese_to_int(m.group(1))
            if value and 1 <= value <= 30:
                info["total_days"] = value
                info["raw_duration"] = m.group(0)
        elif re.search(r"周末", masked):
            info["total_days"] = 2
            info["raw_duration"] = "周末"
        return info

    if len(unique) == 1:
        m = DURATION_RE.search(masked)
        if m:
            value = chinese_to_int(m.group(1))
            if value and 1 <= value <= 30:
                info["city_days"][unique[0]["city"]] = value
                info["total_days"] = value
                info["raw_duration"] = m.group(0)
        elif re.search(r"周末", masked):
            info["city_days"][unique[0]["city"]] = 2
            info["total_days"] = 2
            info["raw_duration"] = "周末"
        return info

    # 多城市：按每个城市出现到下一个城市出现之间的片段寻找天数。
    city_segments: dict[str, tuple[int, int]] = {}
    for idx, mention in enumerate(unique):
        # 用该城市最后一次提到的位置寻找紧随其后的天数更符合口语，例如“先去深圳再去香港3天”。
        occurrences = [m for m in mentions if m["city"] == mention["city"]]
        pos = occurrences[-1]
        next_starts = [m["start"] for m in mentions if m["start"] > pos["end"]]
        seg_end = min(next_starts) if next_starts else len(masked)
        city_segments[mention["city"]] = (pos["end"], seg_end)

    found: list[str] = []
    for city, (start, end) in city_segments.items():
        m = DURATION_RE.search(masked[start:end])
        if m:
            value = chinese_to_int(m.group(1))
            if value and 1 <= value <= 30:
                info["city_days"][city] = value
                found.append(city)
    last_city = unique[-1]["city"]
    if len(found) == 1 and found[0] == last_city:
        # “深圳和香港玩5天”通常指总天数，而非只给最后一个城市 5 天。
        info["shared_total"] = info["city_days"].pop(last_city)
        info["total_days"] = info["shared_total"]
    elif found and len(found) == len(unique):
        info["total_days"] = sum(info["city_days"].values())
    return info


def _parse_preferences(text: str, mentions: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "interests": [], "travelers": [], "pace": None, "budget": None,
        "must_go": [], "exclude": [], "avoid_tags": [], "negated_interests": [],
    }
    low = text.lower()

    # 同行人
    if re.search(r"父母|爸妈|老爸老妈|爹妈|老人|长辈|带爸妈|带父母|岳父|岳母|公公|婆婆", text):
        result["travelers"].append("parents")
    if re.search(r"孩子|小朋友|儿童|带娃|亲子|宝宝|小孩|儿子|女儿", text):
        result["travelers"].append("kids")
    if re.search(r"情侣|男朋友|女朋友|男友|女友|老公|老婆|爱人|对象|蜜月|约会|二人世界|订婚|结婚纪念", text):
        result["travelers"].append("couple")
    friends_text = re.sub(r"男朋友|女朋友|男友|女友|对象", "", text)
    if re.search(r"朋友|闺蜜|兄弟|同学|同事|结伴|毕业游|团建|好友", friends_text):
        result["travelers"].append("friends")
    if re.search(r"独自|一个人|单人游|独自去|solo|独行|自己去", text, re.I):
        result["travelers"].append("solo")

    # 节奏
    if re.search(r"特种兵|暴走|高强度|尽量多|多去几个|多玩几个|多打卡|全都想|全都要|一个都不落|不要浪费|别太轻松|紧凑一点|紧凑些|排满一点|充实一点|充实些|想充实|折腾", text):
        result["pace"] = "packed"
    elif re.search(r"适中|均衡|正常节奏|不紧不慢|劳逸结合|平衡一点|标准节奏", text):
        result["pace"] = "balanced"
    elif re.search(r"轻松|慢一点|慢慢|慢游|悠闲|休闲|不累|不要太累|别太累|不要太赶|不赶|慢节奏|佛系|放松|松弛|随性|别太满|不要太满|少走点|别太折腾", text):
        result["pace"] = "relaxed"

    # 预算
    if re.search(r"预算不限|不限预算|不限制预算|预算充足|不差钱|不用只看免费|不用免费|可以付费|付费也(?:行|可以)|放宽预算|价钱无所谓", text):
        result["budget"] = "any"
    elif re.search(r"只看免费|只要免费|只去免费|只玩免费|全(?:部)?免费|都(?:要)?免费|不花钱|0元|零元|免费景点|免费的景点|哪些免费|有什么免费|哪些是免费|免费的吗|免费的有|预算[^，。；]{0,5}免费|尽量免费|优先免费|以免费为主|穷游", text):
        result["budget"] = "free_only"
    elif re.search(r"省钱|性价比|预算有限|预算不多|便宜|平价|不贵|不要太贵|别太贵|学生党|控制预算|省点|经济实惠|花少点", text):
        result["budget"] = "value"

    # 兴趣（记录命中的原词，之后才能区分“想看自然”与“不想爬山”）
    interest_hits: dict[str, list[str]] = {}
    for key, spec in INTERESTS.items():
        if key == "family":
            continue  # 由“同行人=亲子”统一计分
        for keyword in spec["keywords"]:
            if keyword == "公园":
                patron = re.search(r"(?<!主题)公园", text)
                if patron:
                    interest_hits.setdefault(key, []).append(keyword)
                    break
            elif keyword.lower() in low:
                interest_hits.setdefault(key, []).append(keyword)
        if interest_hits.get(key):
            result["interests"].append(key)

    # 否定掉的兴趣
    negated_map = {
        "sea": r"不想看海|不要看海|不去海边|不去看海|不要海边|不下海|不玩水|不去沙滩",
        "food": r"不想逛吃|不要小吃|不想吃小吃|不吃夜市",
        "shopping": r"不想逛街|不要逛街|不购物|不买东西",
        "night": r"不想看夜景|不要夜景|晚上不出门|不熬夜",
        "theme": r"不去游乐园|不想去游乐园|不要去?游乐园|不玩主题乐园|不想去主题乐园|不玩机动游戏|不坐过山车|不要刺激项目|不玩刺激项目|不去游乐场",
        "thrill": r"不玩刺激|不要刺激|不想玩刺激|不敢玩过山车|不坐过山车",
        "museum": r"不看展|不想去博物馆|不去博物馆|不进博物馆",
        "temple": r"不祈福|不想去寺庙|不去庙里|不进庙|不拜佛",
        "photo": r"不想拍照|不要拍照|不爱拍照|拍照无所谓",
        "animals": r"不看动物|不想去动物园",
    }
    for key, pattern in negated_map.items():
        if re.search(pattern, text):
            if key in result["interests"]:
                result["interests"].remove(key)
            result["negated_interests"].append(key)
    # “不想爬山/不徒步”是活动层面的避雷
    if re.search(r"不爬山|不想爬山|不要爬山|不去爬山|不登山|不想登山|不要登山|不去登山|不徒步|不想徒步|不要徒步|不去徒步|不走太多|少走路|不想走太多|腿脚不好|膝盖不好|不要暴走", text):
        result["avoid_tags"].append("hiking")
        nature_hits = set(interest_hits.get("nature", []))
        # 只命中“爬山/登山/徒步”等被否定活动时，不把自然风光当作正向偏好。
        if nature_hits and nature_hits.issubset({"爬山", "登山", "徒步", "登高", "山景"}):
            result["interests"] = [i for i in result["interests"] if i != "nature"]
    if re.search(r"不想去乐园|不要去乐园|不玩机动游戏|不坐过山车|不要刺激项目|不玩刺激项目|不去游乐场|不要刺激|不玩刺激|不想玩刺激", text) or "theme" in result["negated_interests"]:
        result["avoid_tags"].extend(["thrill", "theme"])
        result["interests"] = [i for i in result["interests"] if i not in ("theme", "thrill")]
    if re.search(r"不去海边|不想看海|不要去海边|不看海|不下海", text):
        if "sea" not in result["negated_interests"]:
            result["negated_interests"].append("sea")
        result["avoid_tags"].append("sea")
        result["interests"] = [i for i in result["interests"] if i != "sea"]

    # 明确提到的景点：区分“想去”与“不想去”
    supported = set(mentions_city for mentions_city in CITIES)
    found_spots: list[dict[str, Any]] = []
    for m in _ALIAS_RE.finditer(text):
        alias_raw = m.group(0)
        # 只为真实存在的别名查找全名，避免大小写和空格差异。
        matched = None
        for alias, city, full in _ALIAS_INDEX:
            if alias.lower() == alias_raw.lower():
                matched = (city, full)
                break
        if not matched:
            continue
        city, full = matched
        prefix = text[max(0, m.start() - 12):m.start()]
        # 保留最近一次语气词，避免“不想去迪士尼，想去海洋公园”互相影响。
        # “不想去/不想要去”里包含了“想去/想要去”的字面片段，先排除被否定的语气词。
        must_match = [
            mm for mm in _MUST_RE.finditer(prefix)
            if not (mm.start() > 0 and prefix[mm.start() - 1] in "不别勿没")
        ]
        exclude_match = list(_EXCLUDE_RE.finditer(prefix))
        must_pos = must_match[-1].start() if must_match else -1
        excl_pos = exclude_match[-1].start() if exclude_match else -1
        # “不要错过”属于肯定，已在 _MUST_RE 中；若前面还有“不想去”等仍以最近语气为准。
        if must_pos > excl_pos:
            found_spots.append({"city": city, "name": full, "mode": "must"})
        elif excl_pos >= 0:
            # 否定词与景点之间不能跨过逗号或另一个景点。
            tail = prefix[excl_pos:]
            if not re.search(r"[，。；,.!?！？]", tail):
                found_spots.append({"city": city, "name": full, "mode": "exclude"})
            else:
                found_spots.append({"city": city, "name": full, "mode": "must"})
        else:
            # 直接点名通常代表“想安排”；“不去/排除”等已由上面的分支处理。
            # 问句“欢乐谷刺激吗？”不是规划指令，不强行绑定为必去。
            if not must_match and re.search(r"(吗|呢|怎么样|好不好|适合.{0,5}吗|值得去吗|是不是|要不要)[?？]?\s*$", text[m.end():]):
                continue
            found_spots.append({"city": city, "name": full, "mode": "must"})

    for spot in found_spots:
        if spot["mode"] == "must":
            if spot["name"] not in result["must_go"]:
                result["must_go"].append(spot["name"])
        else:
            if spot["name"] not in result["exclude"]:
                result["exclude"].append(spot["name"])
    # 同一句里明确“想去”压过泛化的否定词之外的旧状态，在合并状态时处理。
    return result


def _looks_like_plan_question(text: str) -> dict[str, Any]:
    """识别对已生成行程的追问。"""
    day: int | None = None
    m = re.search(r"第\s*([一二两三四五六七八九十\d]{1,3})\s*天", text)
    if m:
        day = chinese_to_int(m.group(1))
    else:
        m = re.search(r"\bD\s*(\d{1,2})\b", text, re.I)
        if m:
            day = int(m.group(1))
        elif re.search(r"最后一天|末日", text):
            day = -1
        elif re.search(r"第一天|首日", text):
            day = 1
    topics: list[str] = []
    if re.search(r"吃什么|美食|好吃的|吃什么好|餐厅|逛吃|吃点什么|有什么吃", text):
        topics.append("food")
    if re.search(r"门票|票价|多少钱|费用|花费|预算多少|贵不贵|要花多少", text):
        topics.append("ticket")
    if re.search(r"注意|预约|闭馆|提醒|准备什么|带什么|要带|避坑|行前|注意事项", text):
        topics.append("tips")
    if re.search(r"怎么走|交通|路线怎么|怎么去|坐什么车|轮渡|地铁", text):
        topics.append("transport")
    return {"day": day, "topics": topics}


def parse_message(message: str) -> dict[str, Any]:
    """解析单轮用户消息。只描述本轮提到的信息，不修改已有状态。"""
    text = (message or "").strip()
    compact = re.sub(r"\s+", "", text)
    mentions = _find_city_mentions(text)
    supported_mentions = [m for m in mentions if m["city"] in CITIES]
    unsupported = sorted({name for name in UNSUPPORTED if name in text})

    plan_q = _looks_like_plan_question(text)
    duration = _parse_day_durations(text, supported_mentions)
    prefs = _parse_preferences(text, supported_mentions)

    result: dict[str, Any] = {
        "raw": text,
        "cities": list(dict.fromkeys(m["city"] for m in supported_mentions)),
        "mentions": supported_mentions,
        "unsupported": unsupported,
        "duration": duration,
        "prefs": prefs,
        "plan_question": plan_q,
        "is_greeting": bool(re.fullmatch(r"(你好|您好|嗨|hi|hello|hey|哈喽|早上好|上午好|中午好|下午好|晚上好|在吗|哟|嗨喽)[!！。.~～\s]*", text, re.I)),
        "is_thanks": bool(re.fullmatch(r"(谢谢|感谢|thanks|thankyou|多谢|辛苦啦|好的谢谢|明白了谢谢|太感谢了)[!！。.~～\s]*", compact, re.I)),
        "is_reset": bool(re.search(r"重新开始|清空对话|重置对话|新对话|从头开始|重新规划一切", text)),
        "is_capability": bool(re.search(r"你能做什么|你会什么|怎么用你|能干嘛|可以做什么|有什么功能|你是谁|帮助我|^/?help$", text, re.I)),
        "asks_recommendation": bool(re.search(r"推荐|有哪些|有什么|哪些景点|有什么景点|好玩|值得去|必去|清单|哪些地方|哪些好玩|有什么好去处|值得打卡|选择", text)),
        "asks_all": bool(re.search(r"全部|所有|都列|有哪些景点|有什么景点", text)),
        "append_city": bool(re.search(r"加上|再加|增加|顺便去|顺道去|还要去|还想去|再去|然后去|接着去|带我去", text)),
        "replace_hint": bool(re.search(r"换成|改成|改去|换成去|那.{0,4}呢|去.{0,6}吧", text)),
    }
    # 询问整库能力
    if re.search(r"有哪些城市|支持哪些城市|可以去哪些城市|有哪些目的地|城市列表", text):
        result["asks_cities"] = True
    return result


def public_state_defaults() -> dict[str, Any]:
    return {
        "cities": [],
        "interests": [],
        "travelers": [],
        "pace": "balanced",
        "pace_explicit": False,
        "budget": "any",
        "must_go": [],
        "exclude": [],
        "avoid_tags": [],
        "last_plan": None,
    }
