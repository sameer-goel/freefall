"""Action cost probe: what does ONE computer action really cost?

Tiers, smallest first:
  A  instant.py grammar      -> in-process regex, no model, no network
  B  one planner turn        -> the exact request Freefall builds, sent to a
                                local Ollama model, measured twice (with and
                                without the frame) so vision tokens are a
                                difference, not an estimate
  C  provider pricing        -> measured tokens x published $/1M, per provider

Nothing here touches the user's screen or sends anything to a cloud service.
The frame is a synthetic screenshot generated at capture's real output size.

Run from the repo root:  .venv/bin/python tools/action_cost.py
Requires a local Ollama model (free) and nothing else: no key, no cloud
call and no screenshot of the user is ever sent.
"""

import base64
import io
import json
import sys
import time
import urllib.request

sys.path.insert(0, "src")

from freefall.brain import prompt as P  # noqa: E402
from freefall import instant as I  # noqa: E402
from freefall.types import DisplayGeometry, Frame  # noqa: E402
from freefall.live.base import PRICES  # noqa: E402

W, H = 1280, 832  # what the real capture reported for this display
OLLAMA = "http://127.0.0.1:11434"
MODEL = "qwen3.5:9b"


def banner(t):
    print("\n" + "=" * 68 + f"\n{t}\n" + "=" * 68)


# ---------------------------------------------------------------- Tier A
banner("A. instant path: regex -> command line (no model, no network)")

PHRASES = [
    ("scroll down 3 times", "Safari"),
    ("page down", "Safari"),
    ("next tab", "Google Chrome"),
    ("zoom in", "Safari"),
    ("reload", "Brave Browser"),
    ("open the find bar", "Arc"),
    ("undo", "Notes"),
    ("open spotify", None),
    ("type hello there", None),
    ("click here", None),
    ("search for train tickets to Utrecht", "Safari"),  # control: must MISS
]

N = 2000
for text, app in PHRASES:
    t0 = time.perf_counter()
    for _ in range(N):
        intent = I.match(text, app=app, platform="macos")
    dt = (time.perf_counter() - t0) / N * 1e6
    if intent is None:
        print(f"  MISS   {dt:8.1f} us   {text!r}  -> goes to the planner")
        continue
    lines = I.plan(intent, W, H, pointer=(640, 416))
    print(f"  HIT    {dt:8.1f} us   {text!r:42s} -> {lines}   tokens=0")

banner("B. one planner turn: build the real request, then measure it")

frame_png = None
try:
    from PIL import Image, ImageDraw  # local only

    img = Image.new("RGB", (W, H), (244, 245, 247))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 58], fill=(228, 230, 234))          # menu bar
    d.rectangle([70, 90, 900, 700], fill=(255, 255, 255), outline=(180, 184, 190))
    d.rectangle([70, 90, 900, 132], fill=(238, 240, 244))     # window chrome
    f = getattr(Image, "load_default_font", None)
    row = 160
    while row < 680:                                          # fake text lines
        d.line([95, row, 95 + (row * 7) % 620, row], fill=(70, 74, 80), width=9)
        row += 34
    d.rectangle([930, 120, 1240, 430], fill=(210, 226, 244))   # a panel
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)                         # capture's own q
    jpeg = buf.getvalue()
except Exception as e:  # pragma: no cover
    raise SystemExit(f"needs Pillow to synthesise a frame: {e!r}")

print(f"  synthetic screenshot: {W}x{H} JPEG q70 = {len(jpeg)/1024:.1f} KB")

display = DisplayGeometry(display_id=1, x=0, y=0, width_pt=1470, height_pt=956, scale=2.0)
frame = Frame(jpeg=jpeg, width=W, height=H, t=time.monotonic(), seq=1, display=display)
system = P.system_prompt("pixels")
context = P.build_context(
    task="search for train tickets to Utrecht",
    frame=frame,
    turn=1,
    max_turns=240,
    held="none",
    confirmed=["Press Search", "Wait 3s"],
    feedback=["ok"],
    tasks_summary="#1 [active] search for train tickets to Utrecht",
    cursor_px=(657, 376),
    space="pixels",
)
print(f"  system prompt: {len(system):5d} chars | turn context: {len(context):5d} chars")


