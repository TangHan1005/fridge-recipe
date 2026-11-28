import hashlib, re, contextlib
import pandas as pd, streamlit as st
import recommend as R
from recommend import GLOSS, normalize, recommend, plan_meal, plan_week, identify_ingredients, DEFAULT_PANTRY

MAX_FREE_PHOTOS = 5      # 每位訪客(每次開啟網頁)最多可用網站金鑰辨識幾張照片

CAT_NAME = {'meat_dish': '肉類', 'vegetable_dish': '蔬菜', 'staple': '主食', 'aquatic': '水產',
            'breakfast': '早餐', 'soup': '湯品', 'drink': '飲品', 'dessert': '甜點',
            'semi-finished': '半成品', 'condiment': '醬料'}
EXAMPLES = [('雞蛋 + 番茄', '雞蛋 番茄'), ('雞肉 + 洋蔥 + 馬鈴薯', '雞肉 洋蔥 馬鈴薯'), ('豬肉 + 青椒', '豬肉 青椒')]

st.set_page_config(page_title="智慧冰箱食譜", page_icon="🧊")

ACCENT = "#2f7d6b"
INK = "#5a4a42"


def _face(cx, cy, mood="happy", k=1.0):
    """可愛的小臉:兩個眼睛、嘴巴、腮紅"""
    mouth = (f'<path d="M{cx-4*k} {cy+3*k}q{4*k} {4*k} {8*k} 0" />' if mood == "happy"
             else f'<path d="M{cx-4*k} {cy+6*k}q{4*k} -{4*k} {8*k} 0" />')
    return (f'<g stroke="{INK}" stroke-width="{1.8*k}" stroke-linecap="round" fill="none">{mouth}</g>'
            f'<circle cx="{cx-6*k}" cy="{cy-2*k}" r="{1.9*k}" fill="{INK}"/><circle cx="{cx+6*k}" cy="{cy-2*k}" r="{1.9*k}" fill="{INK}"/>'
            f'<circle cx="{cx-10*k}" cy="{cy+3*k}" r="{2.4*k}" fill="#e3a99b" opacity=".55"/><circle cx="{cx+10*k}" cy="{cy+3*k}" r="{2.4*k}" fill="#e3a99b" opacity=".55"/>')


def _svg(inner, w=64, h=64, vb="0 0 64 64", cls=""):
    return f'<svg class="{cls}" width="{w}" height="{h}" viewBox="{vb}" xmlns="http://www.w3.org/2000/svg">{inner}</svg>'


EGG = _svg(f'<ellipse cx="32" cy="36" rx="18" ry="22" fill="#fff6df" stroke="#d9c3a0" stroke-width="2"/>' + _face(32, 36))
TOMATO = _svg('<circle cx="32" cy="37" r="21" fill="#cf8a72"/><path d="M32 17l-7-5 2 7-8 1 8 4zM32 17l7-5-2 7 8 1-8 4z" fill="#8fa886"/>'
              '<ellipse cx="24" cy="28" rx="4" ry="2.4" fill="#fff" opacity=".35" transform="rotate(-30 24 28)"/>' + _face(32, 40))
CARROT = _svg('<path d="M21 20c4-5 18-5 22 0L35 57c-1 3-5 3-6 0z" fill="#d9a066"/><path d="M26 17c-3-6 0-10 3-11 1 4 1 7 0 11zM32 16c-1-7 3-11 5-12 1 5 0 8-2 12zM38 17c1-5 5-8 8-8-1 4-3 7-6 9z" fill="#8fa886"/>'
              '<path d="M27 33h5M33 42h4" stroke="#b9803f" stroke-width="1.6" stroke-linecap="round"/>' + _face(32, 29, k=0.8))
