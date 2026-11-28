import hashlib, re
import pandas as pd, streamlit as st
import recommend as R
from recommend import GLOSS, normalize, recommend, identify_ingredients, DEFAULT_PANTRY

MAX_FREE_PHOTOS = 5      # 每位訪客(每次開啟網頁)最多可用網站金鑰辨識幾張照片

CAT_NAME = {'meat_dish': '肉類', 'vegetable_dish': '蔬菜', 'staple': '主食', 'aquatic': '水產',
            'breakfast': '早餐', 'soup': '湯品', 'drink': '飲品', 'dessert': '甜點',
            'semi-finished': '半成品', 'condiment': '醬料'}
EXAMPLES = [('雞蛋 + 番茄', '雞蛋 番茄'), ('雞肉 + 洋蔥 + 馬鈴薯', '雞肉 洋蔥 馬鈴薯'), ('豬肉 + 青椒', '豬肉 青椒')]

st.set_page_config(page_title="智慧冰箱食譜", page_icon="🧊")

ACCENT = "#2f7d6b"
INK = "#3b2f2f"


def _face(cx, cy, mood="happy", k=1.0):
    """可愛的小臉:兩個眼睛、嘴巴、腮紅"""
    mouth = (f'<path d="M{cx-4*k} {cy+3*k}q{4*k} {4*k} {8*k} 0" />' if mood == "happy"
             else f'<path d="M{cx-4*k} {cy+6*k}q{4*k} -{4*k} {8*k} 0" />')
    return (f'<g stroke="{INK}" stroke-width="{1.8*k}" stroke-linecap="round" fill="none">{mouth}</g>'
            f'<circle cx="{cx-6*k}" cy="{cy-2*k}" r="{1.9*k}" fill="{INK}"/><circle cx="{cx+6*k}" cy="{cy-2*k}" r="{1.9*k}" fill="{INK}"/>'
            f'<circle cx="{cx-10*k}" cy="{cy+3*k}" r="{2.4*k}" fill="#ff8fa3" opacity=".55"/><circle cx="{cx+10*k}" cy="{cy+3*k}" r="{2.4*k}" fill="#ff8fa3" opacity=".55"/>')


def _svg(inner, w=64, h=64, vb="0 0 64 64", cls=""):
    return f'<svg class="{cls}" width="{w}" height="{h}" viewBox="{vb}" xmlns="http://www.w3.org/2000/svg">{inner}</svg>'


EGG = _svg(f'<ellipse cx="32" cy="36" rx="18" ry="22" fill="#fff6df" stroke="#e9c98c" stroke-width="2"/>' + _face(32, 36))
TOMATO = _svg('<circle cx="32" cy="37" r="21" fill="#ef5b4c"/><path d="M32 17l-7-5 2 7-8 1 8 4zM32 17l7-5-2 7 8 1-8 4z" fill="#4fae5a"/>'
              '<ellipse cx="24" cy="28" rx="4" ry="2.4" fill="#fff" opacity=".35" transform="rotate(-30 24 28)"/>' + _face(32, 40))
CARROT = _svg('<path d="M21 20c4-5 18-5 22 0L35 57c-1 3-5 3-6 0z" fill="#f59a23"/><path d="M26 17c-3-6 0-10 3-11 1 4 1 7 0 11zM32 16c-1-7 3-11 5-12 1 5 0 8-2 12zM38 17c1-5 5-8 8-8-1 4-3 7-6 9z" fill="#4fae5a"/>'
              '<path d="M27 33h5M33 42h4" stroke="#d4790a" stroke-width="1.6" stroke-linecap="round"/>' + _face(32, 29, k=0.8))
BROCCOLI = _svg('<path d="M26 34h12l2 21a3 3 0 0 1-3 3H27a3 3 0 0 1-3-3z" fill="#b6dd7a"/><circle cx="21" cy="27" r="10" fill="#4fae5a"/><circle cx="32" cy="20" r="12" fill="#5cbd66"/><circle cx="43" cy="27" r="10" fill="#4fae5a"/><circle cx="32" cy="31" r="9" fill="#5cbd66"/>' + _face(32, 46, k=0.75))
FISH = _svg('<path d="M10 32c7-12 24-14 34-4l10-8v24l-10-8c-10 10-27 8-34-4z" fill="#6ec1e4"/><path d="M44 28l10-8v24l-10-8z" fill="#4aa6cf"/><path d="M22 24c4 4 4 12 0 16" fill="none" stroke="#4aa6cf" stroke-width="2" stroke-linecap="round"/><circle cx="17" cy="30" r="2.2" fill="#3b2f2f"/><path d="M12 35q3 3 6 0" stroke="#3b2f2f" stroke-width="1.7" fill="none" stroke-linecap="round"/><circle cx="21" cy="35" r="2.3" fill="#ff8fa3" opacity=".6"/>')
FRIDGE_ICON = _svg('<rect x="13" y="4" width="38" height="56" rx="11" fill="#8fe0cc" stroke="#2f7d6b" stroke-width="2.4"/><path d="M13 28h38" stroke="#2f7d6b" stroke-width="2.4"/><rect x="42" y="14" width="3.4" height="8" rx="1.7" fill="#2f7d6b"/><rect x="42" y="34" width="3.4" height="12" rx="1.7" fill="#2f7d6b"/>' + _face(28, 16, k=0.8)
                   + '<circle cx="26" cy="44" r="5" fill="#ef5b4c"/><path d="M26 39l2-3" stroke="#2f7d6b" stroke-width="1.6" stroke-linecap="round"/>', 52, 52, cls="bob")
