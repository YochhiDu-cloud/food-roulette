import base64, io, json, math, random, time
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
import streamlit as st
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from streamlit_js_eval import get_geolocation, streamlit_js_eval

TZ = ZoneInfo("Asia/Taipei")
COLORS = ["#ff5a5f", "#ffb703", "#06d6a0", "#4cc9f0", "#b388ff", "#ff8fab"]
CUISINES = ["滷肉飯", "牛肉麵", "拉麵", "壽司", "咖哩飯", "火鍋", "水餃", "便當",
            "義大利麵", "漢堡", "早午餐", "韓式料理", "泰式料理", "鐵板燒", "素食", "咖啡廳"]

# 心情快問：(題目, 答案, 料理, 倍數, 原因)
MOOD = [
    ("rush", "很趕", "便當 滷肉飯 水餃 漢堡", 1.8, "趕時間，出餐快"),
    ("rush", "很趕", "火鍋 鐵板燒", 0.4, "趕時間，太花時間"),
    ("rush", "不趕", "火鍋 鐵板燒 早午餐", 1.5, "有空慢慢吃"),
    ("feel", "熱呼呼", "火鍋 牛肉麵 拉麵", 1.8, "想吃熱的"),
    ("feel", "清爽", "壽司 早午餐 素食 泰式料理", 1.8, "想吃清爽"),
    ("feel", "清爽", "火鍋", 0.5, "火鍋不夠清爽"),
    ("budget", "省一點", "滷肉飯 便當 水餃", 1.8, "想省錢"),
    ("budget", "省一點", "鐵板燒 火鍋 壽司", 0.6, "想省錢，價位偏高"),
    ("budget", "吃好點", "鐵板燒 火鍋 壽司 韓式料理", 1.5, "今天吃好一點"),
]


@st.cache_data(ttl=600)
def fetch_weather(lat, lng):
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8,
                     params={"latitude": lat, "longitude": lng,
                             "current": "temperature_2m,precipitation"})
    r.raise_for_status()
    c = r.json()["current"]
    return c["temperature_2m"], c["precipitation"] > 0


def weigh(item, temp, rain, hour, answers, log):
    """回傳 (權重, 原因清單)。規則是自己訂的，可直接修改。"""
    w, why = 1.0, []

    def add(names, m, text):
        nonlocal w
        if item in names.split():
            w *= m
            why.append(text)

    if rain:
        add("火鍋 牛肉麵 拉麵", 2, "下雨想喝熱湯")
    elif temp is not None and temp < 20:
        add("火鍋 牛肉麵 拉麵", 1.5, "天冷想吃熱的")
    if temp is not None and temp >= 28:
        add("火鍋", 0.5, "天氣太熱")
        add("壽司 早午餐 咖啡廳", 1.8, "天熱吃清爽點")
    if hour < 11:
        add("早午餐", 3, "早餐時段")
    elif hour < 14:
        add("便當 滷肉飯 水餃", 1.5, "午餐要快")
    elif hour < 17:
        add("咖啡廳", 2, "下午茶時間")
    elif hour < 21:
        add("火鍋 鐵板燒", 1.3, "晚餐吃豐盛點")
    for q, a, names, m, text in MOOD:
        if answers.get(q) == a:
            add(names, m, text)

    dates = [d for name, d in log if name == item]
    if dates:
        days = (datetime.now(TZ).date() - datetime.fromisoformat(max(dates)).date()).days
        if days <= 1:
            w *= 0.3
            why.append("昨天吃過" if days else "今天吃過")
        elif days <= 3:
            w *= 0.6
            why.append(f"{days} 天前吃過")
    return w, why