BROCCOLI = _svg('<path d="M26 34h12l2 21a3 3 0 0 1-3 3H27a3 3 0 0 1-3-3z" fill="#cfd9b0"/><circle cx="21" cy="27" r="10" fill="#8fa886"/><circle cx="32" cy="20" r="12" fill="#a3b896"/><circle cx="43" cy="27" r="10" fill="#8fa886"/><circle cx="32" cy="31" r="9" fill="#a3b896"/>' + _face(32, 46, k=0.75))
FISH = _svg('<path d="M10 32c7-12 24-14 34-4l10-8v24l-10-8c-10 10-27 8-34-4z" fill="#8fb0b8"/><path d="M44 28l10-8v24l-10-8z" fill="#6f97a1"/><path d="M22 24c4 4 4 12 0 16" fill="none" stroke="#6f97a1" stroke-width="2" stroke-linecap="round"/><circle cx="17" cy="30" r="2.2" fill="#5a4a42"/><path d="M12 35q3 3 6 0" stroke="#5a4a42" stroke-width="1.7" fill="none" stroke-linecap="round"/><circle cx="21" cy="35" r="2.3" fill="#e3a99b" opacity=".6"/>')
FRIDGE_ICON = _svg('<rect x="13" y="4" width="38" height="56" rx="11" fill="#bcd1c4" stroke="#6e8b78" stroke-width="2.4"/><path d="M13 28h38" stroke="#6e8b78" stroke-width="2.4"/><rect x="42" y="14" width="3.4" height="8" rx="1.7" fill="#6e8b78"/><rect x="42" y="34" width="3.4" height="12" rx="1.7" fill="#6e8b78"/>' + _face(28, 16, k=0.8)
                   + '<circle cx="26" cy="44" r="5" fill="#cf8a72"/><path d="M26 39l2-3" stroke="#6e8b78" stroke-width="1.6" stroke-linecap="round"/>', 52, 52, cls="bob")
EMPTY_ART = '<div class="parade">' + "".join(f'<div class="bobwrap" style="animation-delay:{i*0.35}s">{x}</div>' for i, x in enumerate([EGG, TOMATO, CARROT, BROCCOLI, FISH])) + '</div>'
NOTFOUND_ART = '<div class="parade">' + _svg('<circle cx="32" cy="37" r="21" fill="#cf8a72"/><path d="M32 17l-7-5 2 7-8 1 8 4zM32 17l7-5-2 7 8 1-8 4z" fill="#8fa886"/>' + _face(32, 41, mood="sad") + '<path d="M50 14c0-4 6-4 6 0 0 3-4 3-4 7" stroke="#d9a066" stroke-width="2.6" fill="none" stroke-linecap="round"/><circle cx="52" cy="27" r="1.8" fill="#d9a066"/>', 90, 90) + '</div>'

