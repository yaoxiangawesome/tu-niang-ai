# -*- coding: utf-8 -*-
"""兔娘 AI 陪伴版 —— 本地服务
启动：python server.py  （或双击 启动.bat）
"""

import asyncio
import hashlib
import json
import os
import random
import re
import time
from datetime import datetime
from pathlib import Path

import edge_tts
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import persona as P

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
DATA = ROOT / "data"
CACHE = DATA / "tts_cache"
for d in (DATA, CACHE):
    d.mkdir(parents=True, exist_ok=True)

CONFIG_PATH = ROOT / "config.json"
DEFAULT_CONFIG = {
    "provider": "deepseek",
    "base_url": "https://api.deepseek.com/v1",
    "api_key": "",
    "model": "deepseek-chat",
    "temperature": 0.85,
    "max_tokens": 400,
    "voice": "zh-CN-XiaoyiNeural",
    "rate": "+8%",
    "pitch": "+14Hz",
    "user_name": "",
}

if CONFIG_PATH.exists():
    try:
        CFG = {**DEFAULT_CONFIG, **json.loads(CONFIG_PATH.read_text("utf-8"))}
    except Exception:
        CFG = dict(DEFAULT_CONFIG)
else:
    CFG = dict(DEFAULT_CONFIG)
    CONFIG_PATH.write_text(json.dumps(CFG, ensure_ascii=False, indent=2), "utf-8")

MEMORY_PATH = DATA / "memory.json"
HISTORY_PATH = DATA / "history.json"