EMPTY_ART = '<div class="parade">' + "".join(f'<div class="bobwrap" style="animation-delay:{i*0.35}s">{x}</div>' for i, x in enumerate([EGG, TOMATO, CARROT, BROCCOLI, FISH])) + '</div>'
NOTFOUND_ART = '<div class="parade">' + _svg('<circle cx="32" cy="37" r="21" fill="#ef5b4c"/><path d="M32 17l-7-5 2 7-8 1 8 4zM32 17l7-5-2 7 8 1-8 4z" fill="#4fae5a"/>' + _face(32, 41, mood="sad") + '<path d="M50 14c0-4 6-4 6 0 0 3-4 3-4 7" stroke="#f59a23" stroke-width="2.6" fill="none" stroke-linecap="round"/><circle cx="52" cy="27" r="1.8" fill="#f59a23"/>', 90, 90) + '</div>'

CAT_STYLE = {   # 料理類型:(圖示線條, 顏色)
    'meat_dish': ('<path d="M5 14c0-5 4-9 9-9 3 0 5 2 5 5 0 5-4 9-9 9-3 0-5-2-5-5z"/><circle cx="12.5" cy="11.5" r="2.2"/>', "#e5484d"),
    'vegetable_dish': ('<path d="M5 19C5 10 10 5 19 5c0 9-5 14-13 14"/><path d="M5 19l8-8"/>', "#3aa76d"),
    'staple': ('<path d="M4 12h16a8 8 0 0 1-16 0z"/><path d="M14 9l6-6M17 10l5-5"/>', "#e0a100"),
    'aquatic': ('<path d="M3 12c3-5 9-6 13-2l5-3v10l-5-3c-4 4-10 3-13-2z"/><circle cx="8.5" cy="11" r=".8" fill="currentColor"/>', "#2f9bd1"),
    'breakfast': ('<path d="M5 11c0-3 3-5 7-5s7 2 7 5v1h-1v7H6v-7H5z"/>', "#f08a1c"),
    'soup': ('<path d="M4 11h16a8 8 0 0 1-16 0z"/><path d="M8 7c0-1.5 1.5-1.5 1.5-3M12 7c0-1.5 1.5-1.5 1.5-3M16 7c0-1.5 1.5-1.5 1.5-3"/>', "#e86a33"),
    'drink': ('<path d="M6 8h12l-1.5 12h-9z"/><path d="M13 8l2-5"/><path d="M7 13h10"/>', "#17a2b8"),
    'dessert': ('<path d="M6 12h12l-2 8H8z"/><path d="M7 12c0-4 2-6 5-6s5 2 5 6"/>', "#d6558f"),
    'semi-finished': ('<rect x="4" y="7" width="16" height="12" rx="2"/><path d="M4 11h16M10 7v4"/>', "#6b7bd6"),
    'condiment': ('<path d="M10 3h4v4l2 3v10a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1V10l2-3z"/><path d="M8 14h8"/>', "#a8693a"),
}
def cat_icon(cat):
    if cat not in CAT_STYLE: return ''
    p, c = CAT_STYLE[cat]
    return (f'<span class="ci" style="background:{c}29"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="{c}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{p}</svg></span>')