CAT_SVG = {'meat_dish': ('<circle cx="14.5" cy="9.5" r="6.5" fill="#c98a6b"/><ellipse cx="12.3" cy="7.3" rx="2.4" ry="1.5" fill="#fff" opacity=".4"/><path d="M10 14l-5 5" stroke="#efd5a8" stroke-width="2.8" stroke-linecap="round"/><circle cx="4.3" cy="17.3" r="1.8" fill="#efd5a8"/><circle cx="6.8" cy="19.8" r="1.8" fill="#efd5a8"/>', '#c98a6b'), 'vegetable_dish': ('<path d="M10 12h4l.9 8.2H9.1z" fill="#cfd9b0"/><circle cx="7.6" cy="10" r="4" fill="#8fa886"/><circle cx="12" cy="7.2" r="4.6" fill="#a3b896"/><circle cx="16.4" cy="10" r="4" fill="#8fa886"/><circle cx="12" cy="11" r="3.4" fill="#a3b896"/>', '#8fa886'), 'staple': ('<path d="M4.5 11c0-4 3-6.5 7.5-6.5s7.5 2.500 7.500 6.500z" fill="#ffffff" stroke="#e6dcc6" stroke-width="1"/><path d="M3 11h18a9 9 0 0 1-18 0z" fill="#d4b078"/><path d="M9 15.500h6" stroke="#fff" stroke-width="1.400" stroke-linecap="round" opacity=".6"/>', '#d4b078'), 'aquatic': ('<path d="M2 12c3-5.500 9-6.500 13-2.500l6-3.500v12l-6-3.500c-4 4-10 3-13-2.500z" fill="#6f97a1"/><path d="M15 10l6-3.500v12l-6-3.500z" fill="#5f8792"/><circle cx="7" cy="11" r="1.300" fill="#1f2d3a"/>', '#8fb0b8'), 'breakfast': ('<path d="M3.500 13c0-4.500 3.500-8.500 8.500-8.500s8.500 3 8 8c-.5 4.500-4 7.500-8 7-4.500-.5-8.500-2.500-8.500-6.500z" fill="#ffffff" stroke="#e6d8b8" stroke-width="1"/><circle cx="12" cy="12.500" r="3.700" fill="#e3c27e"/><ellipse cx="10.800" cy="11.300" rx="1.100" ry=".7" fill="#fff" opacity=".6"/>', '#d9a066'), 'soup': ('<path d="M8 7c0-1.800 1.800-1.800 1.800-3.500M12 7c0-1.800 1.800-1.800 1.800-3.500M16 7c0-1.800 1.800-1.800 1.800-3.500" stroke="#9aa3ad" stroke-width="1.500" stroke-linecap="round" fill="none"/><path d="M3 10.500h18a9 9 0 0 1-18 0z" fill="#c9936b"/><path d="M5 10.500h14" stroke="#f0dcc0" stroke-width="2" stroke-linecap="round"/>', '#c9936b'), 'drink': ('<path d="M14 9l2.500-6.500" stroke="#cf8a72" stroke-width="1.800" stroke-linecap="round"/><path d="M5.500 8h13l-1.600 12.500H7.100z" fill="#c3d0dc"/><path d="M6.200 13h11.600l-.9 7.500H7.100z" fill="#6f97a1"/>', '#9fb3c4'), 'dessert': ('<path d="M5.500 12.500h13L17 20.500H7z" fill="#d9a066"/><path d="M5 12.500c0-3 2-4.500 3.500-4.500C9 5 15 5 15.500 8c2 0 3.500 1.800 3.500 4.500z" fill="#d9aab0"/><circle cx="12" cy="4.600" r="1.600" fill="#c0675a"/>', '#c9a0a8'), 'semi-finished': ('<rect x="3.500" y="7" width="17" height="13" rx="2.500" fill="#a7a3c2"/><path d="M3.500 11.500h17" stroke="#8b87aa" stroke-width="1.500"/><rect x="9.500" y="7" width="5" height="4.500" fill="#e3c27e"/>', '#a7a3c2'), 'condiment': ('<rect x="9" y="2.500" width="6" height="3" rx="1" fill="#6b5340"/><path d="M9.500 5.500h5v3l2.500 3v8.500a1.500 1.500 0 0 1-1.500 1.500h-7A1.500 1.500 0 0 1 7 20v-8.500l2.500-3z" fill="#b3926a"/><rect x="8" y="13" width="8" height="4.500" rx="1" fill="#fff3d9"/>', '#b3926a')}   # 料理類型 -> (彩色小插圖, 底圈顏色)


def cat_icon(cat):
    if cat not in CAT_SVG: return ''
    p, c = CAT_SVG[cat]
    return f'<span class="ci" ><svg width="24" height="24" viewBox="0 0 24 24">{p}</svg></span>'


