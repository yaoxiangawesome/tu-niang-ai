"""合成兔娘风格语音条。

用法：
    python say.py --text "在呢，我是兔娘。" --out 语音条.mp3
    python say.py --text "长一点的回复……" --split --out 语音条
    python say.py --file reply.txt --split
"""

import argparse
import asyncio
import re
import sys
from pathlib import Path

import edge_tts

VOICES = {
    "xiaoyi": "zh-CN-XiaoyiNeural",     # 少女感，默认
    "xiaoxiao": "zh-CN-XiaoxiaoNeural",  # 温柔
    "xiaobei": "zh-CN-liaoning-XiaobeiNeural",  # 东北话
}

_SPLIT = re.compile(r"[^，。！？；：、\n~～]+[，。！？；：、\n~～]?")


def split_text(text: str, max_len: int = 34) -> list[str]:
    raw = [s.strip() for s in _SPLIT.findall(text.replace("**", ""))]
    out, cur = [], ""
    for s in raw:
        if not s:
            continue
        if len(cur) + len(s) <= max_len:
            cur += s
        else:
            if cur:
                out.append(cur)
            cur = s
    if cur:
        out.append(cur)
    return [s for s in out if s.strip("，。！？；：、 \n~～")] or [text]


async def synth(text: str, out: Path, voice: str, rate: str, pitch: str):
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    await comm.save(str(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", default="")
    ap.add_argument("--file", default="")
    ap.add_argument("--out", default="语音条.mp3")
    ap.add_argument("--voice", default="xiaoyi", help="xiaoyi / xiaoxiao / xiaobei 或完整音色名")
    ap.add_argument("--rate", default="+8%")
    ap.add_argument("--pitch", default="+14Hz")
    ap.add_argument("--split", action="store_true", help="按标点切成多条")
    args = ap.parse_args()

    text = args.text.strip()
    if not text and args.file:
        text = Path(args.file).read_text("utf-8").strip()
    if not text:
        print("没有要合成的内容", file=sys.stderr)
        sys.exit(2)

    voice = VOICES.get(args.voice, args.voice)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    chunks = split_text(text) if args.split else [text]
    made = []
    for i, chunk in enumerate(chunks, 1):
        if args.split:
            target = out.with_name(f"{out.stem}_{i}{out.suffix or '.mp3'}")
        else:
            target = out
        try:
            asyncio.run(synth(chunk, target, voice, args.rate, args.pitch))
            made.append(str(target))
        except Exception as e:
            print(f"合成失败：{chunk[:12]}… {e}", file=sys.stderr)
            sys.exit(1)

    for m in made:
        print(m)


if __name__ == "__main__":
    main()