st.markdown(f"""<style>
.block-container {{ padding-top: 4rem; max-width: 760px; }}
footer {{ visibility: hidden; }}
@media (prefers-color-scheme: light) {{ .stApp {{ background: linear-gradient(180deg, #fff4e2 0px, #ffffff 340px); }} }}
.hero {{ display:flex; align-items:center; gap:14px; margin-bottom:.2rem; }}
.hero h1 a, .hero [data-testid="stHeaderActionElements"] {{ display:none !important; }}
.hero h1 {{ margin:0; padding:0 !important; font-size:2.1rem; letter-spacing:.03em; font-weight:800; }}
.hero h1 .hl {{ background: linear-gradient(transparent 60%, rgba(255,200,61,.65) 60%); padding:0 .15em; }}
.hero-sub {{ opacity:.7; margin:.1rem 0 1.2rem 66px; font-size:.95rem; }}
.parade {{ display:flex; justify-content:center; align-items:flex-end; gap:6px; flex-wrap:wrap; }}
.bob, .bobwrap {{ animation: bob 2.6s ease-in-out infinite; }}
@keyframes bob {{ 0%,100% {{ transform: translateY(0); }} 50% {{ transform: translateY(-7px); }} }}
@media (prefers-reduced-motion: reduce) {{ .bob, .bobwrap {{ animation: none; }} }}
.empty {{ text-align:center; padding:1.4rem 0 .8rem; }}
.empty p {{ margin:.8rem 0 0; opacity:.75; font-size:1.02rem; }}
.pill {{ display:inline-block; padding:.14rem .75rem; border-radius:999px; font-size:.86rem; font-weight:700; letter-spacing:.02em; }}
.pill.ok {{ background:rgba(58,167,109,.2); color:#278a58; }}
.pill.sub {{ background:rgba(245,154,35,.22); color:#b86e00; }}
.pill.buy {{ background:rgba(239,91,76,.18); color:#d6402f; }}
.ttl {{ display:flex; align-items:center; gap:10px; font-size:1.3rem; font-weight:800; margin:.1rem 0 .15rem; line-height:1.3; }}
.ci {{ width:34px; height:34px; border-radius:50%; display:inline-flex; align-items:center; justify-content:center; flex:none; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius:16px; }}
.stButton > button {{ border-radius:999px; border:1.5px solid rgba(239,91,76,.4); background:rgba(239,91,76,.08); font-weight:600; transition: transform .12s; }}
.stButton > button:hover {{ transform: translateY(-2px); border-color:#ef5b4c; color:#ef5b4c; }}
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
    must = st.multiselect("一定要用到的食材(選填)", have) if have else []
    pantry = st.multiselect("家裡有的調味料(沒勾選的會標示為缺料)", R.PANTRY_ALL, default=DEFAULT_PANTRY)
    strict = st.checkbox("只推薦「調味料我都有」的食譜", value=False)
    only_ready = st.checkbox("只顯示現有食材可完成的", value=False, help="包含食材都齊全的,以及用替代或省略就能煮的菜")
    sort_by = st.selectbox("排序方式", ['推薦(預設)', '最容易上手(難度低)'] if only_ready else ['推薦(預設)', '最少需要採買', '最容易上手(難度低)'])
    use_sub = True
    if st.query_params.get("demo") == "1":      # 展示用:網址後面加 ?demo=1 才會出現,可以關掉替代功能做對比
        use_sub = st.checkbox("【展示用】開啟缺料變通", value=True)
    st.caption("排序:越能用到你輸入的食材、缺料越少越前面,並讓相似的食譜分散開。")

# ---------- 結果 ----------
if not have:
    st.markdown(f'<div class="empty">{EMPTY_ART}<p>先輸入食材,或點一下範例</p></div>', unsafe_allow_html=True)
    for col, (label, val) in zip(st.columns(len(EXAMPLES)), EXAMPLES):
        col.button(label, on_click=_fill, args=(val,), use_container_width=True)
else:
    res = recommend(df, have, max_missing=miss_n, top_n=200 if (only_ready or sort_by != '推薦(預設)') else top_n, pantry=pantry, strict_pantry=strict,
                    must_use=must, categories=cat_keys or None, use_sub=use_sub)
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
        row = df.loc[r['idx']]
        d = int(r['difficulty']) if pd.notna(r['difficulty']) else 0
        meta = [CAT_NAME.get(r['category'], ''), '難度 ' + '★' * d + '☆' * (5 - d),
                f"{int(r['kcal'])} 大卡" if pd.notna(r['kcal']) else '']
        with st.container(border=True):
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
            if r['missing_pantry']:
                st.caption("需要補的調味料:" + "、".join(r['missing_pantry']))
            with st.expander("查看用量與步驟"):
                st.markdown("**用量**")
                st.markdown("\n".join(f"- {a}" for a in row['amounts_tw']))
                st.markdown("**步驟**")
                st.markdown(render_steps(row['steps_tw']))

st.divider()
st.caption(f"食譜資料來源:HowToCook(Unlicense,公有領域)。食材辨識使用 Google Gemini。本網站為專題作品。　資料版本 {SIG}・共 {len(df)} 道")