st.markdown(f"""<style>
@import url('https://fonts.googleapis.com/css2?family=Chiron+GoRound+TC:wght@400;700&display=swap');
.stApp, .stApp *:not([data-testid="stIconMaterial"]):not(svg):not(path) {{ font-family: 'Chiron GoRound TC', 'Noto Sans TC', 'PingFang TC', 'Microsoft JhengHei', sans-serif; }}
.block-container {{ padding-top: 5.2rem; max-width: 760px; }}
footer {{ visibility: hidden; }}
header[data-testid="stHeader"] {{ background: transparent; }}
.stApp {{ background-image: linear-gradient(180deg, rgba(190,184,160,.42) 0px, rgba(190,184,160,.16) 380px, rgba(190,184,160,.08) 100%); }}
[data-testid="stVerticalBlockBorderWrapper"] {{ background: rgba(255,250,240,.10); border-color: rgba(150,144,120,.38) !important; }}
div[data-baseweb="input"]:focus-within {{ border-color:#8f8a6c !important; }}
.hero {{ display:flex; align-items:center; gap:14px; margin-bottom:.2rem; }}
.hero h1 a, .hero [data-testid="stHeaderActionElements"] {{ display:none !important; }}
.hero h1 {{ margin:0; padding:0 !important; font-size:clamp(1.55rem, 7vw, 2.1rem); letter-spacing:.03em; font-weight:800; }}
.hero h1 .hl {{ background: linear-gradient(transparent 62%, rgba(205,192,140,.6) 62%); padding:0 .15em; }}
.hero-sub {{ opacity:.7; margin:.1rem 0 1.2rem 66px; font-size:.95rem; }}
.parade {{ display:flex; justify-content:center; align-items:flex-end; gap:6px; flex-wrap:wrap; }}
.bob, .bobwrap {{ animation: bob 2.8s ease-in-out infinite; }}
@keyframes bob {{ 0%,100% {{ transform: translateY(0); }} 50% {{ transform: translateY(-6px); }} }}
@media (prefers-reduced-motion: reduce) {{ .bob, .bobwrap {{ animation: none; }} }}
.empty {{ text-align:center; padding:1.4rem 0 .8rem; }}
.empty p {{ margin:.8rem 0 0; opacity:.75; font-size:1.02rem; }}
.pill {{ display:inline-block; padding:.14rem .75rem; border-radius:999px; font-size:.86rem; font-weight:700; letter-spacing:.02em; }}
.pill.ok {{ background:rgba(143,168,134,.28); color:#5d7552; }}
.pill.sub {{ background:rgba(212,176,120,.32); color:#85622b; }}
.pill.buy {{ background:rgba(201,139,107,.26); color:#98593b; }}
.ttl {{ display:flex; align-items:center; gap:10px; font-size:1.3rem; font-weight:800; margin:.1rem 0 .15rem; line-height:1.3; }}
.ci {{ width:38px; height:38px; border-radius:50%; display:inline-flex; align-items:center; justify-content:center; flex:none; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius:16px; }}
[class*="st-key-tile"] button {{ border-radius:16px !important; min-height:3.4rem !important; height:auto !important; padding:.7rem 1rem !important; justify-content:flex-start !important; text-align:left !important; }}
[class*="st-key-tile"] button p {{ text-align:left !important; margin:0 !important; line-height:1.4 !important; }}
[class*="st-key-tilesel"] button {{ background:rgba(143,138,108,.34) !important; border:2px solid #7d785a !important; }}
.stButton > button {{ border-radius:999px; border:1.5px solid rgba(150,144,120,.55); background:rgba(190,184,160,.22); font-weight:600; transition: transform .12s; }}
.stButton > button:hover {{ transform: translateY(-2px); border-color:#8f8a6c; color:#5f5b3f; }}
.note {{ opacity:.7; font-size:.92rem; margin:.1rem 0 .5rem; }}
</style>""", unsafe_allow_html=True)


def data_sig():
    """資料檔內容的指紋;檔案一換,指紋就變,下面的 load() 就會重新讀取"""
    return hashlib.md5(open('recipes_clean.json', 'rb').read()).hexdigest()[:8]


@st.cache_data
def load(sig):
    d = pd.read_json('recipes_clean.json')
    text = d['name'] + ' ' + d['ingredients'].map(' '.join)
    return d[~text.str.contains('兔')].reset_index(drop=True)      # 不收兔肉料理


@st.cache_data(show_spinner="辨識中...")
def identify(b, mt, _key=None): return identify_ingredients(b, mt, api_key=_key)


