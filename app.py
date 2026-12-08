import hashlib, re, contextlib
import pandas as pd, streamlit as st
import recommend as R
from recommend import (GLOSS, normalize, recommend, plan_meal, plan_week, identify_ingredients, DEFAULT_PANTRY,
                       parse_have_qty, fmt_qty, suggest_format, MEAL_FORMATS,
                       APPLIANCES, needs_appliances, scale_amount_line, explain, is_fried, is_spicy, is_veggie, is_lowcal, parse_request, simple_soup, describe)

MAX_FREE_ASK = 10       # 每位訪客最多用網站金鑰讓 AI 解析幾次「一句話條件」,超過改用關鍵字規則
MAX_FREE_PHOTOS = 5      # 每位訪客(每次開啟網頁)最多可用網站金鑰辨識幾張照片

CAT_NAME = {'meat_dish': '肉類', 'vegetable_dish': '蔬菜', 'staple': '主食', 'aquatic': '水產',
            'breakfast': '早餐', 'soup': '湯品', 'drink': '飲品', 'dessert': '甜點',
            'semi-finished': '半成品', 'condiment': '醬料'}
EXAMPLES = [('雞蛋 + 番茄', '雞蛋 番茄'), ('雞肉 + 洋蔥 + 馬鈴薯', '雞肉 洋蔥 馬鈴薯'), ('豬肉 + 青椒', '豬肉 青椒')]

st.set_page_config(page_title="智慧冰箱食譜", page_icon="🧊", layout="wide")

