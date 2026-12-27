"""候选景点数据与规划用的编辑标签。

用户看到的事实字段（推荐理由、门票、注意事项、美食、交通衔接等）
全部来自种子工作簿导出的 JSON；这里只增加用于检索和排期的结构化标签。
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

_CATALOG_META = json.loads((DATA_DIR / "catalog_meta.json").read_text(encoding="utf-8"))
SNAPSHOT_DATE: str = _CATALOG_META["snapshot_date"]

CITIES = ("深圳", "广州", "香港", "佛山", "珠海", "惠州", "潮州", "肇庆")
CITY_EN = {
    "深圳": "SHENZHEN", "广州": "GUANGZHOU", "香港": "HONG KONG",
    "佛山": "FOSHAN", "珠海": "ZHUHAI", "惠州": "HUIZHOU", "潮州": "CHAOZHOU", "肇庆": "ZHAOQING",
}
CITY_KEYS = {
    "深圳": "shenzhen", "广州": "guangzhou", "香港": "hongkong",
    "佛山": "foshan", "珠海": "zhuhai", "惠州": "huizhou", "潮州": "chaozhou", "肇庆": "zhaoqing",
}
CITY_BLURB = {
    "深圳": {"tagline": "一半山海，一半未来", "recommended_days": 5, "color": "emerald"},
    "广州": {"tagline": "一盅两件，千年烟火", "recommended_days": 4, "color": "amber"},
    "香港": {"tagline": "维港的风，山海的灯", "recommended_days": 5, "color": "harbour"},
    "佛山": {"tagline": "陶都功夫，粤味顺德", "recommended_days": 4, "color": "kiln"},
    "珠海": {"tagline": "浪漫海湾，百岛之城", "recommended_days": 5, "color": "azure"},
    "惠州": {"tagline": "半城山色，半城湖海", "recommended_days": 4, "color": "lake"},
    "潮州": {"tagline": "一桥一街，千年潮味", "recommended_days": 2, "color": "crimson"},
    "肇庆": {"tagline": "七星山水，端州古韵", "recommended_days": 3, "color": "ink"},
}

TAG_LABELS = {
    "landmark": "城市地标",
    "theme": "主题乐园",
    "family": "亲子友好",
    "nature": "自然风光",
    "sea": "亲海玩水",
    "photo": "拍照出片",
    "history": "历史人文",
    "museum": "博物馆与艺术",
    "food": "美食逛吃",
    "night": "夜景夜游",
    "thrill": "刺激游乐",
    "temple": "祈福庙宇",
    "animals": "动物萌宠",
    "shopping": "逛街购物",
    "walk": "城市漫步",
    "indoor": "室内展馆",
    "hiking": "登高轻徒步",
}

# 偏好词 → 结构化标签
INTERESTS: dict[str, dict[str, Any]] = {
    "sea": {"label": "看海", "tags": ["sea"], "keywords": ["看海", "海边", "海景", "沙滩", "大海", "滨海", "亲海", "玩水", "踏浪", "海岛", "岛屿", "岛游", "出海", "看日出"]},
    "photo": {"label": "拍照", "tags": ["photo"], "keywords": ["拍照", "出片", "摄影", "机位", "打卡拍照", "拍美照"]},
    "history": {"label": "历史人文", "tags": ["history"], "keywords": ["历史", "人文", "古迹", "古建", "文化", "骑楼", "老街", "怀旧", "研学", "陶艺", "陶瓷", "古桥", "古寨", "古城", "古镇", "古村", "祠堂", "非遗"]},
    "museum": {"label": "看展", "tags": ["museum"], "keywords": ["博物馆", "看展", "展览", "艺术", "美术馆", "文物", "艺术馆"]},
    "theme": {"label": "主题乐园", "tags": ["theme"], "keywords": ["主题乐园", "主题公园", "游乐园", "乐园", "游乐场"]},
    "thrill": {"label": "刺激游乐", "tags": ["thrill"], "keywords": ["刺激", "过山车", "大摆锤", "机动游戏", "心跳", "嗨玩"]},
    "nature": {"label": "自然风光", "tags": ["nature", "sea"], "keywords": ["自然", "公园", "爬山", "登山", "徒步", "植物", "森林", "山景", "登高", "吸氧", "山海", "山水", "山色", "湖光", "湖景", "岩峰", "溶洞", "看风景", "风景"]},
    "animals": {"label": "动物", "tags": ["animals"], "keywords": ["动物", "熊猫", "长颈鹿", "老虎", "看动物", "动物园"]},
    "night": {"label": "夜景", "tags": ["night"], "keywords": ["夜景", "灯光", "夜游", "烟花", "晚上", "夜生活", "夜色", "维港夜"]},
    "food": {"label": "寻味", "tags": ["food"], "keywords": ["美食", "吃喝", "小吃", "好吃", "逛吃", "夜市", "吃货", "早茶", "茶餐厅", "寻味", "干饭"]},
    "temple": {"label": "祈福", "tags": ["temple"], "keywords": ["祈福", "拜佛", "求签", "香火", "寺庙", "庙宇", "许愿", "烧香", "进香"]},
    "shopping": {"label": "逛街", "tags": ["shopping", "food"], "keywords": ["购物", "逛街", "买买买", "扫街", "买手信", "商圈"]},
    "walk": {"label": "城市漫步", "tags": ["walk", "history", "photo"], "keywords": ["城市漫步", "漫步", "citywalk", "文艺", "压马路", "逛古城", "逛古镇", "逛老街", "古村", "街区"]},
    "family": {"label": "亲子", "tags": ["family", "animals", "theme"], "keywords": ["亲子", "小朋友", "孩子", "带娃", "儿童", "宝宝"]},
    "landmark": {"label": "地标", "tags": ["landmark"], "keywords": ["地标", "城市名片", "标志性", "必打卡"]},
    "indoor": {"label": "室内", "tags": ["indoor", "museum"], "keywords": ["室内", "下雨", "雨天", "避暑", "空调", "不怕晒"]},
}

TRAVELER_LABELS = {
    "parents": "带父母",
    "kids": "亲子同行",
    "couple": "情侣出游",
    "friends": "朋友结伴",
    "solo": "自在独行",
}

PACE_LABELS = {"relaxed": "轻松慢游", "balanced": "张弛有度", "packed": "充实打卡"}
BUDGET_LABELS = {"any": "预算不限", "value": "高性价比", "free_only": "仅看免费"}

# 以下为编辑标注，不替代原表内容。
# tags: 检索标签；tier: 0 免费 / 1 低票价 / 2 常规付费 / 3 高票价
# hours: 建议停留时长中位数（小时）；energy: 步行与体力消耗 1–3
# full_day: 原表建议游玩时长为“1天”的项目，原则上独占一天
META: dict[str, dict[str, dict[str, Any]]] = {
    "深圳": {
        "世界之窗": {"tags": ["landmark", "theme", "family", "photo"], "tier": 2, "hours": 5.0, "energy": 2.5, "full_day": False, "area": "华侨城", "appeal": 3.0},
        "深圳欢乐谷": {"tags": ["theme", "thrill"], "tier": 2, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "华侨城", "appeal": 2.8},
        "锦绣中华·中国民俗文化村": {"tags": ["theme", "history", "family", "photo"], "tier": 2, "hours": 5.0, "energy": 2.5, "full_day": False, "area": "华侨城", "appeal": 2.6},
        "东部华侨城（大侠谷·茶溪谷）": {"tags": ["nature", "theme", "family", "photo"], "tier": 2, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "盐田", "appeal": 2.8},
        "深圳湾公园": {"tags": ["nature", "sea", "photo", "walk"], "tier": 0, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "南山后海", "appeal": 2.8},
        "莲花山公园": {"tags": ["nature", "photo", "landmark", "walk"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "福田中心区", "appeal": 2.3},
        "大梅沙海滨公园": {"tags": ["sea", "nature", "family", "photo"], "tier": 0, "hours": 3.0, "energy": 1.5, "full_day": False, "area": "盐田", "appeal": 2.5},
        "深圳野生动物园": {"tags": ["animals", "family", "nature"], "tier": 2, "hours": 5.5, "energy": 2.5, "full_day": False, "area": "南山西丽", "appeal": 2.4},
        "海上世界": {"tags": ["night", "food", "photo", "walk"], "tier": 0, "hours": 2.5, "energy": 1.0, "full_day": False, "area": "南山蛇口", "appeal": 2.6},
        "仙湖植物园": {"tags": ["nature", "photo", "temple"], "tier": 1, "hours": 3.5, "energy": 2.5, "full_day": False, "area": "罗湖莲塘", "appeal": 2.5},
    },
    "广州": {
        "广州塔（小蛮腰）": {"tags": ["landmark", "night", "photo"], "tier": 2, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "海珠琶洲", "appeal": 3.0},
        "陈家祠（广东民间工艺博物馆）": {"tags": ["history", "photo", "museum"], "tier": 1, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "荔湾西关", "appeal": 2.8},
        "沙面": {"tags": ["history", "photo", "walk", "night"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "荔湾", "appeal": 2.6},
        "越秀公园": {"tags": ["nature", "history", "family", "photo", "walk"], "tier": 0, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "越秀", "appeal": 2.3},
        "白云山": {"tags": ["nature", "photo", "hiking"], "tier": 1, "hours": 4.0, "energy": 3.0, "full_day": False, "area": "白云", "appeal": 2.5},
        "长隆野生动物世界": {"tags": ["animals", "family", "theme", "photo"], "tier": 3, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "番禺", "appeal": 2.9},
        "北京路步行街": {"tags": ["food", "shopping", "history", "night", "walk"], "tier": 0, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "越秀老城", "appeal": 2.5},
        "黄埔军校旧址纪念馆": {"tags": ["history", "museum", "photo"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "长洲岛", "appeal": 2.2},
        "南越王博物院（王墓展区）": {"tags": ["museum", "history", "indoor"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "越秀", "appeal": 2.3},
        "广东省博物馆": {"tags": ["museum", "indoor", "photo", "family"], "tier": 0, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "天河珠江新城", "appeal": 2.6},
    },
    "香港": {
        "香港迪士尼乐园": {"tags": ["theme", "family", "photo", "night"], "tier": 3, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "大屿山", "appeal": 3.0},
        "香港海洋公园": {"tags": ["theme", "family", "animals", "sea", "thrill"], "tier": 3, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "港岛南区", "appeal": 2.8},
        "太平山顶（山顶缆车·凌霄阁）": {"tags": ["landmark", "night", "photo", "nature"], "tier": 2, "hours": 2.5, "energy": 2.0, "full_day": False, "area": "港岛中环", "appeal": 2.9},
        "天星小轮（中环—尖沙咀）": {"tags": ["sea", "photo", "landmark", "walk", "night"], "tier": 1, "hours": 0.5, "energy": 1.0, "full_day": False, "area": "中环／尖沙咀", "appeal": 2.6},
        "尖沙咀海滨长廊·星光大道": {"tags": ["sea", "night", "photo", "walk", "landmark"], "tier": 0, "hours": 1.5, "energy": 1.5, "full_day": False, "area": "尖沙咀", "appeal": 2.5},
        "昂坪360·天坛大佛": {"tags": ["nature", "photo", "temple", "family", "sea"], "tier": 2, "hours": 4.0, "energy": 2.5, "full_day": False, "area": "大屿山", "appeal": 2.6},
        "黄大仙祠": {"tags": ["temple", "history"], "tier": 0, "hours": 1.0, "energy": 1.0, "full_day": False, "area": "九龙黄大仙", "appeal": 2.1},
        "庙街夜市": {"tags": ["food", "night", "shopping", "walk"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "九龙油麻地", "appeal": 2.3},
        "M+博物馆（西九文化区）": {"tags": ["museum", "indoor", "photo", "night"], "tier": 2, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "西九文化区", "appeal": 2.5},
        "香港故宫文化博物馆": {"tags": ["museum", "indoor", "history", "photo"], "tier": 2, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "西九文化区", "appeal": 2.6},
    },
    "佛山": {
        "佛山祖庙": {"tags": ["history", "temple", "photo", "walk"], "tier": 1, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "禅城祖庙", "appeal": 2.9},
        "西樵山": {"tags": ["nature", "hiking", "temple", "photo"], "tier": 0, "hours": 7.0, "energy": 3.0, "full_day": True, "area": "南海西樵", "appeal": 2.8},
        "清晖园": {"tags": ["history", "photo", "walk", "nature"], "tier": 1, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "顺德大良", "appeal": 2.8},
        "南风古灶": {"tags": ["history", "photo", "walk", "night"], "tier": 1, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "禅城石湾", "appeal": 2.4},
        "岭南天地": {"tags": ["food", "shopping", "walk", "photo", "night"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "禅城祖庙旁", "appeal": 2.6},
        "顺德欢乐海岸PLUS": {"tags": ["night", "food", "family", "photo", "walk"], "tier": 0, "hours": 3.5, "energy": 1.5, "full_day": False, "area": "顺德大良", "appeal": 2.6},
        "长鹿旅游休博园": {"tags": ["theme", "family", "animals", "thrill", "photo"], "tier": 1, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "顺德伦教", "appeal": 2.6},
        "佛山梁园": {"tags": ["history", "photo", "walk", "nature"], "tier": 1, "hours": 1.25, "energy": 1.5, "full_day": False, "area": "禅城", "appeal": 2.3},
        "逢简水乡": {"tags": ["history", "nature", "walk", "photo"], "tier": 0, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "顺德杏坛", "appeal": 2.5},
        "南海影视城": {"tags": ["photo", "family", "history", "walk"], "tier": 2, "hours": 3.5, "energy": 2.0, "full_day": False, "area": "南海狮山", "appeal": 2.4},
    },
    "珠海": {
        "情侣路": {"tags": ["sea", "nature", "photo", "walk"], "tier": 0, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "香洲海滨", "appeal": 2.9},
        "珠海渔女": {"tags": ["landmark", "sea", "photo", "walk"], "tier": 0, "hours": 0.75, "energy": 1.0, "full_day": False, "area": "香洲香炉湾", "appeal": 2.5},
        "珠海大剧院（日月贝）": {"tags": ["landmark", "photo", "night", "sea"], "tier": 0, "hours": 1.5, "energy": 1.0, "full_day": False, "area": "野狸岛", "appeal": 2.7},
        "圆明新园": {"tags": ["history", "photo", "walk", "family", "nature"], "tier": 0, "hours": 2.5, "energy": 2.0, "full_day": False, "area": "香洲兰埔", "appeal": 2.4},
        "港珠澳大桥（珠海口岸）": {"tags": ["landmark", "night", "photo", "sea"], "tier": 0, "hours": 1.5, "energy": 1.0, "full_day": False, "area": "港珠澳大桥口岸", "appeal": 2.6},
        "珠海长隆海洋王国": {"tags": ["theme", "family", "animals", "sea", "night", "photo"], "tier": 3, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "横琴", "appeal": 3.0},
        "东澳岛": {"tags": ["sea", "nature", "photo", "walk"], "tier": 2, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "万山群岛", "appeal": 2.7},
        "外伶仃岛": {"tags": ["sea", "nature", "hiking", "photo"], "tier": 2, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "万山群岛", "appeal": 2.5},
        "唐家古镇": {"tags": ["history", "walk", "photo", "food"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "唐家湾", "appeal": 2.3},
        "淇澳岛": {"tags": ["nature", "sea", "photo", "walk", "history"], "tier": 0, "hours": 3.5, "energy": 2.5, "full_day": False, "area": "唐家湾淇澳", "appeal": 2.5},
    },
    "惠州": {
        "惠州西湖": {"tags": ["nature", "history", "photo", "walk"], "tier": 0, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "惠城", "appeal": 2.8},
        "罗浮山": {"tags": ["nature", "hiking", "temple", "photo"], "tier": 2, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "博罗", "appeal": 2.9},
        "巽寮湾": {"tags": ["sea", "nature", "photo", "family"], "tier": 0, "hours": 5.5, "energy": 2.0, "full_day": False, "area": "惠东巽寮", "appeal": 2.8},
        "双月湾": {"tags": ["sea", "nature", "photo"], "tier": 0, "hours": 3.0, "energy": 1.5, "full_day": False, "area": "惠东港口", "appeal": 2.6},
        "海龟湾": {"tags": ["sea", "nature", "animals", "photo", "walk"], "tier": 1, "hours": 2.5, "energy": 2.0, "full_day": False, "area": "惠东", "appeal": 2.6},
        "天后宫（岭南民俗文化街）": {"tags": ["temple", "history", "food", "photo", "walk"], "tier": 0, "hours": 1.0, "energy": 1.0, "full_day": False, "area": "惠东巽寮", "appeal": 2.1},
        "水东街": {"tags": ["food", "night", "walk", "history", "photo"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "惠城东江边", "appeal": 2.5},
        "惠州东坡祠": {"tags": ["history", "photo", "walk"], "tier": 0, "hours": 1.0, "energy": 1.5, "full_day": False, "area": "惠城桥东", "appeal": 2.4},
        "红花湖": {"tags": ["nature", "photo", "walk"], "tier": 0, "hours": 2.5, "energy": 2.0, "full_day": False, "area": "惠城", "appeal": 2.4},
        "大亚湾": {"tags": ["sea", "nature", "food", "photo"], "tier": 0, "hours": 3.5, "energy": 2.0, "full_day": False, "area": "惠东霞涌", "appeal": 2.5},
    },
    "潮州": {
        "广济桥": {"tags": ["landmark", "history", "photo", "night"], "tier": 1, "hours": 1.5, "energy": 1.5, "full_day": False, "area": "古城东门外", "appeal": 3.0},
        "广济门城楼": {"tags": ["history", "landmark", "photo", "walk"], "tier": 1, "hours": 1.0, "energy": 1.5, "full_day": False, "area": "古城", "appeal": 2.4},
        "牌坊街": {"tags": ["history", "walk", "food", "photo", "night", "shopping"], "tier": 0, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "古城太平路", "appeal": 2.9},
        "开元寺": {"tags": ["temple", "history", "photo", "walk"], "tier": 0, "hours": 1.0, "energy": 1.0, "full_day": False, "area": "古城", "appeal": 2.5},
        "己略黄公祠": {"tags": ["history", "photo", "museum"], "tier": 1, "hours": 0.75, "energy": 1.0, "full_day": False, "area": "古城西马路", "appeal": 2.3},
        "古城墙·滨江长廊": {"tags": ["history", "walk", "night", "photo"], "tier": 0, "hours": 1.0, "energy": 1.0, "full_day": False, "area": "古城韩江边", "appeal": 2.4},
        "韩文公祠": {"tags": ["history", "temple", "photo", "walk"], "tier": 0, "hours": 1.75, "energy": 2.0, "full_day": False, "area": "韩江东岸笔架山", "appeal": 2.6},
        "北阁佛灯": {"tags": ["history", "temple", "photo", "landmark"], "tier": 1, "hours": 0.75, "energy": 1.5, "full_day": False, "area": "韩江边", "appeal": 2.0},
        "潮州西湖": {"tags": ["nature", "walk", "history", "family"], "tier": 0, "hours": 1.0, "energy": 1.0, "full_day": False, "area": "古城西侧", "appeal": 2.0},
        "龙湖古寨": {"tags": ["history", "walk", "photo"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "潮安龙湖", "appeal": 2.4},
    },
    "肇庆": {
        "七星岩": {"tags": ["nature", "photo", "landmark", "family"], "tier": 2, "hours": 5.5, "energy": 2.5, "full_day": False, "area": "端州星湖", "appeal": 3.0},
        "鼎湖山": {"tags": ["nature", "hiking", "temple", "photo"], "tier": 2, "hours": 7.5, "energy": 3.0, "full_day": True, "area": "鼎湖", "appeal": 2.9},
        "宋城墙": {"tags": ["history", "walk", "photo", "night"], "tier": 0, "hours": 1.25, "energy": 1.5, "full_day": False, "area": "端州", "appeal": 2.5},
        "梅庵": {"tags": ["history", "temple", "photo"], "tier": 0, "hours": 1.0, "energy": 1.0, "full_day": False, "area": "端州城西", "appeal": 2.2},
        "阅江楼": {"tags": ["history", "museum", "photo", "indoor"], "tier": 0, "hours": 1.0, "energy": 1.0, "full_day": False, "area": "端州西江边", "appeal": 2.2},
        "星湖湿地公园": {"tags": ["nature", "photo", "animals", "walk"], "tier": 0, "hours": 2.5, "energy": 1.5, "full_day": False, "area": "端州星湖", "appeal": 2.4},
        "紫荆西堤文创街区": {"tags": ["food", "night", "photo", "walk"], "tier": 0, "hours": 1.75, "energy": 1.5, "full_day": False, "area": "端州江边", "appeal": 2.4},
        "包公文化园": {"tags": ["history", "museum", "walk", "indoor"], "tier": 0, "hours": 1.0, "energy": 1.0, "full_day": False, "area": "端州西江南岸", "appeal": 2.0},
        "端砚博物馆": {"tags": ["museum", "history", "photo", "indoor"], "tier": 0, "hours": 1.0, "energy": 1.0, "full_day": False, "area": "端州", "appeal": 2.1},
        "砚洲岛": {"tags": ["nature", "history", "walk", "photo"], "tier": 1, "hours": 4.0, "energy": 2.0, "full_day": False, "area": "鼎湖坑口", "appeal": 2.4},
    },
}

THEMES = {
    "深圳": {
        1: "华侨城 · 双园地标日",
        2: "欢乐谷 · 尽情撒欢日",
        3: "福田南山 · 山海城景线",
        4: "自然疗愈 · 植物园与动物王国",
        5: "盐田 · 山海度假日",
    },
    "广州": {
        1: "西关漫步 · 老城寻味",
        2: "古今折叠 · 从越秀到珠江新城",
        3: "长洲怀古 · 白云登高",
        4: "长隆 · 动物王国全日",
    },
    "香港": {
        1: "维港经典 · 从九龙到太平山",
        2: "迪士尼 · 童话奇遇日",
        3: "大屿山祈福 · 庙街烟火夜",
        4: "西九 · 艺术与故宫",
        5: "海洋公园 · 山海乐园日",
    },
    "佛山": {
        1: "禅城寻根 · 祖庙与陶艺老街",
        2: "顺德寻味 · 名园与摩天轮夜景",
        3: "南海山色 · 西樵登高与影视穿越",
        4: "水乡慢行 · 逢简与亲子乐园",
    },
    "珠海": {
        1: "浪漫海岸 · 从情侣路到日月贝",
        2: "横琴奇遇 · 海洋王国全日",
        3: "万山逐浪 · 东澳岛海岛日",
        4: "海上日出 · 外伶仃岛漫游",
        5: "唐家湾 · 古镇与红树林",
    },
    "惠州": {
        1: "惠城一日 · 西湖东坡与湖畔骑行",
        2: "罗浮山 · 道教名山全日",
        3: "惠东看海 · 巽寮湾到双月湾日落",
        4: "海岸收尾 · 海龟湾与大亚湾",
    },
    "潮州": {
        1: "古城精华 · 六景连游与韩江夜色",
        2: "韩江东岸 · 公祠古寨慢行",
    },
    "肇庆": {
        1: "端州古城 · 星湖岩峰与宋城夜色",
        2: "鼎湖山 · 北回归线绿洲与星湖湿地",
        3: "西江人文 · 阅江楼到砚洲岛",
    },
}


def plain_slot(slot: str) -> str:
    """把“D1 上午”变为“上午”。"""
    return re.sub(r"^D\d+\s*", "", slot or "").strip()


def base_day(record: dict[str, Any]) -> int:
    match = re.search(r"D(\d+)", str(record.get("建议时段", "")))
    return int(match.group(1)) if match else 0


@lru_cache(maxsize=1)
def load_attractions() -> dict[str, list[dict[str, Any]]]:
    """读取八城数据并附加只读规划标签。"""
    result: dict[str, list[dict[str, Any]]] = {}
    for city in CITIES:
        path = DATA_DIR / f"{CITY_KEYS[city]}.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        enriched: list[dict[str, Any]] = []
        for record in records:
            name = record["景点名称"]
            meta = META.get(city, {}).get(name)
            if meta is None:
                raise KeyError(f"缺少规划标签：{city} / {name}")
            item = dict(record)
            item["_meta"] = dict(meta)
            item["_city"] = city
            item["_base_day"] = base_day(record)
            item["_plain_slot"] = plain_slot(record.get("建议时段", ""))
            item["_route_order"] = int(record.get("建议顺序") or len(enriched) + 1)
            enriched.append(item)
        # 工作簿的「景点种子库」按录入顺序保存，规划动线以「建议顺序」为准。
        result[city] = sorted(enriched, key=lambda r: int(r.get("建议顺序") or 999))
    return result


def city_names(city: str) -> list[str]:
    return [r["景点名称"] for r in load_attractions()[city]]


def find_attraction(city: str, name: str) -> dict[str, Any] | None:
    for record in load_attractions()[city]:
        if record["景点名称"] == name:
            return record
    return None