DIET_SEA = ['蝦', '魚', '螃蟹', '花枝', '蛤蜊', '生蠔', '海參']
DIET_POULTRY = ['雞肉', '雞胸肉', '雞腿', '雞翅', '雞爪', '鴨肉', '兔肉', '半隻雞', '雞', '雞湯']
DIET_PORK = ['豬肉', '五花肉', '排骨', '豬蹄', '豬肝', '豬前肘', '培根', '火腿']
DIET = {'不吃豬肉': DIET_PORK, '不吃牛肉': ['牛肉'], '不吃羊肉': ['羊肉'], '不吃雞鴨肉': DIET_POULTRY, '不吃海鮮': DIET_SEA,
        '蛋奶素(不吃肉與海鮮)': DIET_PORK + ['牛肉', '羊肉', '肉類'] + DIET_POULTRY + DIET_SEA}


DIET_PAT = {      # 除了食材分類,也直接檢查用量文字,抓得到火腿腸、蠔油、雞精、高湯、絞肉這類藏著的成分
    '不吃豬肉': r'豬|五花|排骨|培根|火腿|絞肉|肉末|肉餡|臘腸|香腸',
    '不吃牛肉': r'牛(?![奶乳]|油果)',
    '不吃羊肉': r'羊',
    '不吃雞鴨肉': r'雞(?!蛋)|鴨(?!蛋)|鵝',
    '不吃海鮮': r'魚|蝦|蟹|蛤|蠔|蚵|花枝|魷|海參|干貝|鮭|鱸|章魚|海鮮',
    '蛋奶素(不吃肉與海鮮)': r'肉(?![桂豆])|豬|牛(?![奶乳]|油果)|羊|雞(?!蛋)|鴨(?!蛋)|鵝|魚|蝦|蟹|蛤|蠔|蚵|花枝|魷|海參|干貝|鮭|鱸|章魚|海鮮|培根|火腿|臘腸|香腸|排骨|高湯|骨',
}


def diet_filter(d, diets):
    if not diets: return d
    pat = re.compile('|'.join(DIET_PAT[x] for x in diets))
    txt = d['name_tw'].astype(str) + ' ' + d['amounts_tw'].map(lambda a: ' '.join(map(str, a)))
    return d[~txt.map(lambda t: bool(pat.search(t)))]


def _pick(key, i):
    st.session_state[key] = None if st.session_state.get(key) == i else i


def _fill(s): st.session_state['ing'] = s


IMG = re.compile(r'!\[[^\]]*\]\([^)]*\)|<img[^>]*>')      # 圖片語法:網站顯示不出圖,直接拿掉


def render_steps(steps):
    """步驟轉成 markdown:【小標題】用粗體,其餘依序編號(遇到小標題重新編號);圖片拿掉"""
    blocks, cur, n = [], [], 0
    for s in steps:
        s = IMG.sub('', str(s)).strip()
        if not s: continue
        if s.startswith('【') and s.endswith('】'):
            if cur: blocks.append("\n".join(cur)); cur = []
            blocks.append(f"**{s[1:-1]}**"); n = 0
        else:
            n += 1; cur.append(f"{n}. {s}")
    if cur: blocks.append("\n".join(cur))
    return "\n\n".join(blocks)