ACCENT = "#B7791F"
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
FRIDGE_ICON = _svg('<rect x="13" y="4" width="38" height="56" rx="11" fill="#FBE7A8" stroke="#C9A04A" stroke-width="2.4"/><path d="M13 28h38" stroke="#C9A04A" stroke-width="2.4"/><rect x="42" y="14" width="3.4" height="8" rx="1.7" fill="#C9A04A"/><rect x="42" y="34" width="3.4" height="12" rx="1.7" fill="#C9A04A"/>' + _face(28, 16, k=0.8)
                   + '<circle cx="26" cy="44" r="5" fill="#cf8a72"/><path d="M26 39l2-3" stroke="#C9A04A" stroke-width="1.6" stroke-linecap="round"/>', 52, 52, cls="bob")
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
.block-container {{ padding-top: 4.6rem; max-width: 1080px; }}
footer {{ visibility: hidden; }}
header[data-testid="stHeader"] {{ background: transparent; }}
.stApp {{ background-image: linear-gradient(180deg, rgba(255,222,120,.55) 0px, rgba(255,236,168,.26) 380px, rgba(255,244,200,.10) 100%); }}
[data-testid="stVerticalBlockBorderWrapper"] {{ background: rgba(255,253,244,.78); border-color: rgba(201,160,70,.36) !important; }}
div[data-baseweb="input"]:focus-within {{ border-color:#C98A1B !important; }}
.hero {{ display:flex; align-items:center; gap:14px; margin-bottom:.2rem; }}
.hero h1 a, .hero [data-testid="stHeaderActionElements"] {{ display:none !important; }}
.hero h1 {{ margin:0; padding:0 !important; font-size:clamp(1.55rem, 7vw, 2.1rem); letter-spacing:.03em; font-weight:800; }}
.hero h1 .hl {{ background: linear-gradient(transparent 62%, rgba(255,212,100,.68) 62%); padding:0 .15em; }}
.hero-sub {{ opacity:.7; margin:.1rem 0 .6rem 66px; font-size:.95rem; }}
.parade {{ display:flex; justify-content:center; align-items:flex-end; gap:6px; flex-wrap:wrap; }}
.bob, .bobwrap {{ animation: bob 2.8s ease-in-out infinite; }}
@keyframes bob {{ 0%,100% {{ transform: translateY(0); }} 50% {{ transform: translateY(-6px); }} }}
@media (prefers-reduced-motion: reduce) {{ .bob, .bobwrap {{ animation: none; }} }}
.empty {{ text-align:center; padding:1.4rem 0 .8rem; }}
.empty p {{ margin:.8rem 0 0; opacity:.75; font-size:1.02rem; }}
.pill {{ display:inline-block; padding:.14rem .75rem; border-radius:999px; font-size:.86rem; font-weight:700; letter-spacing:.02em; }}
.pill.ok {{ background:rgba(150,170,70,.22); color:#5E7A1F; }}
.pill.sub {{ background:rgba(245,190,70,.30); color:#8A5E0B; }}
.pill.buy {{ background:rgba(214,150,90,.26); color:#9A5F2A; }}
.ttl {{ display:flex; align-items:center; gap:10px; font-size:1.3rem; font-weight:800; margin:.1rem 0 .15rem; line-height:1.3; }}
.ci {{ width:38px; height:38px; border-radius:50%; display:inline-flex; align-items:center; justify-content:center; flex:none; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius:16px; }}
[class*="st-key-tile"] button {{ border-radius:16px !important; min-height:3.4rem !important; height:auto !important; padding:.7rem 1rem !important; justify-content:flex-start !important; text-align:left !important; }}
[class*="st-key-tile"] button p {{ text-align:left !important; margin:0 !important; line-height:1.4 !important; }}
[class*="st-key-tilesel"] button {{ background:rgba(245,196,84,.42) !important; border:2px solid #B7791F !important; }}
.stButton > button {{ border-radius:999px; border:1.5px solid rgba(201,160,70,.50); background:rgba(255,225,140,.42); font-weight:600; transition: transform .12s; }}
.stButton > button:hover {{ transform: translateY(-2px); border-color:#C98A1B; color:#5A4630; }}
.note {{ opacity:.7; font-size:.92rem; margin:.1rem 0 .5rem; }}
</style>""", unsafe_allow_html=True)

st.markdown("""<style>
:root { --moss:#B7791F; --moss-soft:rgba(214,160,50,.20); --line:rgba(201,160,70,.32); }
/* 同一排的卡片等高 */
[data-testid="stHorizontalBlock"] { align-items:stretch; }
[data-testid="stColumn"] { display:flex !important; flex-direction:column; }
[data-testid="stColumn"] > [data-testid="stVerticalBlock"] { flex:1; }
[data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"] { flex:1; }
[data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"] > [data-testid="stVerticalBlock"] { height:100%; }
/* 分頁 */
.stTabs [data-baseweb="tab-list"] { gap:.4rem; border-bottom:1px solid var(--line); }
.stTabs [data-baseweb="tab"] { height:2.6rem; padding:0 1.1rem; border-radius:999px 999px 0 0; font-weight:700; }
.stTabs [data-baseweb="tab-highlight"] { background:var(--moss) !important; height:3px; }
.stTabs [aria-selected="true"] { color:#5A4630 !important; }
/* 輸入列 */
div[data-baseweb="input"] { border-radius:14px; background:rgba(255,252,245,.85); }
div[data-baseweb="input"] input { font-size:1.08rem; padding-top:.7rem; padding-bottom:.7rem; }
[data-testid="stTextInput"] label p { font-weight:700; }
[data-testid="stExpander"] { border-radius:14px; border-color:var(--line) !important; background:rgba(255,252,245,.45); }
[data-testid="stExpander"] summary:hover { color:#5A4630; }
/* 莫蘭迪色的選取元件(不用預設橘色) */
[data-baseweb="radio"] div[role="radio"][aria-checked="true"] > div:first-child, [data-baseweb="radio"] input:checked + div { background:var(--moss) !important; border-color:var(--moss) !important; }
[data-baseweb="checkbox"] span[aria-checked="true"], [data-baseweb="checkbox"] input:checked + div { background:var(--moss) !important; border-color:var(--moss) !important; }
[data-baseweb="slider"] [role="slider"] { background:var(--moss) !important; box-shadow:none !important; }
[data-baseweb="tag"] { background:var(--moss-soft) !important; color:#5A4630 !important; }
[data-testid="stSegmentedControl"] { margin:.3rem 0 .2rem; }
[data-testid="stSegmentedControl"] button { border-radius:999px; }
[data-testid="stSegmentedControl"] button[aria-checked="true"], [data-testid="stSegmentedControl"] button[kind="segmented_controlActive"] { background:var(--moss) !important; color:#fff !important; border-color:var(--moss) !important; }
/* 步驟引導(空畫面) */
.steps { display:grid; grid-template-columns:repeat(3,1fr); gap:.8rem; margin:1.1rem 0 .4rem; }
.step { background:rgba(255,252,245,.6); border:1px solid var(--line); border-radius:16px; padding:.9rem 1rem; }
.step b { display:block; font-size:1.02rem; margin-bottom:.15rem; }
.step span { opacity:.72; font-size:.9rem; line-height:1.5; }
.step i { font-style:normal; display:inline-flex; width:1.6rem; height:1.6rem; border-radius:50%; background:var(--moss); color:#fff; align-items:center; justify-content:center; font-size:.85rem; font-weight:700; margin-bottom:.45rem; }
@media (max-width:700px) { .steps { grid-template-columns:1fr; } }
/* 結果摘要 */
.stats { display:flex; flex-wrap:wrap; gap:.2rem 1.5rem; margin:.5rem 0 .9rem; align-items:baseline; }
.stat { display:flex; align-items:baseline; gap:.35rem; }
.stat b { font-size:1.3rem; line-height:1.2; }
.stat span { font-size:.9rem; opacity:.7; }
.mt { font-size:.88rem; opacity:.68; margin-left:.7rem; }
.stat.good b { color:#5E7A1F; } .stat.warn b { color:#9A5F2A; }
/* 食譜卡片內部 */
.chips { display:flex; flex-wrap:wrap; gap:.35rem; margin:.3rem 0 .5rem; }
.chip { display:inline-block; padding:.12rem .62rem; border-radius:999px; font-size:.86rem; background:rgba(250,220,130,.42); }
.chip.have { background:rgba(150,170,70,.20); color:#5E7A1F; }
.chip.need { background:rgba(214,150,90,.22); color:#9A5F2A; }
.chip.meta { background:transparent; border:1px solid var(--line); color:#7A6A4F; }
.lbl { font-size:.84rem; opacity:.62; margin-right:.2rem; flex:none; }
.row { display:flex; flex-wrap:wrap; align-items:center; gap:.35rem; margin:.45rem 0; }
.badges { display:flex; flex-wrap:wrap; align-items:center; gap:.4rem; margin:.3rem 0 .4rem; }
.swap { background:rgba(250,200,90,.20); border-left:3px solid #E0B04A; border-radius:10px; padding:.5rem .8rem; margin:.4rem 0; line-height:1.55; }
.swap .arr { opacity:.55; margin:0 .25rem; }
.swap .why { font-size:.87rem; opacity:.72; margin-top:.1rem; }
.swap.omit { background:rgba(190,170,110,.16); border-left-color:#C98A1B; }
/* 一步一頁的引導 */
.qtitle { font-size:1.55rem; font-weight:800; margin:1.1rem 0 .2rem; letter-spacing:.02em; }
.qsub { opacity:.62; font-size:.95rem; margin:0 0 .8rem; }
.dots { display:flex; gap:.45rem; margin:.6rem 0 .2rem; }
.dots i { width:2.2rem; height:.28rem; border-radius:999px; background:rgba(201,160,70,.26); }
.dots i.on { background:var(--moss); }
[data-testid="stPills"] button { border-radius:999px; font-size:1.02rem; padding:.45rem 1.1rem; }
[data-testid="stNumberInput"] input { font-size:1.6rem; text-align:center; font-weight:800; }
.stButton > button[kind="primary"] { background:var(--moss); border-color:var(--moss); color:#fff; min-height:3rem; font-size:1.05rem; }
.stButton > button[kind="tertiary"] { background:none; border:none; border-radius:8px; color:#7A6A4F; font-weight:600; text-decoration:underline; text-underline-offset:3px; padding:.2rem .3rem; min-height:0; }
.stButton > button[kind="tertiary"]:hover { transform:none; color:#5A4630; }
.flabel { font-size:.9rem; font-weight:700; opacity:.7; margin:.9rem 0 .25rem; }
.flabel:first-child { margin-top:.2rem; }
/* 關於頁 */
.bars { margin:.4rem 0 1.2rem; }
.bar { display:grid; grid-template-columns:minmax(8rem,14rem) 1fr 4.2rem; align-items:center; gap:.7rem; margin:.4rem 0; font-size:.92rem; }
.bar .tr { height:12px; border-radius:999px; background:rgba(201,160,70,.20); overflow:hidden; }
.bar .fl { height:100%; border-radius:999px; background:#E2B84F; }
.bar .fl.hi { background:#9DB04A; } .bar .fl.lo { background:#D9A27A; }
.bar .v { text-align:right; font-weight:700; }
.aboutgrid { display:grid; grid-template-columns:repeat(2,1fr); gap:.9rem; }
@media (max-width:700px) { .aboutgrid { grid-template-columns:1fr; } .bar { grid-template-columns:1fr 3.6rem; } .bar .tr { grid-column:1 / -1; order:3; } }
.card2 { background:rgba(255,252,245,.6); border:1px solid var(--line); border-radius:16px; padding:1rem 1.2rem; }
.card2 h4 { margin:.1rem 0 .4rem; }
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


def row_chips(label, items, cls):
    """一列:左邊標題、右邊一排標籤(標題與標籤在同一行,換行時才往下)"""
    return f'<div class="row"><span class="lbl">{label}</span>' + ''.join(f'<span class="chip {cls}">{i}</span>' for i in items) + '</div>'


def chips(items, cls):
    return '<div class="chips">' + ''.join(f'<span class="chip {cls}">{i}</span>' for i in items) + '</div>'


def card(r, flat=False):
    """一道菜的卡片(flat=True:放在選單裡用,不再包框、不再有巢狀展開)"""
    box = lambda: contextlib.nullcontext() if flat else st.container(border=True)
    row = df.loc[r['idx']]
    d = int(r['difficulty']) if pd.notna(r['difficulty']) else 0
    meta = [CAT_NAME.get(r['category'], ''), '難度 ' + '★' * d if d else '',
            f"整道約 {int(r['kcal'])} 大卡" if pd.notna(r['kcal']) else '',
            ('需要' + '、'.join(row['need_app'])) if row['need_app'] else '']
    renamed = bool(r['subs']) and r['name_alt'] != r['name']
    with box():
        _title = r['name_alt'] if renamed else r['name']
        if not flat: st.markdown(f'<div class="ttl">{cat_icon(r["category"])}<span>{_title}</span></div>', unsafe_allow_html=True)
        if renamed:
            st.caption(f"變通版(原食譜:{r['name']})")
        _dn = describe(r['name'])
        if _dn: st.caption(_dn)
        n_buy = len(r['missing']) + len(r.get('qty_short') or [])
        if n_buy: badge = f'<span class="pill buy">需採買 {n_buy} 樣</span>'
        elif r['subs'] or r['omits']: badge = '<span class="pill sub">可變通完成</span>'
        else: badge = '<span class="pill ok">食材齊全</span>'
        st.markdown('<div class="badges">' + badge + '<span class="mt">' + ' · '.join(m for m in meta if m) + '</span></div>', unsafe_allow_html=True)
        used_all = list(r['have']) + [s_['alt'] for s_ in r['subs'] if s_['alt'] not in r['have']]
        if used_all and not flat:
            st.caption(f"為什麼推這道:用到你的 {len(used_all)}/{len(have)} 樣食材({'、'.join(used_all)})")
        if r['missing']:
            st.markdown(row_chips('缺少', r['missing'], 'need'), unsafe_allow_html=True)
        if r.get('qty_short'):
            st.markdown(row_chips('數量不夠', [f"{q['ing']}(食譜要 {q['need']},你有 {q['have']})" for q in r['qty_short']], 'need'), unsafe_allow_html=True)
        for s_ in r['subs']:
            st.markdown(f'<div class="swap">缺 <b>{s_["need"]}</b><span class="arr">→</span>改用你有的 <b>{s_["alt"]}</b>'
                        f'<span class="lbl"> 相似度:{s_["level"]}</span><div class="why">{s_["note"]}</div></div>', unsafe_allow_html=True)
        for o in r['omits']:
            st.markdown(f'<div class="swap omit">缺 <b>{o["need"]}</b><span class="arr">→</span>可以省略<div class="why">{o["note"]}</div></div>', unsafe_allow_html=True)
        if r['missing_pantry']:
            st.caption("需要補的調味料:" + "、".join(r['missing_pantry']))
        with (contextlib.nullcontext() if flat else st.expander("用量與步驟")):
            if flat: st.divider()
            if r['pantry_subs']:
                st.markdown("**沒有的調味料怎麼辦**")
                for x in r['pantry_subs']:
                    st.markdown(f"{x['need']}:{'可替代' if x['kind'] == '替代' else '可省略'}  \n:gray[{x['text']}]")
            if r['missing_minor']:
                st.caption("副食材(可省略):" + "、".join(r['missing_minor']))
                g = [f"{m}:{GLOSS[m]}" for m in r['missing_minor'] if m in GLOSS]
                if g: st.caption("　".join(g))
            _p = int(st.session_state.get('people', 2)); _k = _p / 2
            st.markdown("**用量**" + (f"(換算成 {_p} 人份)" if _p != 2 else ""))
            st.markdown("\n".join(f"- {scale_amount_line(a_, _k)}" for a_ in row['amounts_tw']))
            if _p != 2:
                st.caption("資料沒有標示幾人份,這裡假設原食譜約 2 人份來換算,調味料不一定成正比,僅供參考。")
            st.markdown("**步驟**")
            st.markdown(render_steps(row['steps_tw']))


def stat(n, label, kind=''):
    return f'<div class="stat {kind}"><b>{n}</b><span>{label}</span></div>'


def bar(label, val, vmax, txt, kind=''):
    return (f'<div class="bar"><div>{label}</div><div class="tr"><div class="fl {kind}" style="width:{min(100, val / vmax * 100):.0f}%"></div></div>'
            f'<div class="v">{txt}</div></div>')


def render_menu(p, title, kk):
    """一份菜單:大方塊裡是幾道菜,點哪道,做法就展開在那道菜下面"""
    with st.container(border=True):
        st.markdown(f'<div class="ttl"><span>{title}</span></div>', unsafe_allow_html=True)
        st.caption(f"用到你的 {len(p['used'])} 樣食材:" + "、".join(p['used']))
        if p['buy']: st.markdown(row_chips('需另外採買', p['buy'], 'need'), unsafe_allow_html=True)
        else: st.caption("不用另外買東西")
        _need = [s_[0] for s_ in MEAL_FORMATS.get(fmt_sel, [])]
        for s_ in [d_['slot'] for d_ in p['dishes']]:
            if s_ in _need: _need.remove(s_)
        _ss = simple_soup(have, p['used'], excl) if '湯' in _need else None      # 資料庫配不出湯時,補一碗簡易湯
        skey = f"sel_{kk}_{p['dishes'][0]['idx']}"
        for i, d in enumerate(p['dishes']):
            n_b = len(d['missing']) + len(d.get('qty_short') or [])
            tag = f"　:gray[需買 {n_b} 樣]" if n_b else ("　:gray[可變通]" if (d['subs'] or d['omits']) else '')
            chosen = st.session_state.get(skey) == i
            st.button(f"{d['slot']}　**{d['name_alt'] if d['subs'] else d['name']}**{tag}", key=f"tile{'sel' if chosen else ''}_{kk}_{i}_{skey}",
                      use_container_width=True, on_click=_pick, args=(skey, i))
            if chosen:
                with st.container(border=True):
                    card(pd.Series(d), flat=True)
        if _ss:
            _open = st.session_state.get(skey) == 'soup'
            st.button(f"湯　**{_ss['name']}**　:gray[簡易湯]", key=f"tile{'sel' if _open else ''}soup_{kk}_{skey}", use_container_width=True, on_click=_pick, args=(skey, 'soup'))
            if _open:
                with st.container(border=True):
                    st.caption("用到你的食材:" + "、".join(_ss['uses']))
                    st.markdown("\n".join(f"{i}. {s_}" for i, s_ in enumerate(_ss['steps'], 1)))
                    st.caption("這不是資料庫裡的食譜,是依一般煮湯的通則組出來的基本做法,時間與水量是大約值;需要鹽,家裡的調味料請自行確認。")


def grid(items, n, render):
    """把一串東西排成 n 欄(手機上自動變一欄)"""
    for i in range(0, len(items), n):
        cols = st.columns(n)
        for col, it in zip(cols, items[i:i + n]):
            with col: render(it)


R.refresh()
SIG = data_sig()
df = load(SIG)
df = df.assign(need_app=df.apply(needs_appliances, axis=1), fried=df.apply(is_fried, axis=1),
               spicy=df.apply(is_spicy, axis=1), veggie=df.apply(is_veggie, axis=1), lowcal=df.apply(is_lowcal, axis=1))      # 每道食譜需要的特殊電器
if 'ing' not in st.session_state and st.query_params.get('have'):      # 從分享連結進來:帶入食材,直接看結果
    st.session_state['ing'] = st.query_params.get('have')
    st.session_state['step'] = 4
st.session_state.setdefault('step', 0)
st.session_state.setdefault('people', 2)
st.session_state.setdefault('diet', [])
st.session_state.setdefault('appl', list(APPLIANCES))
st.session_state.setdefault('ask', '')
st.session_state.setdefault('own_key', '')
st.session_state.setdefault('photo_txt', {})
for _k in ('ing', 'people', 'diet', 'appl', 'ask', 'own_key'):      # 換步驟時,沒畫出來的欄位不要被清掉
    if _k in st.session_state: st.session_state[_k] = st.session_state[_k]

st.markdown(f'<div class="hero">{FRIDGE_ICON}<h1><span class="hl">智慧冰箱食譜</span></h1></div><div class="hero-sub">輸入冰箱裡有的食材,找今天能煮的菜</div>', unsafe_allow_html=True)
tab_find, tab_about = st.tabs(["找食譜", "它怎麼運作"])

# ---------- 它怎麼運作 ----------
with tab_about:
    st.markdown("#### 這個系統在做什麼")
    st.markdown('<div class="aboutgrid">'
                '<div class="card2"><h4>1. 認得食材</h4>輸入或照片(Gemini 辨識)轉成標準食材名稱,台灣用語、別名、醬料都會處理。</div>'
                '<div class="card2"><h4>2. 排序與缺料變通</h4>依用到幾樣食材、缺幾樣來排序;缺料時用替代表與資料推算(人工審過)找出可換的食材,或判斷可省略,並說明味道與烹煮差異。</div>'
                '<div class="card2"><h4>3. 配成一餐</h4>依人數與幾菜幾湯(一菜一湯到五菜一湯)一起挑,讓整桌菜合起來用掉最多你有的食材、要買的最少;也能連續配好幾餐。先問幾個人吃、飲食限制、家裡有哪些廚房電器,份量依人數換算;輸入食材數量時,會檢查食譜需要的量夠不夠;也能用一句話說出今天想怎麼吃(例如「快一點、清爽」),轉成條件再推薦。</div>'
                '<div class="card2"><h4>4. 飲食限制</h4>可排除豬、牛、羊、雞鴨、海鮮,或蛋奶素;連用量文字裡的火腿腸、蠔油、高湯都會檢查。</div>'
                '</div>', unsafe_allow_html=True)
    st.markdown("#### 實驗結果")
    st.caption("24 組情境(20 組隨機、4 組自訂),看推薦前 10 道,指標與規則由我們自己設計,樣本不大,只代表初步結果。")
    st.markdown("**缺料變通有沒有用:前 10 道裡不用買東西的道數**")
    st.markdown('<div class="bars">' + bar("關鍵字比對(基準)", 2.62, 5, "2.62") + bar("現行排序", 3.79, 5, "3.79")
                + bar("加上缺料變通", 4.21, 5, "4.21", "hi") + '</div>', unsafe_allow_html=True)
    st.markdown("**逐項拆解:替代與省略要合用才有效**")
    st.markdown('<div class="bars">' + bar("完全不變通", 3.79, 5, "3.79") + bar("只加「可省略」", 3.58, 5, "3.58", "lo")
                + bar("只加「手寫替代」", 3.25, 5, "3.25", "lo") + bar("替代 + 省略", 4.17, 5, "4.17", "hi")
                + bar("再加資料推算替代", 4.21, 5, "4.21", "hi") + '</div>', unsafe_allow_html=True)
    st.markdown("**照片辨識:自己訓練的 YOLO vs 網站使用的 Gemini(44 張真實冰箱照片、26 個食材答案)**")
    st.markdown('<div class="bars">' + bar("YOLO 抓到的比例", 0.15, 1, "15%", "lo") + bar("Gemini 抓到的比例", 0.50, 1, "50%", "hi")
                + bar("YOLO 抓到的正確率", 0.06, 1, "6%", "lo") + bar("Gemini 抓到的正確率", 0.21, 1, "21%") + '</div>', unsafe_allow_html=True)
    st.markdown("#### 已知限制")
    st.markdown("- 替代表由 AI 起草、部分經人工審查;烹煮時間為一般參考,不是每道菜的實測。\n"
                "- 照片辨識會把醬料、罐頭一併列出,正確率偏低;辨識後請自己確認食材。\n"
                "- 配一餐在食材少於 3 樣時效果有限。\n"
                "- 食譜資料沒有標示幾人份,人數換算是估計(假設一道約 2 人份)。\n"
                "- 「一句話」條件由 Gemini 或關鍵字規則解析,只認得常見說法(快、清爽、不要○○、想用○○),聽不懂的會列出來;「不油炸」是用菜名與步驟的關鍵字判斷。\n"
                "- 廚房電器是依食譜文字裡的關鍵字判斷(烤箱、氣炸鍋、微波爐、壓力鍋、蒸籠、果汁機);「烤箱或氣炸鍋都可以」這類二選一的食譜,沒有的那一種也會被排除。\n"
                "- 食譜資料多來自大陸食譜,已修正部分用語,仍可能有不順之處。")

st.divider()
st.caption(f"食譜資料來源:HowToCook(Unlicense,公有領域)。食材辨識使用 Google Gemini。本網站為專題作品。　資料版本 {SIG}・共 {len(df)} 道")



def go(n): st.session_state['step'] = n


def _have_now():
    t = (st.session_state.get('ing', '') + ' ' + ' '.join(st.session_state.get('photo_txt', {}).values())).strip()
    return normalize(parse_have_qty(t)[0])


def _next0():
    if _have_now(): go(1)
    else: st.session_state['warn0'] = True


def _clear_photos(): st.session_state['photo_txt'] = {}


def qhead(title, sub=''):
    st.markdown(f'<div class="qtitle">{title}</div>' + (f'<div class="qsub">{sub}</div>' if sub else ''), unsafe_allow_html=True)


def nav(step, nxt_label='下一步', nxt_cb=None, skip=True):
    if nxt_cb: st.button(nxt_label, key=f'next{step}', type='primary', on_click=nxt_cb, use_container_width=True)
    else: st.button(nxt_label, key=f'next{step}', type='primary', on_click=go, args=(step + 1,), use_container_width=True)
    with st.container(horizontal=True):
        if step > 0: st.button('← 上一步', key=f'prev{step}', type='tertiary', on_click=go, args=(step - 1,))
        if skip: st.button('略過,直接看結果', key=f'skip{step}', type='tertiary', on_click=go, args=(4,))


with tab_find:
    step = st.session_state['step']
    photo_txt = st.session_state['photo_txt']
    own_key = st.session_state.get('own_key', '')
    if step < 4:
        st.markdown('<div class="dots">' + ''.join(f'<i class="{"on" if i <= step else ""}"></i>' for i in range(4)) + '</div>', unsafe_allow_html=True)

    # ---------- 步驟 1:冰箱裡有什麼 ----------
    if step == 0:
        qhead('冰箱裡有什麼?', '用空格分開,數量可以不寫(例如:青椒 1個 豬肉 300g)')
        st.text_input("食材", key='ing', label_visibility='collapsed', placeholder="例如:雞蛋 番茄 洋蔥")
        with st.expander("用照片辨識食材"):
            st.text_input("使用自己的 Gemini 金鑰(選填,填了就不受次數限制)", type="password", key='own_key')
            own_key = st.session_state.get('own_key', '')
            photo = st.file_uploader("上傳冰箱或食材照片", type=["jpg", "jpeg", "png", "jfif"])
            if photo:
                b = photo.getvalue()
                h = hashlib.md5(b).hexdigest()
                if h not in photo_txt:
                    if not own_key and len(photo_txt) >= MAX_FREE_PHOTOS:
                        st.warning(f"本次使用的免費照片辨識次數已用完(上限 {MAX_FREE_PHOTOS} 張)。可以改用文字輸入,或填入自己的 Gemini 金鑰。")
                    else:
                        mt = "image/png" if (photo.name or "").lower().endswith(".png") else "image/jpeg"
                        try: photo_txt[h] = identify(b, mt, _key=own_key or None)
                        except Exception as e: st.error(f"圖片辨識失敗:{e}")
            if photo_txt:
                st.button("清除照片辨識的結果", key='clr_photo', type='tertiary', on_click=_clear_photos)
        _hv = _have_now()
        if _hv:
            _tq = parse_have_qty((st.session_state.get('ing', '') + ' ' + ' '.join(photo_txt.values())).strip())[1]
            st.markdown(row_chips('已辨識', [f"{h_} × {fmt_qty(_tq[R.SAME.get(h_, h_)])}" if _tq.get(R.SAME.get(h_, h_)) else h_ for h_ in _hv], 'have'), unsafe_allow_html=True)
        else:
            if st.session_state.pop('warn0', False): st.warning("先輸入至少一樣食材,或點下面的範例。")
            for col, (label, val) in zip(st.columns(len(EXAMPLES)), EXAMPLES):
                col.button(label, key=f'ex_{label}', on_click=_fill, args=(val,), use_container_width=True)
        nav(0, '下一步', nxt_cb=_next0, skip=False)
        st.stop()

    # ---------- 步驟 2:幾個人吃 ----------
    if step == 1:
        qhead('幾個人吃?', '份量會依人數換算,配一餐也會依人數建議幾菜幾湯')
        st.number_input("人數", 1, 12, key='people', label_visibility='collapsed')
        qhead('今天想怎麼吃?(選填)', '例如:今天很累,想吃快一點、清爽、不要香菜')
        st.text_input("今天想怎麼吃", key='ask', label_visibility='collapsed', placeholder="用一句話說就好,不想說就留白")
        nav(1)
        st.stop()

    # ---------- 步驟 3:飲食限制 ----------
    if step == 2:
        qhead('有不能吃的嗎?', '沒有就直接按下一步')
        st.pills("飲食限制", list(DIET), selection_mode='multi', key='diet', label_visibility='collapsed')
        nav(2)
        st.stop()

    # ---------- 步驟 4:廚房電器 ----------
    if step == 3:
        qhead('家裡有哪些廚房電器?', '沒有的請取消選取;瓦斯爐、平底鍋、炒鍋視為每個家都有')
        st.pills("廚房電器", list(APPLIANCES), selection_mode='multi', key='appl', label_visibility='collapsed')
        nav(3, '看食譜', skip=False)
        st.stop()

    # ---------- 結果頁:先算出食材與條件 ----------
    _t = (st.session_state.get('ing', '') + ' ' + ' '.join(photo_txt.values())).strip()
    clean_text, qty = parse_have_qty(_t)
    have = normalize(clean_text)
    if not have:
        go(0); st.rerun()
    st.query_params['have'] = ' '.join(h + (' ' + fmt_qty(qty[R.SAME.get(h, h)]).replace(' 個', '個').replace(' g', 'g').replace('、', ' ') if qty.get(R.SAME.get(h, h)) else '') for h in have)      # 網址跟著更新,複製網址列就能分享這組食材

    people = int(st.session_state.get('people', 2))
    diet = list(st.session_state.get('diet') or [])
    app_have = list(st.session_state.get('appl') or [])
    ask_text = st.session_state.get('ask', '')
    ask = dict(quick=False, light=False, mild=False, veg=False, lowcal=False, must_use=[], exclude=[], ignored=[], source='', error=None)
    if ask_text.strip():
        _sig = (ask_text.strip(), tuple(have))
        if st.session_state.get('ask_sig') != _sig:
            _n = st.session_state.get('ask_n', 0)
            _free_ok = bool(own_key) or _n < MAX_FREE_ASK
            st.session_state['ask_res'] = parse_request(ask_text, have, api_key=own_key or None, use_ai=_free_ok)
            st.session_state['ask_sig'] = _sig
            if st.session_state['ask_res']['source'].startswith('AI') and not own_key: st.session_state['ask_n'] = _n + 1
        ask = st.session_state['ask_res']

    # 條件摘要:一眼看到現在的設定,想改就回上一頁
    _q = lambda h: f"{h} × {fmt_qty(qty[R.SAME.get(h, h)])}" if qty.get(R.SAME.get(h, h)) else h
    _bits = (['快速簡單'] if ask['quick'] else []) + (['不油炸'] if ask['light'] or ask['lowcal'] else []) \
        + (['不辣'] if ask['mild'] else []) + (['多蔬菜'] if ask['veg'] else []) + (['低熱量'] if ask['lowcal'] else []) \
        + [f'一定用{x}' for x in ask['must_use']] + [f'不要{x}' for x in ask['exclude']]
    with st.container(border=True):
        st.markdown(row_chips('冰箱', [_q(h) for h in have], 'have'), unsafe_allow_html=True)
        _meta = [f'{people} 人', ('、'.join(diet) if diet else '沒有飲食限制'),
                 ('家電:全部' if len(app_have) == len(APPLIANCES) else ('家電:' + ('、'.join(app_have) if app_have else '只有瓦斯爐'))) ] + _bits
        st.markdown('<div class="chips">' + ''.join(f'<span class="chip meta">{m}</span>' for m in _meta) + '</div>', unsafe_allow_html=True)
        if ask_text.strip() and (ask['ignored'] or not _bits):
            st.caption(('沒有套用:' + '、'.join(ask['ignored']) + '。' if ask['ignored'] else '沒有抓到可用的條件。')
                       + (f"(AI 暫時不能用,已改用規則)" if ask.get('error') else ''))
        with st.container(horizontal=True):
            st.button('改食材', key='edit0', type='tertiary', on_click=go, args=(0,))
            st.button('改人數與限制', key='edit1', type='tertiary', on_click=go, args=(1,))

    excl = sorted({x for d_ in diet for x in DIET[d_]} | set(ask['exclude']))
    dfx = diet_filter(df, diet)
    dfx = dfx[dfx['need_app'].map(lambda s_: set(s_) <= set(app_have))]
    if ask['quick']: dfx = dfx[pd.to_numeric(dfx['difficulty'], errors='coerce') <= 2]
    if ask['light'] or ask['lowcal']: dfx = dfx[~dfx['fried']]
    if ask['mild']: dfx = dfx[~dfx['spicy']]
    if ask['veg']: dfx = dfx[dfx['veggie']]
    if ask['lowcal']: dfx = dfx[dfx['lowcal']]
    _h2 = [h for h in have if h not in ask['exclude']]
    have = _h2 or have                       # 不要的食材不算「你想用掉的」

    mode = st.segmented_control("看法", ['單道菜', '配一餐', '連續配餐'], default='單道菜', selection_mode='single',
                                label_visibility='collapsed', key='mode') or '單道菜'

    with st.expander("進階篩選"):
        _lab = lambda t: st.markdown(f'<div class="flabel">{t}</div>', unsafe_allow_html=True)
        _lab("最多可以另外買幾樣食材(0 樣 = 只看現有食材就能做的)")
        miss_n = st.segmented_control("最多買幾樣", [0, 1, 2, 3, 4], default=2, selection_mode='single', key='miss_n',
                                      format_func=lambda n: '不用買' if n == 0 else f"{n} 樣", label_visibility='collapsed',
                                      help="只算主食材;可替代、可省略的不算。選「不用買」就只推薦現有食材就能做的菜")
        miss_n = 2 if miss_n is None else miss_n
        only_ready = (miss_n == 0)
        strict = st.toggle("只推薦調味料我都有的", value=False)
        _lab("排序")
        _sorts = ['推薦(預設)', '最容易上手(難度低)'] if only_ready else ['推薦(預設)', '最少需要採買', '最容易上手(難度低)']
        sort_by = st.segmented_control("排序", _sorts, default='推薦(預設)', selection_mode='single', key='sort_by',
                                       format_func=lambda s_: {'推薦(預設)': '推薦', '最少需要採買': '少買東西', '最容易上手(難度低)': '最簡單'}[s_],
                                       label_visibility='collapsed') or '推薦(預設)'
        _lab("料理類型(不選 = 全部)")
        cat_keys = st.pills("料理類型", list(CAT_NAME), selection_mode='multi', format_func=lambda k: CAT_NAME[k], key='cats', label_visibility='collapsed') or []
        _lab("想先用掉哪些食材(選填)")
        must = st.pills("想先用掉", have, selection_mode='multi', key='must_pills', label_visibility='collapsed',
                        default=[x for x in ask['must_use'] if x in have]) or []
        with st.popover("家裡的調味料", help="沒勾選的會標示為缺料", use_container_width=True):
            pantry = st.multiselect("家裡有的調味料(沒勾選的會標示為缺料)", R.PANTRY_ALL, default=DEFAULT_PANTRY)
        top_n = 20
        use_sub = True
        if st.query_params.get("demo") == "1":      # 展示用:網址後面加 ?demo=1 才會出現,可以關掉替代功能做對比
            use_sub = st.checkbox("【展示用】開啟缺料變通", value=True)

    # ---------- 今天怎麼吃(配餐用):幾個人、幾菜幾湯 ----------
    fmt_sel, scale = '二菜一湯', people / 2
    if have and mode in ('配一餐', '連續配餐'):
        opt = st.segmented_control("菜單形式", ['依人數建議'] + list(MEAL_FORMATS), default='依人數建議', selection_mode='single', key='fmt')
        fmt_sel = suggest_format(people) if opt in (None, '依人數建議') else opt
    _mkw = dict(exclude=excl, pantry=pantry, use_sub=use_sub, max_missing=0 if only_ready else miss_n, strict_pantry=strict, must_use=must,
                fmt=fmt_sel, qty=qty, scale=scale)
    if have and mode == '配一餐':
        plans = plan_meal(dfx, have, **_mkw)
        if not plans:
            st.markdown(f'<div class="empty">{NOTFOUND_ART}<p>湊不出一餐<br>試著多輸入幾樣食材,或放寬篩選設定(例如取消「只顯示現有食材可完成的」、提高可採買的樣數)</p></div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="note">點一道菜看做法;三套菜單的主菜不重複。</div>', unsafe_allow_html=True)
            grid(list(enumerate(plans, 1)), 3, lambda kp: render_menu(kp[1], f"菜單 {kp[0]}", kp[0]))
    elif have and mode == '連續配餐':
        n_meals = st.slider("要配幾餐", 2, 5, 3)
        wk = plan_week(dfx, have, n_meals=n_meals, **_mkw)
        if not wk['meals']:
            st.markdown(f'<div class="empty">{NOTFOUND_ART}<p>湊不出菜單<br>試著多輸入幾樣食材,或放寬篩選設定</p></div>', unsafe_allow_html=True)
        else:
            with st.container(border=True):
                st.markdown('<div class="ttl"><span>採買清單</span></div>', unsafe_allow_html=True)
                if wk['shopping']:
                    for name, ms in wk['shopping'].items():
                        st.markdown(f"- **{name}**(第 {'、'.join(map(str, ms))} 餐用)")
                    st.caption("右上角的複製鈕可以把清單貼到 LINE:")
                    st.code("\n".join(f"□ {n}(第 {'、'.join(map(str, ms))} 餐)" for n, ms in wk['shopping'].items()), language=None)
                else:
                    st.markdown("這幾餐都不用另外買東西")
                if wk['left']:
                    st.caption("沒用到的食材:" + "、".join(wk['left']))
                if len(wk['meals']) < n_meals:
                    st.caption(f"你的食材只夠排 {len(wk['meals'])} 餐")
            grid(list(enumerate(wk['meals'], 1)), 2, lambda kp: render_menu(kp[1], f"第 {kp[0]} 餐", f"w{kp[0]}"))
        st.markdown('<div class="note">每一餐用掉的食材就從清單扣掉,下一餐用剩下的接著配;一餐不會把食材一次用光。這裡假設每樣食材你只有一份(輸入過數量的食材,只檢查單道菜夠不夠,不會跨餐扣除)。</div>', unsafe_allow_html=True)
    elif not have:
        st.markdown(f'<div class="empty">{EMPTY_ART}<p>先輸入食材,或點一下範例</p></div>', unsafe_allow_html=True)
        for col, (label, val) in zip(st.columns(len(EXAMPLES)), EXAMPLES):
            col.button(label, on_click=_fill, args=(val,), use_container_width=True)
        st.markdown('<div class="steps">'
                    '<div class="step"><i>1</i><b>輸入食材</b><span>打字,或上傳冰箱照片讓系統辨識。</span></div>'
                    '<div class="step"><i>2</i><b>缺料也有辦法</b><span>少一樣時,告訴你可以換成什麼、哪些可以省略,以及味道會差在哪。</span></div>'
                    '<div class="step"><i>3</i><b>配成一餐</b><span>主菜、蔬菜、湯一次配好,還能連續排好幾餐並列出採買清單。</span></div>'
                    '</div>', unsafe_allow_html=True)
    else:
        res = recommend(dfx, have, max_missing=miss_n, top_n=200 if (only_ready or sort_by != '推薦(預設)') else top_n, pantry=pantry, strict_pantry=strict,
                        must_use=must, categories=cat_keys or None, use_sub=use_sub, exclude=excl, qty=qty, scale=people / 2)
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
            st.markdown('<div class="stats">' + stat(res.attrs.get('total', len(res)), '道符合條件') + stat(n_ok - n_sub, '食材齊全', 'good')
                        + stat(n_sub, '變通後可完成', 'good') + stat(len(res) - n_ok, '需要採買', 'warn') + '</div>', unsafe_allow_html=True)
            st.caption(f"顯示前 {len(res)} 道。")
            grid([r for _, r in res.iterrows()], 2, card)