def call(messages, tag):
    body = json.dumps(
        {"model": MODEL, "messages": messages, "stream": False, "options": {"temperature": 0.0}}
    ).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=300) as r:
        out = json.load(r)
    secs = time.perf_counter() - t0
    pin = out.get("prompt_eval_count") or 0
    pout = out.get("eval_count") or 0
    print(f"  {tag:34s} in={pin:6d} out={pout:4d} {secs:6.1f} s")
    return pin, pout, secs


b64 = base64.b64encode(jpeg).decode()
with_img, with_img_out, t_with = call(
    [{"role": "system", "content": system},
     {"role": "user", "content": context, "images": [b64]}],
    "frame + prompt (real turn)",
)
no_img, no_img_out, t_without = call(
    [{"role": "system", "content": system},
     {"role": "user", "content": context}],
    "prompt only (no frame)",
)
vision = with_img - no_img
print(f"\n  MEASURED  text part of a turn : {no_img} tokens")
print(f"  MEASURED  the frame itself    : {vision} tokens  ({len(jpeg)/1024:.1f} KB JPEG)")
print(f"  MEASURED  one turn, in total  : {with_img} tokens in, {with_img_out} out")
print(f"  MEASURED  local latency       : {t_with:.1f} s with frame / {t_without:.1f} s text only")

# ---------------------------------------------------------------- Tier C
banner("C. that same turn, priced per provider")

text_tok, img_tok, out_tok = no_img, vision, 120
FORMULA = {  # how each vendor counts a 1280x832 image
    "openai (gpt-4o/5 style)": 1105, "anthropic (claude)": 1420, "gemini (patches)": 1032,
}
rows = []
for name, p in PRICES.items():
    img_price = p["in_image"]
    est = text_tok * p["in_text"] / 1e6 + img_tok * img_price / 1e6 + out_tok * p["out_text"] / 1e6
    rows.append((name, p["in_text"], img_price, p["out_text"], est))
for name, price in [
    ("gpt-5.2-codex (openrouter)", 1.25),
    ("gpt-5.1-codex (openrouter)", 1.25),
    ("gemini-3-pro (openrouter)", 1.25),
    ("openai frontier (~$2.5/M in)", 2.5),
    ("anthropic frontier (~$3/M in)", 3.0),
]:
    est = text_tok * price / 1e6 + img_tok * price / 1e6 + out_tok * price * 5 / 1e6
    rows.append((name, price, price, price * 5, est))

print(f"  measured turn: {text_tok} text + {img_tok} image = {text_tok+img_tok} in, {out_tok} out\n")
print(f"  {'model':38s} {'in/M':>7s} {'img/M':>7s} {'out/M':>7s} {'$/turn':>9s} {'$/100 actions':>14s}")
for name, it, ii, ot, est in sorted(rows, key=lambda r: r[4]):
    print(f"  {name:38s} {it:7.2f} {ii:7.2f} {ot:7.2f} {est:9.5f} {est*100:14.4f}")
print(f"  {'ollama local qwen3.5:9b (electricity)':38s} {'0':>7s} {'0':>7s} {'0':>7s} {0.0:9.5f} {0.0:14.4f}")
print(f"  {'instant.py regex path':38s} {'-':>7s} {'-':>7s} {'-':>7s} {0.0:9.5f} {0.0:14.4f}")

banner("D. how many turns does a real task burn?")
for turns in (3, 10, 30):
    cheapest = min(r[4] for r in rows)
    front = [r for r in rows if "frontier" in r[0]][0][4]
    print(f"  {turns:3d} turns  cheapest paid={cheapest*turns:.5f}   frontier={front*turns:.5f}"
          f"   instant-path=0.00000")
print("\n  (Freefall replays no history: messages = [system, user], frames_per_turn=1,")
print("   so the cost per turn is FLAT. A chat-agent loop re-sends its whole")
print("   transcript every step, so its cost per turn GROWS with the task.)")
