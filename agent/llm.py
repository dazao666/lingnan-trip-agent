"""可选的大模型表达增强（OpenAI 兼容接口）。

本地规则引擎负责事实检索和排期，大模型只负责把已确定的结果润色得更自然。
没有配置密钥、断网或调用失败时，自动回退到本地回复，不影响任何功能。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


class LLMEnhancer:
    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 18.0) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.last_error: str | None = None

    @classmethod
    def from_env(cls) -> "LLMEnhancer | None":
        deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        generic_key = os.environ.get("LLM_API_KEY", "").strip()
        if deepseek_key:
            base = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip()
            model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat").strip()
            timeout = float(os.environ.get("LLM_TIMEOUT", "18"))
            return cls(deepseek_key, base, model, timeout)
        if generic_key:
            base = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").strip()
            model = os.environ.get("LLM_MODEL", "gpt-4o-mini").strip()
            timeout = float(os.environ.get("LLM_TIMEOUT", "18"))
            return cls(generic_key, base, model, timeout)
        return None

    @property
    def endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def _facts(self, plan: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        return {
            "title": plan["title"],
            "pace": plan["pace_label"],
            "travelers": plan["traveler_labels"],
            "interests": plan["interest_labels"],
            "budget": plan["budget_label"],
            "selected_count": plan["selected_count"],
            "candidate_count": plan["candidate_count"],
            "days": [
                {
                    "day": d["day"],
                    "city": d["city"],
                    "theme": d["theme"],
                    "blank": d["blank"],
                    "stops": [{"slot": s["slot"], "name": s["name"]} for s in d["stops"]],
                }
                for d in plan["days"]
            ],
            "warnings": plan["warnings"],
            "not_included": [item["name"] for item in plan["not_included"]],
        }

    def polish_plan(self, base_reply: str, plan: dict[str, Any], state: dict[str, Any]) -> str | None:
        system = (
            "你是一名温暖、专业的中文旅行顾问。请把给定的行程结果润色成简洁自然的回复。"
            "必须严格遵守：1）只能使用给定事实，不得新增或删除景点、改变天数顺序或编造门票、时间、交通；"
            "2）保留每一天的编号、主题和景点顺序；3）保留关键提醒，并说明门票为参考、以官方为准；"
            "4）可以用少量 Markdown 加粗，语气亲切但不啰嗦，不使用表格，不虚构用户没有说过的偏好；"
            "5）输出最终回复正文，不要解释你的改写过程。"
        )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": "已确定的行程事实：\n" + json.dumps(self._facts(plan, state), ensure_ascii=False) + "\n\n本地生成的基准回复：\n" + base_reply},
            ],
            "temperature": 0.35,
            "max_tokens": 900,
            "stream": False,
        }
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "LingnanTripAgent/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            text = data["choices"][0]["message"]["content"].strip()
            if not text:
                self.last_error = "empty response"
                return None
            # 安全兜底：润色结果仍应提到首日至少一个景点，避免模型答非所问。
            first_stops = plan["days"][0]["stops"] if plan["days"] else []
            if first_stops and first_stops[0]["name"] not in text:
                self.last_error = "polished reply omitted itinerary details"
                return None
            self.last_error = None
            return text
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError, OSError) as exc:
            self.last_error = type(exc).__name__
            return None


def llm_status(llm: LLMEnhancer | None) -> dict[str, Any]:
    if llm is None:
        return {"mode": "local", "label": "本地智能引擎", "model": None}
    return {"mode": "hybrid", "label": "大模型增强", "model": llm.model}
