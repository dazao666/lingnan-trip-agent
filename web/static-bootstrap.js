/* 岭南行记 · GitHub Pages 静态版启动器
 *
 * 在浏览器里用 Pyodide（CPython WebAssembly）运行原来的 agent/*.py。
 * 对 app.js 暴露与本地 Python 服务相同的 request("/api/…") 形状，
 * 因此前端不需要网络服务器，也没有任何 API 密钥或云端模型调用。
 */
(() => {
  "use strict";
  const params = new URLSearchParams(location.search);
  const isStatic = location.hostname.endsWith(".github.io") || params.has("static");
  if (!isStatic) return;

  const PYODIDE_VERSION = "v0.26.4";
  const PYODIDE_BASE = `https://cdn.jsdelivr.net/pyodide/${PYODIDE_VERSION}/full/`;
  const ASSET_BASE = new URL("./", location.href).href;
  const FILES = [
    "agent/data.py",
    "agent/nlu.py",
    "agent/planner.py",
    "agent/agent.py",
    "data/catalog_meta.json",
    "data/shenzhen.json",
    "data/guangzhou.json",
    "data/hongkong.json",
    "data/foshan.json",
    "data/zhuhai.json",
    "data/huizhou.json",
    "data/chaozhou.json",
    "data/zhaoqing.json",
  ];

  function setLoadingHint(text) {
    const title = document.getElementById("engineTitle");
    const sub = document.getElementById("engineSub");
    if (title) title.textContent = "浏览器智能引擎";
    if (sub) sub.textContent = text;
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.async = true;
      script.onload = resolve;
      script.onerror = () => reject(new Error("无法加载浏览器内 Python 运行环境"));
      document.head.appendChild(script);
    });
  }

  async function boot() {
    setLoadingHint("正在启动浏览器内 Python…");
    await loadScript(PYODIDE_BASE + "pyodide.js");
    if (typeof loadPyodide !== "function") throw new Error("Pyodide 加载失败");
    const pyodide = await loadPyodide({ indexURL: PYODIDE_BASE });
    setLoadingHint("正在装载八城资料库…");

    const responses = await Promise.all(FILES.map((path) => fetch(ASSET_BASE + path, { cache: "force-cache" })));
    if (responses.some((response) => !response.ok)) throw new Error("资料库文件加载失败，请刷新重试");
    const texts = await Promise.all(responses.map((response) => response.text()));
    const encoder = new TextEncoder();
    for (let index = 0; index < FILES.length; index += 1) {
      const path = "/app/" + FILES[index];
      const slash = path.lastIndexOf("/");
      pyodide.FS.mkdirTree(path.slice(0, slash));
      pyodide.FS.writeFile(path, encoder.encode(texts[index]));
    }
    // GitHub Pages（Jekyll）会忽略 __init__.py；在浏览器虚拟文件系统里补一个空包标记。
    pyodide.FS.writeFile("/app/agent/__init__.py", encoder.encode("# package marker for browser runtime\n"));

    await pyodide.runPythonAsync([
      "import json as _json, sys as _sys",
      "_sys.path.insert(0, '/app')",
      "from agent.agent import TravelAgent as _TravelAgent",
      "from agent.data import CITIES as _CITIES, CITY_BLURB as _CITY_BLURB, SNAPSHOT_DATE as _SNAPSHOT_DATE, load_attractions as _load_attractions",
      "_agent = _TravelAgent(llm=None)",
      "def _lingnan_chat(payload):",
      "    data = _json.loads(payload)",
      "    result = _agent.handle(data.get('message', ''), data.get('state'))",
      "    return _json.dumps({'ok': True, **result}, ensure_ascii=False)",
      "def _lingnan_status():",
      "    catalog = []",
      "    for city in _CITIES:",
      "        catalog.append({'city': city, 'count': len(_load_attractions()[city]), 'recommended_days': _CITY_BLURB[city]['recommended_days'], 'tagline': _CITY_BLURB[city]['tagline']})",
      "    return _json.dumps({'ok': True, 'version': '1.0.0', 'engine': {'mode': 'local', 'label': '本地智能引擎', 'model': None}, 'catalog': catalog, 'snapshot_date': _SNAPSHOT_DATE, 'browser_runtime': 'Pyodide ' + '.'.join(map(str, _sys.version_info[:3]))}, ensure_ascii=False)",
    ].join("\n"));
    const chat = pyodide.globals.get("_lingnan_chat");
    const status = pyodide.globals.get("_lingnan_status");
    setLoadingHint("离线可用 · 八城 80 景点已就绪");
    return { chat, status };
  }

  let ready;
  window.__LingnanStatic = {
    ready: null,
    async request(path, options) {
      let api;
      try {
        api = await ready;
      } catch (error) {
        return new Response(JSON.stringify({ ok: false, error: { code: "browser_runtime_failed", message: error.message || "浏览器内 Python 启动失败" } }), { status: 503, headers: { "Content-Type": "application/json; charset=utf-8" } });
      }
      try {
        let text;
        if (path === "/api/chat") {
          const body = options && typeof options.body === "string" ? options.body : '{"message":"","state":null}';
          text = api.chat(body);
        } else if (path === "/api/status") {
          text = api.status();
        } else if (path === "/api/health") {
          text = JSON.stringify({ ok: true, service: "lingnan-trip-agent-browser", version: "1.0.0" });
        } else {
          return new Response(JSON.stringify({ ok: false, error: { code: "not_found", message: "Not found" } }), { status: 404, headers: { "Content-Type": "application/json; charset=utf-8" } });
        }
        return new Response(text, { status: 200, headers: { "Content-Type": "application/json; charset=utf-8" } });
      } catch (error) {
        return new Response(JSON.stringify({ ok: false, error: { code: "browser_agent_error", message: "行程引擎暂时无法处理这条消息" } }), { status: 500, headers: { "Content-Type": "application/json; charset=utf-8" } });
      }
    },
  };
  ready = boot();
  window.__LingnanStatic.ready = ready;
  ready.catch((error) => {
    console.error("Lingnan static runtime failed:", error);
    setLoadingHint("浏览器引擎启动失败，请刷新重试");
  });
})();