def _load(path: Path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except Exception:
        return default


MEMORY: dict = _load(MEMORY_PATH, {"facts": [], "turns": 0})
HISTORY: list = _load(HISTORY_PATH, [])  # [{"role","content","ts"}]


def _save_memory():
    MEMORY_PATH.write_text(json.dumps(MEMORY, ensure_ascii=False, indent=2), "utf-8")


def _save_history():
    HISTORY_PATH.write_text(json.dumps(HISTORY[-400:], ensure_ascii=False, indent=2), "utf-8")


app = FastAPI(title="兔娘 AI")
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


# ---------------------------------------------------------------- 模拟引擎
GREET = {
    "dawn": ["还没睡哦？", "哦豁，这个点还醒着。", "咋个还不睡嘛，乖乖。"],
    "morning": ["早哦，吃了没得？", "起床没？太阳都晒屁股咯。", "乖乖，早饭记得吃哈。"],
    "noon": ["吃了饭没得哦？", "中午了，莫又随便对付一口。", "在爪子嘛，吃饭了没？"],
    "afternoon": ["下午好哦，累不累？", "这个点最容易犯困，喝口水嘛。", "下课了没得？"],
    "evening": ["今天过得咋样哦？", "下班/下课了没得？", "晚上好呀，今天累不累？"],
    "night": ["这么晚了还不睡哦。", "夜里了，说话轻点声。", "还没睡？我陪你说两句。"],
}

T = {
    "sad": [
        ["哎哟。", "来，慢慢说，姐姐听着。", "是哪个把你弄成这个样子了嘛。"],
        ["我晓得那种感觉，心里堵得慌，还说不出口对不？", "莫憋到，憋久了要遭。", "你先跟我讲讲，从头讲。"],
        ["不是你一个人的问题，真的。", "这世上很多事就是不讲道理。", "但你现在还愿意说出来，就比好多人强了。"],
    ],
    "crisis": [
        ["等一下，你先听我说。", "我很认真地跟你讲：现在立刻找一个人，室友、家里人、任何一个活人，让他到你身边来。",
         "如果身边一个人都没有，打 12355，那是给青少年的热线，有人接的。"],
        ["你现在这个状态，我不放心。", "别一个人待在房间里。", "去人多的地方，或者直接去医院急诊，都可以。"],
    ],
    "tired": [
        ["累了就歇，莫硬撑。", "你又不是机器，机器都要散热的。", "今天就到这儿，剩下的明天再说。"],
        ["哦豁，听听你这个语气，是不是一整天都没歇？", "去洗把脸，真的，管用。", "然后把手机放远点，睡。"],
    ],
    "anxious": [
        ["先别急，急也急不出结果。", "你怕的那个事情，发生了会咋子嘛？", "其实大多时候没你想的那么凶。"],
        ["紧张是正常的，说明你在乎。", "不在乎的人根本不会慌。", "你现在能做的，就一件：把你手上那件事开个头，开个五分钟就行。"],
    ],
    "angry": [
        ["哦豁，气成这个样子。", "讲，哪个惹到你了，姐姐替你说两句。", "……讲完了心里是不是松了一点点？"],
        ["这事情确实气人。", "你气得不冤。", "但是莫拿别人的错来罚自己，划不来哈。"],
    ],
    "math": [
        ["要得，姐姐给你开导一下。", "先把题目读给我听，我给你捋捋思路。", "先莫急着算，先把条件摆清楚。"],
        ["来来来，动笔。", "第一步不求快，求对。", "算完拍给我看，我给你检查。"],
    ],
    "love": [
        ["哦豁……有情况哦。", "讲来听听，是哪家的？", "你自己心里其实有答案了，是不是。"],
        ["喜欢一个人是好事，莫觉得丢人。", "但是记住一句话：你要先把自己过好。", "不然追到了你也守不住。"],
    ],
    "normal": [
        ["在呢。", "今天过得咋样嘛？", "有啥子事跟姐姐说。"],
        ["嘿嘿，你这一句我就笑了。", "行嘛，那我陪你聊。", "今天吃了啥子好吃的没得？"],
        ["我在。", "你说，我听着。", "莫急，一句一句来。"],
        ["你这个话讲到点子上了。", "我跟你讲，我当年也这样想过。", "后来发现，事情没那么吓人。"],
    ],
    "mathmode": [
        ["来，姐姐给你开导。", "把式子摆好，先看要求啥。", "一步一步来，莫跳步哈。"],
        ["这题不难，是唬人的。", "你把那个条件圈出来，是不是一下就通了。", "看，就是这样的嘛。"],
    ],
    "night": [
        ["嗯……", "我听着呢。", "不着急睡，说完了再睡。"],
        ["夜里面想的事情，白天看就没那么大了。", "你不是不行，你就是累了。", "嗯……闭眼。"],
    ],
}


def mock_reply(text: str, mode: str, emotion: str) -> str:
    if emotion == "crisis":
        return "\n".join(random.choice(T["crisis"]))
    if mode == "math":
        pick = T["mathmode"]
    elif mode == "night":
        pick = T["night"]
    elif mode == "comfort":
        pick = T.get(emotion, T["normal"]) if emotion != "normal" else T["sad"]
        pick = pick if isinstance(pick[0], list) else T["sad"]
    else:
        pick = T.get(emotion, T["normal"])
        if not isinstance(pick[0], list):
            pick = T["normal"]
    return "\n".join(random.choice(pick))


# ---------------------------------------------------------------- 请求体
class ChatIn(BaseModel):
    text: str = ""
    mode: str = "chat"
    stream: bool = True


# ---------------------------------------------------------------- 路由
@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/bootstrap")
async def bootstrap():
    now = datetime.now()
    h = now.hour
    key = ("dawn" if h < 6 else "morning" if h < 11 else "noon" if h < 14
           else "afternoon" if h < 18 else "evening" if h < 23 else "night")
    pet = CFG.get("user_name") or ""
    greeting = random.choice(GREET[key])
    if pet:
        greeting = f"{pet}，" + greeting
    if not HISTORY:
        greeting = ("在呢，我是兔娘～" if not pet else f"{pet}，我在呢，我是兔娘～") + "\n" + random.choice(GREET[key])
    return {
        "greeting": greeting,
        "mock": not bool(CFG.get("api_key")),
        "provider": CFG.get("provider"),
        "model": CFG.get("model"),
        "voice": CFG.get("voice"),
        "memory": MEMORY.get("facts", []),
        "history": HISTORY[-40:],
        "user_name": pet,
    }


@app.get("/api/settings")
async def get_settings():
    key = CFG.get("api_key") or ""
    masked = (key[:4] + "…" + key[-4:]) if len(key) > 8 else ("已填写" if key else "")
    return {
        "provider": CFG.get("provider"),
        "base_url": CFG.get("base_url"),
        "model": CFG.get("model"),
        "has_key": bool(key),
        "masked_key": masked,
        "voice": CFG.get("voice"),
        "rate": CFG.get("rate"),
        "pitch": CFG.get("pitch"),
        "temperature": CFG.get("temperature"),
        "user_name": CFG.get("user_name", ""),
    }


PRESETS = {
    "deepseek": ("https://api.deepseek.com/v1", "deepseek-chat"),
    "ark": ("https://ark.cn-beijing.volces.com/api/v3", "doubao-pro-32k"),
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini"),
    "custom": (None, None),
}


@app.post("/api/settings")
async def post_settings(req: Request):
    body = await req.json()
    provider = body.get("provider") or CFG.get("provider")
    if provider in PRESETS and PRESETS[provider][0] and not body.get("base_url"):
        body["base_url"], body["model"] = PRESETS[provider]

    for k in ("provider", "base_url", "model", "api_key", "voice", "rate", "pitch",
              "temperature", "user_name"):
        if k in body and body[k] not in (None, ""):
            CFG[k] = body[k]
    # 允许清空 api_key
    if body.get("api_key") == "":
        CFG["api_key"] = ""
    CONFIG_PATH.write_text(json.dumps(CFG, ensure_ascii=False, indent=2), "utf-8")
    return {"ok": True, "mock": not bool(CFG.get("api_key"))}


@app.post("/api/reset")
async def reset():
    HISTORY.clear()
    _save_history()
    return {"ok": True}


@app.post("/api/memory")
async def add_memory(req: Request):
    body = await req.json()
    fact = (body.get("fact") or "").strip()
    if fact:
        MEMORY.setdefault("facts", []).append(fact)
        MEMORY["facts"] = MEMORY["facts"][-30:]
        _save_memory()
    return {"ok": True, "facts": MEMORY.get("facts", [])}


async def _tts_response(text: str, voice: str, rate: str, pitch: str):
    if not text:
        return Response(status_code=400)
    key = hashlib.md5(f"{voice}|{rate}|{pitch}|{text}".encode()).hexdigest()
    path = CACHE / f"{key}.mp3"
    if not path.exists() or path.stat().st_size < 500:
        for attempt in range(3):
            try:
                comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
                await comm.save(str(path))
                break
            except Exception:
                if attempt == 2:
                    return JSONResponse({"error": "tts_failed"}, status_code=502)
                await asyncio.sleep(0.6)
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/tts")
async def tts_get(text: str = ""):
    return await _tts_response(text, CFG["voice"], CFG["rate"], CFG["pitch"])


@app.post("/api/tts")
async def tts(req: Request):
    body = await req.json()
    text = (body.get("text") or "").strip()
    return await _tts_response(
        text,
        body.get("voice") or CFG["voice"],
        body.get("rate") or CFG["rate"],
        body.get("pitch") or CFG["pitch"],
    )


POKE_LINES = [
    "戳啥子戳，弹你脑壳哦。",
    "在呢，我在。",
    "爪子嘛，想我了？",
    "你今天吃饭没得哦。",
    "哦豁，被你戳到了。",
    "莫戳了哈，痒。",
    "累了就歇会儿，莫硬撑。",
    "喝口水嘛，乖。",
    "我刚刚还想起你。",
    "嗯？喊我做啥子嘛。",
]


@app.post("/api/poke")
async def poke():
    """桌面人偶被戳一下时说的短句，不进聊天记录。"""
    if not CFG.get("api_key"):
        text = random.choice(POKE_LINES)
        return {"text": text, "sentences": P.split_for_voice(text)}

    system = P.build_system_prompt("chat", MEMORY.get("facts", []),
                                   datetime.now().hour, CFG.get("user_name", ""))
    system += "\n\n他刚刚用鼠标戳了戳你的小人。说一句很短的话（10 到 22 个字），可以关心、可以撒娇、可以逗他，不要解释，不要旁白。"
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            r = await client.post(
                CFG["base_url"].rstrip("/") + "/chat/completions",
                headers={"Authorization": f"Bearer {CFG['api_key']}"},
                json={"model": CFG["model"], "messages": [{"role": "system", "content": system},
                                                          {"role": "user", "content": "（戳了一下）"}],
                      "temperature": 1.0, "max_tokens": 80},
            )
            text = r.json()["choices"][0]["message"]["content"].strip()
            text = text.strip("「」\"' ")
    except Exception:
        text = random.choice(POKE_LINES)
    return {"text": text, "sentences": P.split_for_voice(text)}


@app.post("/api/chat")
async def chat(inp: ChatIn):
    user_text = (inp.text or "").strip()
    mode = inp.mode if inp.mode in P.MODES else "chat"
    emotion = P.detect_emotion(user_text)
    if emotion in ("sad", "crisis", "anxious", "tired") and mode == "chat":
        mode = "comfort"

    # 记住名字
    m = re.search(r"(我(?:叫|是)|叫我)\s*([\u4e00-\u9fa5A-Za-z0-9]{1,8})", user_text)
    if m and m.group(2) not in ("谁", "什么", "一个人"):
        CFG["user_name"] = m.group(2)
        MEMORY.setdefault("facts", []).append(f"他叫{m.group(2)}，你答应用这个名字叫他")
        _save_memory()
        CONFIG_PATH.write_text(json.dumps(CFG, ensure_ascii=False, indent=2), "utf-8")

    HISTORY.append({"role": "user", "content": user_text, "ts": time.time()})
    _save_history()

    messages = [{
        "role": "system",
        "content": P.build_system_prompt(mode, MEMORY.get("facts", []),
                                         datetime.now().hour, CFG.get("user_name", "")),
    }]
    for h in HISTORY[-10:]:
        if h["role"] in ("user", "assistant") and h.get("content"):
            messages.append({"role": h["role"], "content": h["content"]})

    async def sse(payload: dict) -> str:
        return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    async def mock_stream():
        reply = mock_reply(user_text, mode, emotion)
        acc = ""
        for ch in reply:
            acc += ch
            yield await sse({"type": "delta", "text": ch})
            await asyncio.sleep(0.035)
        HISTORY.append({"role": "assistant", "content": acc, "ts": time.time()})
        _save_history()
        yield await sse({"type": "end", "text": acc, "sentences": P.split_for_voice(acc), "mock": True})

    if not CFG.get("api_key"):
        return StreamingResponse(mock_stream(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no"})

    async def llm_stream():
        acc = ""
        url = CFG["base_url"].rstrip("/") + "/chat/completions"
        body = {
            "model": CFG["model"],
            "messages": messages,
            "temperature": CFG["temperature"],
            "max_tokens": CFG["max_tokens"],
            "stream": True,
        }
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                async with client.stream("POST", url, json=body,
                                         headers={"Authorization": f"Bearer {CFG['api_key']}"}) as r:
                    if r.status_code != 200:
                        detail = (await r.aread()).decode("utf-8", "ignore")[:300]
                        yield await sse({"type": "error", "error": f"API {r.status_code}: {detail}"})
                        return
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            delta = json.loads(data)["choices"][0]["delta"].get("content") or ""
                        except Exception:
                            continue
                        if delta:
                            acc += delta
                            yield await sse({"type": "delta", "text": delta})
        except Exception as e:
            yield await sse({"type": "error", "error": f"{type(e).__name__}: {e}"})
            return
        HISTORY.append({"role": "assistant", "content": acc, "ts": time.time()})
        _save_history()
        yield await sse({"type": "end", "text": acc, "sentences": P.split_for_voice(acc), "mock": False})

    return StreamingResponse(llm_stream(), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no"})


if __name__ == "__main__":
    import socket
    import threading
    import webbrowser
    import uvicorn

    PORT = 7860
    for p in range(7860, 7870):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", p))
            s.close()
            PORT = p
            break
        except OSError:
            s.close()

    url = f"http://127.0.0.1:{PORT}"

    def _open():
        if os.environ.get("TUNIA_NO_BROWSER"):
            return
        time.sleep(1.8)
        webbrowser.open(url)

    threading.Thread(target=_open, daemon=True).start()
    try:
        (ROOT / "server.pid").write_text(str(os.getpid()), "utf-8")
    except Exception:
        pass
    try:
        print(f"兔娘 AI 已启动 →  {url}   （关掉这个窗口就停了）")
    except Exception:
        pass
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