def card(r, flat=False):
    """一道菜的卡片(flat=True:放在展開區裡用,不再包框、不再有巢狀展開)"""
    box = lambda: contextlib.nullcontext() if flat else st.container(border=True)
    row = df.loc[r['idx']]
    d = int(r['difficulty']) if pd.notna(r['difficulty']) else 0
    meta = [CAT_NAME.get(r['category'], ''), '難度 ' + '★' * d + '☆' * (5 - d),
            f"{int(r['kcal'])} 大卡" if pd.notna(r['kcal']) else '']
    with box():
        _title = r['name_alt'] if r['subs'] and r['name_alt'] != r['name'] else r['name']
        st.markdown(f'<div class="ttl">{cat_icon(r["category"])}<span>{_title}</span></div>', unsafe_allow_html=True)
        if r['subs'] and r['name_alt'] != r['name']:
            st.caption(f"變通版(原食譜:{r['name']})")
        st.caption(" · ".join(m for m in meta if m))
        if r['missing']:
            st.markdown(f'<span class="pill buy">需採買 {len(r["missing"])} 樣</span>　{"、".join(r["missing"])}', unsafe_allow_html=True)
        elif r['subs'] or r['omits']:
            st.markdown('<span class="pill sub">可變通完成</span>', unsafe_allow_html=True)
        else:
            st.markdown('<span class="pill ok">食材齊全</span>', unsafe_allow_html=True)
        for s in r['subs']:
            st.markdown(f"缺 **{s['need']}** → 可改用你有的 **{s['alt']}**(相似度:{s['level']})  \n"
                        f":gray[{s['note']}]")
        for o in r['omits']:
            st.markdown(f"缺 **{o['need']}** → 可以省略  \n:gray[{o['note']}]")
        st.markdown("已有:" + "、".join(r['have']))
        if r['missing_minor']:
            st.caption("副食材(可省略):" + "、".join(r['missing_minor']))
            g = [f"{m}:{GLOSS[m]}" for m in r['missing_minor'] if m in GLOSS]
            if g: st.caption("　".join(g))
        if r['pantry_subs']:
            with (contextlib.nullcontext() if flat else st.expander(f"沒有的調味料怎麼辦({len(r['pantry_subs'])} 項)")):
                if flat: st.markdown(f"**沒有的調味料怎麼辦({len(r['pantry_subs'])} 項)**")
                for x in r['pantry_subs']:
                    st.markdown(f"**{x['need']}**　{'可替代' if x['kind'] == '替代' else '可省略'}  \n:gray[{x['text']}]")
        if r['missing_pantry']:
            st.caption("需要補的調味料:" + "、".join(r['missing_pantry']))
        with (contextlib.nullcontext() if flat else st.expander("查看用量與步驟")):
            st.markdown("**用量**")
            st.markdown("\n".join(f"- {a}" for a in row['amounts_tw']))
            st.markdown("**步驟**")
            st.markdown(render_steps(row['steps_tw']))


R.refresh()
SIG = data_sig()
df = load(SIG)
if 'seen_photos' not in st.session_state:
    st.session_state.seen_photos = set()

st.markdown(f'<div class="hero">{FRIDGE_ICON}<h1><span class="hl">智慧冰箱食譜</span></h1></div><div class="hero-sub">輸入冰箱裡有的食材,找今天能煮的菜</div>', unsafe_allow_html=True)

# ---------- 輸入食材 ----------
text = st.text_input("輸入食材", key='ing', placeholder="例如:雞蛋 番茄 洋蔥(用空格或頓號分隔)")

with st.expander("用照片辨識食材"):
    own_key = st.text_input("使用自己的 Gemini 金鑰(選填,填了就不受次數限制)", type="password")
    photo = st.file_uploader("上傳冰箱或食材照片", type=["jpg", "jpeg", "png", "jfif"])
    if photo:
        b = photo.getvalue()
        h = hashlib.md5(b).hexdigest()
        is_new = h not in st.session_state.seen_photos
        if is_new and not own_key and len(st.session_state.seen_photos) >= MAX_FREE_PHOTOS:
            st.warning(f"本次使用的免費照片辨識次數已用完(上限 {MAX_FREE_PHOTOS} 張)。"
                       "可以改用文字輸入,或填入自己的 Gemini 金鑰。")
        else:
            mt = "image/png" if (photo.name or "").lower().endswith(".png") else "image/jpeg"
            try:
                text += " " + identify(b, mt, _key=own_key or None)
                st.session_state.seen_photos.add(h)
            except Exception as e:
                st.error(f"圖片辨識失敗:{e}")

have = normalize(text)
if have:
    st.markdown("已辨識食材:" + "、".join(have))