def load_font(size):
    for path in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                 "C:/Windows/Fonts/msjhbd.ttc",
                 "/System/Library/Fonts/PingFang.ttc"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def draw_wheel(items, weights, size=600):
    """畫出轉盤，回傳圖片和每格的 (起始角, 結束角)，0 度在正上方、順時針。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    font, c, start, spans = load_font(26), size / 2, 0.0, []
    for i, (name, w) in enumerate(zip(items, weights)):
        end = start + 360 * w / sum(weights)
        color = COLORS[2 if i == len(items) - 1 and i % len(COLORS) == 0 else i % len(COLORS)]
        d.pieslice([6, 6, size - 6, size - 6], start - 90, end - 90, fill=color, outline="white", width=3)
        spans.append((start, end))
        start = end
    for name, (a, b) in zip(items, spans):
        angle = (a + b) / 2 - 90
        box = Image.new("RGBA", (200, 44), (0, 0, 0, 0))
        ImageDraw.Draw(box).text((100, 22), name, font=font, fill="#1d1b2e", anchor="mm")
        flip = 180 if 90 < angle < 270 else 0
        box = box.rotate(-angle + flip, expand=True, resample=Image.BICUBIC)
        x = c + 0.64 * c * math.cos(math.radians(angle))
        y = c + 0.64 * c * math.sin(math.radians(angle))
        img.alpha_composite(box, (int(x - box.width / 2), int(y - box.height / 2)))
    d.ellipse([3, 3, size - 3, size - 3], outline="#2a2742", width=22)
    for k in range(24):
        t = math.radians(k * 15)
        x, y = c + (c - 14) * math.cos(t), c + (c - 14) * math.sin(t)
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill="#fff3b0" if k % 2 else "white")
    d.ellipse([c - 46, c - 46, c + 46, c + 46], fill="#2a2742", outline="white", width=6)
    d.text((c, c), "GO", font=load_font(32), fill="white", anchor="mm")
    return img, spans


def frame(wheel, rotation):
    """順時針轉 rotation 度，加上陰影和固定不動的指針。"""
    w = wheel.width
    bg = Image.new("RGB", (w + 40, w + 40), "white")
    shadow = Image.new("L", bg.size, 0)
    ImageDraw.Draw(shadow).ellipse([20, 32, w + 20, w + 32], fill=70)
    bg.paste((60, 50, 90), (0, 0), shadow.filter(ImageFilter.GaussianBlur(10)))
    r = wheel.rotate(-rotation, resample=Image.BICUBIC)
    bg.paste(r, (20, 20), r)
    c = bg.width // 2
    ImageDraw.Draw(bg).polygon([(c - 28, 4), (c + 28, 4), (c, 66)], fill="#ff5a5f", outline="white", width=5)
    return bg.resize((460, 460), Image.LANCZOS)


def spin_gif(wheel, target, n=60):
    frames = [frame(wheel, target * (1 - (1 - i / (n - 1)) ** 3)) for i in range(n)]
    buf = io.BytesIO()
    # 不設定 loop，動畫只播一次
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=70)
    return buf.getvalue()


def png(img):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def show(data, kind):
    b64 = base64.b64encode(data).decode()
    st.markdown(f'<img src="data:image/{kind};base64,{b64}" style="width:100%">', unsafe_allow_html=True)


# ---------- 畫面 ----------
st.set_page_config(page_title="今天吃什麼", page_icon="🍜")
st.markdown("""<style>
[class*="st-key-card"]{border-radius:20px!important;box-shadow:0 4px 18px #0000000f;background:#fff}
.stButton button,.stLinkButton a{border-radius:99px}
button[data-testid="stBaseButton-primary"]{min-height:60px}
button[data-testid="stBaseButton-primary"] p{font-size:1.3rem;font-weight:700}
.confetti{position:fixed;inset:0;pointer-events:none;z-index:9999;overflow:hidden}
.confetti i{position:absolute;top:-20px;width:9px;height:15px;opacity:0;animation:fall 2.8s ease-in forwards}
@keyframes fall{0%{opacity:1;transform:translateY(0) rotate(0)}85%{opacity:1}100%{opacity:0;transform:translateY(105vh) rotate(720deg)}}
</style>""", unsafe_allow_html=True)
st.title("🍜 今天吃什麼")
ss = st.session_state

# 飲食紀錄存在手機瀏覽器
if "log" not in ss:
    saved = streamlit_js_eval(js_expressions="localStorage.getItem('eatLog') || '[]'", key="load")
    if saved is not None:
        ss.log = json.loads(saved)
log = ss.get("log", [])
if ss.get("dirty"):
    text = json.dumps(json.dumps(log, ensure_ascii=False), ensure_ascii=False)
    streamlit_js_eval(js_expressions=f"localStorage.setItem('eatLog', {text})", key=f"save{len(log)}")

scene = st.selectbox("情境", ["實際情況", "模擬：雨天晚餐", "模擬：炎熱中午"])
if scene == "模擬：雨天晚餐":
    temp, rain, hour = 18, True, 18
elif scene == "模擬：炎熱中午":
    temp, rain, hour = 33, False, 12
else:
    loc = get_geolocation()
    lat, lng = 25.04, 121.53          # 沒有定位時用台北
    if loc and "coords" in loc:
        lat, lng = loc["coords"]["latitude"], loc["coords"]["longitude"]
    hour = datetime.now(TZ).hour
    try:
        temp, rain = fetch_weather(round(lat, 2), round(lng, 2))
    except (requests.RequestException, KeyError, ValueError):
        temp, rain = None, False
st.caption("天氣讀取失敗" if temp is None else f"{'🌧️ 下雨' if rain else '無雨'}　{temp:.0f}°C　{hour} 時")

# 自訂料理也存在手機瀏覽器
ss.setdefault("picked", CUISINES[:10])
if "custom" not in ss:
    saved = streamlit_js_eval(js_expressions="localStorage.getItem('customFood') || '[]'", key="loadc")
    if saved is not None:
        stored = json.loads(saved)
        ss.custom = list(dict.fromkeys(stored + ss.get("pending", [])))
        ss.picked = list(dict.fromkeys(ss.picked + stored))
custom = ss.get("custom", ss.get("pending", []))


def add_custom():
    name = ss.new_food.strip()
    if not name:
        return
    key = "custom" if "custom" in ss else "pending"
    if name not in CUISINES and name not in ss.get(key, []):
        ss[key] = ss.get(key, []) + [name]
    if name not in ss.picked:
        ss.picked = ss.picked + [name]
    ss.new_food = ""


def clear_custom():
    ss.custom, ss.pending = [], []
    ss.picked = [i for i in ss.picked if i in CUISINES]


food_card = st.container(border=True, key="card_food")
items = food_card.pills("放進轉盤的料理（點一下開關）", CUISINES + custom, selection_mode="multi", key="picked")
food_card.text_input("自訂選項（例：鹽酥雞、學餐）", key="new_food", max_chars=6)
food_card.button("＋ 加入轉盤", on_click=add_custom, use_container_width=True)
if custom:
    food_card.button("清除自訂選項", on_click=clear_custom)
if "custom" in ss:
    text = json.dumps(json.dumps(ss.custom, ensure_ascii=False), ensure_ascii=False)
    streamlit_js_eval(js_expressions=f"localStorage.setItem('customFood', {text})", key=f"savec{'|'.join(ss.custom)}")
with st.container(border=True, key="card_mood"):
    answers = {
        "rush": st.radio("⏱️ 趕時間嗎？", ["隨便", "很趕", "不趕"], horizontal=True),
        "feel": st.radio("🌡️ 想吃什麼感覺？", ["隨便", "熱呼呼", "清爽"], horizontal=True),
        "budget": st.radio("💰 想省錢嗎？", ["隨便", "省一點", "吃好點"], horizontal=True),
    }
if len(items) < 2:
    st.warning("請至少選 2 種料理")
    st.stop()

results = [weigh(i, temp, rain, hour, answers, log) for i in items]
weights = [w for w, _ in results]
wheel, spans = draw_wheel(items, weights)

# 條件改變時，清掉上一次的抽籤結果
state_key = (tuple(items), tuple(weights))
if ss.get("result") and ss.result["key"] != state_key:
    ss.result = None

if st.button("轉！", type="primary", use_container_width=True):
    i = random.SystemRandom().choices(range(len(items)), weights=weights)[0]
    a, b = spans[i]
    stop = a + (b - a) * random.uniform(0.15, 0.85)
    ss.result = {"key": state_key, "name": items[i], "gif": spin_gif(wheel, 360 * 5 - stop), "new": True}

res = ss.get("result")
if not res:
    show(png(frame(wheel, 0)), "png")
else:
    show(res["gif"], "gif")
    if res["new"]:
        with st.spinner("轉動中…"):
            time.sleep(4.5)
        res["new"] = False
        bits = "".join(
            f'<i style="left:{random.random() * 100:.0f}%;background:{random.choice(COLORS)};'
            f'animation-delay:{random.random():.2f}s"></i>' for _ in range(80))
        st.markdown(f'<div class="confetti">{bits}</div>', unsafe_allow_html=True)
    st.success(f"今天就吃：{res['name']}！")
    query = quote(f"{res['name']} 營業中")
    st.link_button("🗺️ 用 Google Maps 找附近店家",
                   f"https://www.google.com/maps/search/?api=1&query={query}", use_container_width=True)
    if st.button("✅ 就吃這個（記錄）", use_container_width=True):
        ss.log = (log + [[res["name"], datetime.now(TZ).isoformat()]])[-100:]
        ss.dirty, ss.result = True, None
        st.rerun()

with st.expander("為什麼格子大小不一樣？"):
    for name, (w, why) in sorted(zip(items, results), key=lambda x: -x[1][0]):
        st.write(f"**{name}** {w / sum(weights):.1%}　{'、'.join(why)}")