# ---------- 篩選設定 ----------
with st.expander("篩選設定"):
    c1, c2 = st.columns(2)
    miss_n = c1.slider("最多需採買幾樣主食材(可替代、可省略的不算)", 0, 4, 2)
    top_n = c2.slider("最多顯示幾道菜", 5, 50, 20)
    cat_keys = st.multiselect("料理類型(不選 = 全部)", list(CAT_NAME), format_func=lambda k: CAT_NAME[k])
    must = st.multiselect("最想先用掉的食材(選填,推薦的菜一定會用到)", have) if have else []
    diet = st.multiselect("飲食限制(選填)", list(DIET), help="依食譜的食材清單篩選;醬料或高湯裡藏的成分(例如蠔油、肉燥)不一定檢查得到。")
    excl = sorted({x for d_ in diet for x in DIET[d_]})
    dfx = diet_filter(df, diet)
    pantry = st.multiselect("家裡有的調味料(沒勾選的會標示為缺料)", R.PANTRY_ALL, default=DEFAULT_PANTRY)
    strict = st.checkbox("只推薦「調味料我都有」的食譜", value=False)
    only_ready = st.checkbox("只顯示現有食材可完成的", value=False, help="包含食材都齊全的,以及用替代或省略就能煮的菜")
    sort_by = st.selectbox("排序方式", ['推薦(預設)', '最容易上手(難度低)'] if only_ready else ['推薦(預設)', '最少需要採買', '最容易上手(難度低)'])
    use_sub = True
    if st.query_params.get("demo") == "1":      # 展示用:網址後面加 ?demo=1 才會出現,可以關掉替代功能做對比
        use_sub = st.checkbox("【展示用】開啟缺料變通", value=True)
    st.caption("排序:越能用到你輸入的食材、缺料越少越前面,並讓相似的食譜分散開。")

# ---------- 結果 ----------
mode = st.radio("看法", ['單道菜', '配一餐', '連續配餐'], horizontal=True, label_visibility='collapsed', help="配一餐:主菜+蔬菜+湯。連續配餐:連續配好幾餐,並列出要採買的食材。") if have else '單道菜'


def render_menu(p, title, kk):
    """一份菜單:大方塊裡是三道菜,點哪道,做法就展開在那道菜下面"""
    buy = "、".join(p['buy']) if p['buy'] else "不用買東西"
    with st.container(border=True):
        st.markdown(f'<div class="ttl"><span>{title}</span></div>', unsafe_allow_html=True)
        st.markdown(f"用到你的 **{len(p['used'])}** 樣食材:{'、'.join(p['used'])}  \n需另外採買:{buy}")
        skey = f"sel_{kk}_{p['dishes'][0]['idx']}"
        for i, d in enumerate(p['dishes']):
            tier = '需採買 ' + str(len(d['missing'])) + ' 樣' if d['missing'] else ('可變通完成' if (d['subs'] or d['omits']) else '食材齊全')
            cls = 'buy' if d['missing'] else ('sub' if (d['subs'] or d['omits']) else 'ok')
            chosen = st.session_state.get(skey) == i
            st.button(f"{d['slot']}　**{d['name_alt'] if d['subs'] else d['name']}**", key=f"tile{'sel' if chosen else ''}_{kk}_{i}_{skey}",
                      use_container_width=True, on_click=_pick, args=(skey, i))
            st.markdown(f'<span class="pill {cls}">{tier}</span>' + ('　<span style="color:#8a8670;font-size:.85rem">點一下看做法</span>' if not chosen else ''), unsafe_allow_html=True)
            if chosen:
                with st.container(border=True):
                    card(pd.Series(d), flat=True)


_mkw = dict(exclude=excl, pantry=pantry, use_sub=use_sub, max_missing=0 if only_ready else miss_n, strict_pantry=strict, must_use=must)
if have and mode == '配一餐':
    plans = plan_meal(dfx, have, **_mkw)
    if not plans:
        st.markdown(f'<div class="empty">{NOTFOUND_ART}<p>湊不出一餐<br>試著多輸入幾樣食材,或放寬篩選設定(例如取消「只顯示現有食材可完成的」、提高可採買的樣數)</p></div>', unsafe_allow_html=True)
    for k, p in enumerate(plans, 1):
        render_menu(p, f"菜單 {k}", k)
    st.caption("配法:讓三道菜合起來用到最多你有的食材、要另外買的最少,三套菜單的主菜不重複。")
elif have and mode == '連續配餐':
    n_meals = st.slider("要配幾餐", 2, 5, 3)
    wk = plan_week(dfx, have, n_meals=n_meals, **_mkw)
    if not wk['meals']:
        st.markdown(f'<div class="empty">{NOTFOUND_ART}<p>湊不出菜單<br>試著多輸入幾樣食材,或放寬篩選設定</p></div>', unsafe_allow_html=True)
    else:
        with st.container(border=True):
            st.markdown(f'<div class="ttl"><span>採買清單</span></div>', unsafe_allow_html=True)
            if wk['shopping']:
                for name, ms in wk['shopping'].items():
                    st.markdown(f"- **{name}**(第 {'、'.join(map(str, ms))} 餐用)")
            else:
                st.markdown("這幾餐都不用另外買東西")
            if wk['left']:
                st.caption("沒用到的食材:" + "、".join(wk['left']))
            if len(wk['meals']) < n_meals:
                st.caption(f"你的食材只夠排 {len(wk['meals'])} 餐")
        for k, p in enumerate(wk['meals'], 1):
            render_menu(p, f"第 {k} 餐", f"w{k}")
    st.caption("做法:每一餐用掉的食材就從清單扣掉,下一餐用剩下的接著配;一餐不會把食材一次用光。這裡假設每樣食材你只有一份。")
elif not have:
    st.markdown(f'<div class="empty">{EMPTY_ART}<p>先輸入食材,或點一下範例</p></div>', unsafe_allow_html=True)
    for col, (label, val) in zip(st.columns(len(EXAMPLES)), EXAMPLES):
        col.button(label, on_click=_fill, args=(val,), use_container_width=True)
else:
    res = recommend(dfx, have, max_missing=miss_n, top_n=200 if (only_ready or sort_by != '推薦(預設)') else top_n, pantry=pantry, strict_pantry=strict,
                    must_use=must, categories=cat_keys or None, use_sub=use_sub, exclude=excl)
    if not res.empty and (only_ready or sort_by != '推薦(預設)'):
        total = res.attrs.get('total')
        if only_ready: res = res[res['n_unsolved'] == 0]
        if sort_by == '最少需要採買':
            res = res.sort_values(['n_unsolved', 'n_miss_p', 'score'], ascending=[True, True, False], kind='stable')
        elif sort_by == '最容易上手(難度低)':
            res = res.assign(_d=res['difficulty'].fillna(9)).sort_values(['_d', 'n_unsolved', 'score'], ascending=[True, True, False], kind='stable')
        res = res.head(top_n).reset_index(drop=True)
        res.attrs['total'] = total
    if res.empty:
        st.markdown(f'<div class="empty">{NOTFOUND_ART}<p>找不到符合的食譜<br>試著放寬缺料數、調味料限制、料理類型或「一定要用到」的食材</p></div>', unsafe_allow_html=True)
    else:
        n_ok = int((res['n_unsolved'] == 0).sum()); n_sub = int(((res['n_unsolved'] == 0) & ((res['subs'].map(len) + res['omits'].map(len)) > 0)).sum())
        st.markdown(f"**找到 {res.attrs.get('total', len(res))} 道,顯示前 {len(res)} 道**")
        st.caption(f"其中 {n_ok} 道不用買東西(食材齊全 {n_ok - n_sub}、可變通完成 {n_sub}),{len(res) - n_ok} 道需要採買")
    for _, r in res.iterrows():
        card(r)

st.divider()
st.caption(f"食譜資料來源:HowToCook(Unlicense,公有領域)。食材辨識使用 Google Gemini。本網站為專題作品。　資料版本 {SIG}・共 {len(df)} 道")
