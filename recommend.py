import json, os, re, unicodedata
import pandas as pd
from opencc import OpenCC
t2s = OpenCC('t2s')

_TERMS = {}
_STATE = {'stamp': None}
_A, ALIAS, ALIAS_SORTED, OTHER, PANTRY_ALL = {}, {}, [], [], []
SAUCE_S = []
SUBS, OMIT, GLOSS, MEAT, PSUBS = {}, {}, {}, {}, {}
LEVEL_W = {'高': 0.8, '中': 0.6, '低': 0.4}   # 替代食材的相似度權重(完全吻合 = 1)


def _meat_note(need, alt):
    if need not in MEAT or alt not in MEAT: return None
    (tn, sn, fn), (ta, sa, fa) = MEAT[need], MEAT[alt]
    if abs(ta - tn) < 10: t = f"烹煮時間差不多({alt}{sa})"
    elif ta < tn: t = f"烹煮時間要縮短:{alt}{sa},原本的{need}{sn}"
    else: t = f"烹煮時間要拉長:{alt}{sa},原本的{need}{sn}"
    if fa == '鹹': m = f"{alt}本身已偏鹹,鹽和醬油先減半,最後再補"
    elif fn == '鹹': m = f"{alt}沒有{need}的鹹味,鹽或醬油要多加一點,邊嚐邊加"
    elif fa == '羶': m = "先汆燙去腥,並多加薑片和料酒"
    else: m = "調味不用大改,起鍋前嚐一下再補鹽"
    return t + ";" + m + "(以燉煮為準,快炒則把肉切薄)"


def refresh():
    """資料檔(aliases.json、recipes_clean.json)內容有更新,就自動重新讀取,不用重啟網站"""
    global _A, ALIAS, ALIAS_SORTED, OTHER, PANTRY_ALL
    stamp = tuple(os.stat(f).st_mtime_ns if os.path.exists(f) else 0 for f in ('aliases.json', 'recipes_clean.json', 'substitutes.json'))
    if stamp == _STATE['stamp']: return
    _A = json.load(open('aliases.json', encoding='utf8'))
    ALIAS = {a: n for n, als in _A['CANON'].items() for a in als}
    for n in _A['CANON']:                  # 使用者直接打標準名稱(例如 青花菜、白飯、優格、柳橙)也要認得
        ALIAS.setdefault(t2s.convert(n).lower(), n)
    ALIAS_SORTED = sorted(ALIAS, key=len, reverse=True)
    try:   # 字典以外的「其他食材」名稱,讓使用者也能輸入(例如 玉竹、石斛)
        _R = json.load(open('recipes_clean.json', encoding='utf8'))
        OTHER = sorted({o for x in _R for o in x.get('ing_other', []) if len(o) >= 2}, key=len, reverse=True)
    except Exception:
        OTHER = []
    global SUBS
    try:
        raw = json.load(open('substitutes.json', encoding='utf8'))
        SUBS = {k: [tuple(x) for x in v] for k, v in raw.items() if not k.startswith('_')}
        OMIT.clear(); OMIT.update(raw.get('_omit', {})); GLOSS.clear(); GLOSS.update(raw.get('_gloss', {})); MEAT.clear(); MEAT.update(raw.get('_meat', {})); PSUBS.clear(); PSUBS.update(raw.get('_pantry', {}))
        for lv, note, members in raw.get('_groups', []):     # 同類食材互相可替代(個別寫的優先)
            for a in members:
                have_alt = {x[0] for x in SUBS.get(a, [])}
                SUBS.setdefault(a, []).extend((b, lv, note) for b in members if b != a and b not in have_alt)
        for a, b, lv in raw.get('_learned', []):     # 由食譜資料推算、經人工確認的替代(優先順序最低)
            if b not in {x[0] for x in SUBS.get(a, [])}:
                SUBS.setdefault(a, []).append((b, lv, '由食譜資料推算(經人工確認),口味可能略有不同'))
        for a, b in raw.get('_block', []):    # 人工審核後禁止的替代(例如燉煮的白菜不換空心菜)
            SUBS[a] = [x for x in SUBS.get(a, []) if x[0] != b]
        for k, lst in SUBS.items():            # 肉類互換:寫出具體的時間與調味方向
            SUBS[k] = [(a, lv, _meat_note(k, a) or nt) for a, lv, nt in lst]
    except Exception: SUBS = {}
    global SAUCE_S
    SAUCE_S = sorted({t2s.convert(x).lower() for x in _A.get('SAUCE', [])}, key=len, reverse=True)
    PANTRY_ALL = list(_A['PANTRY'])        # 調味料清單(給網頁勾選用)
    _TERMS.clear()
    _STATE['stamp'] = stamp


refresh()
DEFAULT_PANTRY = ['鹽', '糖', '醬油', '食用油', '水', '米酒', '醋', '胡椒', '太白粉', '蔥', '薑', '蒜']


def normalize(text):
    refresh()
    orig = unicodedata.normalize('NFKC', text)
    text = t2s.convert(orig).lower()
    found = [o for o in OTHER if o in orig]
    found = [f for f in found if not any(f != g and f in g for g in found)]     # 例如同時比對到「百香果」和「香果」,只留較長的
    # 單獨打「奶油」:固態奶油與鮮奶油都算
    bare = r'(?<![鲜淡重])奶油(?!乳酪|奶酪|芝士)'
    if re.search(bare, text):
        found += ['奶油', '鮮奶油']
        text = re.sub(bare, '、', text)
    for sa in SAUCE_S:                      # 醬料、酒、醋這類調味品(蠔油、番茄醬、米酒…)不要當成食材(蠔、番茄、米)
        text = text.replace(sa, '、')
    for a in ALIAS_SORTED:
        if a in text:
            found.append(ALIAS[a]); text = text.replace(a, '、')
    return sorted(set(found))


# 使用者可以選擇「不想看到」的食譜類型(用食材關鍵字比對菜名與食材,關鍵字為簡體)
HIDE_TAGS = {
    '特殊肉類(兔、牛蛙、田螺、乳鴿、鱔魚、海參)': ['兔', '牛蛙', '田鸡', '田螺', '鸽', '鳝', '海参'],
    '內臟、血類、雞爪、豬蹄': ['猪肝', '猪腰', '肥肠', '大肠', '猪肚', '毛肚', '脑花', '鸭血', '猪血',
                         '鸡肝', '鸡胗', '鸡爪', '凤爪', '猪蹄', '猪皮'],
}
def _is_hidden(r, hide):
    text = str(r.get('name', '')) + ' ' + ' '.join(r.get('ingredients', []))
    return any(k in text for t in (hide or []) for k in HIDE_TAGS.get(t, []))


# 比對時視為同一類的食材(使用者輸入「雞肉」,雞腿、雞翅的食譜也要找得到)
SAME = {'雞胸肉': '雞肉', '雞腿': '雞肉', '雞翅': '雞肉', '五花肉': '豬肉', '奶油': '鮮奶油'}
def _c(names): return {SAME.get(x, x) for x in names}


def _title_terms(c):
    """某個食材在菜名裡可能的寫法(含同類別名,例如 雞肉 -> 雞、雞腿、雞翅)"""
    if c not in _TERMS:
        names = {c} | {k for k, v in SAME.items() if v == c}
        _TERMS[c] = set(names).union(*[set(_A['CANON'].get(n, [])) for n in names])
    return _TERMS[c]


# 菜名裡常見的寫法(繁體),用來把「被換掉的食材」整個詞換成替代品,避免只換一個字(例如 鯉魚 變成 鯉蝦)
TITLE_LEX = {
    '魚': ['鱸魚', '鯉魚', '鮭魚', '鰹魚', '鯽魚', '鱈魚', '鯖魚', '鮪魚', '鯛魚', '草魚', '黑魚', '魚片'],
    '雞肉': ['雞腿', '雞翅', '雞胸', '雞丁', '雞塊', '雞排', '炸雞', '雞湯', '辣子雞', '滑雞'],
    '豬肉': ['五花肉', '瘦肉', '肉絲', '肉片', '肉末', '絞肉'],
    '排骨': ['小排', '肋排'],
    '牛肉': ['牛腩', '牛排', '牛腱', '牛柳'],
    '羊肉': ['羊腩', '羊排'],
    '菇類': ['菌菇', '蘑菇', '野菇', '香菇'],
    '蝦': ['蝦仁', '大蝦'],
}

KEEP_SUFFIX = {'炸雞', '雞湯', '辣子雞', '滑雞', '雞丁', '雞塊', '雞排'}     # 只換掉「雞」,保留炸/湯/丁等


def _rename(name, subs):
    """依替代結果改菜名:只有菜名裡真的寫著被換掉的食材,才把整個詞換成替代品;
    菜名沒寫就維持原名(換了什麼,卡片上會寫),不再加「X版」。"""
    for s_ in subs:
        need, alt = s_['need'], s_['alt']
        if alt in name: continue
        terms = sorted({need, *TITLE_LEX.get(need, [])}, key=len, reverse=True)
        pat = '(?:' + '|'.join(re.escape(t) for t in terms) + ')(?![香醬])'        # 魚香肉絲、鮪魚醬不是魚
        new, n = re.subn(pat, lambda m_: (m_.group(0).replace('雞', alt) if m_.group(0) in KEEP_SUFFIX else alt + (m_.group(0)[-1] if m_.group(0) in ('肉絲', '肉片', '肉末') else '')), name, count=1)
        if n: name = new
    return name


def recommend(df, have, max_missing=2, top_n=20, pantry=None, strict_pantry=False,
              must_use=None, diversity=True, max_same=3, hide=None, categories=None, use_sub=True, exclude=None):
    """have: 使用者有的主食材(標準名稱清單)
       pantry: 使用者家裡有的調味料(None = 全部都有)
       strict_pantry: True 時,缺任何調味料的食譜直接排除
       must_use: 一定要用到的食材(例如 ['雞肉'])
       diversity: True 時,避免一堆差不多的食譜擠在前面,並讓每種食材都有機會出現
       max_same: 「主食材完全相同」的食譜,最多先排幾道(例如一堆只用雞蛋的食譜)
       hide: 要隱藏的食譜類型(HIDE_TAGS 的名稱清單)
       categories: 只看這些料理類型(例如 ['soup', 'meat_dish'])"""
    refresh()
    have = list(have)
    have_c, must_c, excl_c = _c(have), _c(must_use or []), _c(exclude or [])
    pantry = set(PANTRY_ALL if pantry is None else pantry)
    cands = []
    for i, r in df.iterrows():
        if _is_hidden(r, hide): continue                                     # 使用者選擇不想看到的類型
        if categories and r['category'] not in categories: continue          # 只看某些料理類型
        minor = set(r.get('ing_minor', []))                                  # 副食材(藥材、特殊配料)
        orig = (set(r['ing_main']) | set(r.get('ing_other', []))) - minor    # 生鮮才算主食材
        main_c = _c(orig)
        hit_c, miss_c = main_c & have_c, main_c - have_c
        if not main_c or not hit_c: continue
        if excl_c & _c(set(r['ing_main']) | set(r.get('ing_other', []))): continue     # 使用者不想吃/不想用的食材
        if must_c and not must_c <= hit_c: continue
        # 缺料變通:缺的食材如果有替代品剛好在你的清單裡,就算「可變通」(依相似度折算)
        subs, w, name_alt = [], 0.0, str(r['name_tw'])
        if use_sub:
            title0 = str(r['name_tw']) + ' ' + str(r.get('name', ''))
            opts = []
            for m in sorted(miss_c):
                for alt, lv, note in SUBS.get(m, []):
                    a = SAME.get(alt, alt)
                    if a in have_c and a not in hit_c:                       # 替代品必須是「這道菜還沒用到」的食材
                        opts.append((LEVEL_W[lv], m, alt, lv, note, a))
            used_need, used_alt = set(), set()
            for wt, m, alt, lv, note, a in sorted(opts, key=lambda x: -x[0]):   # 一樣食材只能替代一次、一個缺口只換一次
                if m in used_need or a in used_alt: continue
                used_need.add(m); used_alt.add(a)
                subs.append(dict(need=m, alt=alt, level=lv, note=note)); w += wt
            name_alt = _rename(str(r['name_tw']), subs)
        omits = []                                                        # 沒有替代品、但可以省略的配角食材
        if use_sub:
            t0 = str(r['name_tw']) + ' ' + str(r.get('name', ''))
            for m in sorted(miss_c - {s['need'] for s in subs}):
                if len(omits) >= 1 or len(subs) + len(omits) >= len(hit_c): break     # 最多省略一樣,且「變通」不能比「原本就有」還多
                if m in OMIT and not any(t in t0 for t in _title_terms(m)):
                    omits.append(dict(need=m, note=OMIT[m])); w += 0.5
        solved = {s['need'] for s in subs} | {o['need'] for o in omits}
        if len(miss_c) - len(solved) > max_missing: continue                 # 只有「需採買」的才算缺料;可替代、可省略的不算
        miss_p = set(r['ing_pantry']) - pantry
        psubs = []                                                           # 缺調味料時的變通:用家裡有的調味料替代,或直接省略
        if use_sub:
            avail = set(pantry) | set(have)
            for m in sorted(miss_p):
                for e in PSUBS.get(m, []):
                    if all(q in avail for q in e['req']):
                        psubs.append(dict(need=m, kind=e['kind'], text=e['text'])); break
        miss_p = miss_p - {x['need'] for x in psubs}
        if strict_pantry and miss_p: continue
        miss_m = minor - set(have)                                           # 副食材:缺了不影響篩選,只提醒
        cov = (len(hit_c) + w) / len(main_c)  # 這道菜的食材,你有幾成(替代品依相似度打折)
        use = min(1.0, (len(hit_c) + w) / len(have_c))        # 你輸入的食材,這道菜用到幾成
        score = 2 * cov * use / (cov + use)   # 兩者都高才高(調和平均)
        title = str(r['name_tw']) + ' ' + str(r.get('name', ''))
        star = {c for c in hit_c if any(t in title for t in _title_terms(c))}
        score += 0.2 * len(star) / len(have_c)     # 菜名就有這個食材(例如 清蒸鱸魚)= 主角,排前面;配角食材不加分
        cands.append(dict(idx=i, name=r['name_tw'], category=r['category'],
                          difficulty=r['difficulty'], kcal=r['kcal'],
                          have=sorted(h for h in have if SAME.get(h, h) in hit_c),
                          missing=sorted(x for x in orig if SAME.get(x, x) in miss_c and SAME.get(x, x) not in solved),
                          subs=subs, omits=omits, name_alt=name_alt, n_unsolved=len(miss_c) - len(solved),
                          missing_pantry=sorted(miss_p), pantry_subs=psubs, missing_minor=sorted(miss_m),
                          n_miss=len(miss_c), n_hit=len(hit_c), n_miss_p=len(miss_p), n_minor=len(miss_m),
                          score=round(score, 3), _main=main_c, _hit=hit_c, _key=frozenset(main_c)))
    if not cands: return pd.DataFrame()

    # 逐道挑選:分數高 + 帶來「還沒被推薦到的食材」 - 和已選食譜太像 - 同一組食材已經太多道
    selected, covered, same_count = [], set(), {}
    maxsim = [0.0] * len(cands)
    remaining = list(range(len(cands)))
    while remaining and len(selected) < top_n:
        def gain(k):
            c = cands[k]
            if not diversity: return c['score']
            g = c['score'] + 0.3 * len(c['_hit'] - covered) / len(have_c) - 0.3 * maxsim[k]
            if same_count.get(c['_key'], 0) >= max_same: g -= 1.0     # 超過上限的排到最後(名額沒滿時才會補上)
            return g
        best = max(remaining, key=lambda k: (round(gain(k), 6), -cands[k]['n_miss'], -cands[k]['n_minor'],
                                              -cands[k]['n_miss_p'], -(cands[k]['difficulty'] or 9)))
        selected.append(best); remaining.remove(best)
        covered |= cands[best]['_hit']
        same_count[cands[best]['_key']] = same_count.get(cands[best]['_key'], 0) + 1
        for k in remaining:                       # 更新每道候選菜和已選食譜的最大相似度(Jaccard)
            m1, m2 = cands[k]['_main'], cands[best]['_main']
            maxsim[k] = max(maxsim[k], len(m1 & m2) / len(m1 | m2))
    out = pd.DataFrame([{k: v for k, v in cands[k].items() if not k.startswith('_')} for k in selected])
    out.attrs['total'] = len(cands)               # 符合條件的食譜總數
    return out



MEAL_SLOTS = [('主菜', ['meat_dish', 'aquatic']), ('蔬菜', ['vegetable_dish']), ('湯', ['soup'])]


def plan_meal(df, have, n_plans=3, per_slot=18, pantry=None, hide=None, exclude=None, use_sub=True, max_missing=2, strict_pantry=False, must_use=None, skip=None, cap=None):
    """配一餐:主菜 + 蔬菜 + 湯。目標是「用掉最多你有的食材、要另外買的最少」。
    每個位置先挑出可做的候選,再把所有組合的分數算出來(用到的食材越多越好,要採買的越少越好)。
    回傳 [dict(dishes=[(位置, 食譜列)...], used=[...], buy=[...], score=...)],組合之間主菜不重複。"""
    have_c = _c(have)
    if not have_c: return []
    pools = []
    for label, cats in MEAL_SLOTS:
        d = recommend(df, have, max_missing=max_missing, top_n=per_slot, pantry=pantry, strict_pantry=strict_pantry, hide=hide, categories=cats,
                      use_sub=use_sub, exclude=exclude, diversity=False)
        rows = [] if d.empty else [dict(r, slot=label) for r in d.to_dict('records') if r['idx'] not in (skip or ())]
        pools.append(rows)
    if not pools[0]: return []
    import itertools
    def used_of(r): return _c(r['have']) | {_c([s['alt']]).pop() for s in r['subs']}
    def buy_of(r): return set(r['missing'])
    plans = []
    options = [p + [None] for p in pools[1:]]      # 蔬菜、湯可以沒有(找不到合適的就空著)
    for main in pools[0]:
        for combo in itertools.product(*options):
            dishes = [main] + [x for x in combo if x]
            used = set().union(*(used_of(x) for x in dishes)) & have_c
            buy = set().union(*(buy_of(x) for x in dishes))
            n_extra = len(dishes) - 1
            u = len(used)
            score = (min(u, cap) if cap else u) / len(have_c) - 0.12 * len(buy) + 0.15 * n_extra
            if cap: score -= 0.15 * max(0, u - cap)       # 連續配餐時,一餐不要把食材一次用光,留一些給後面的餐
            # 同一樣食材重複出現在多道菜,稍微扣分(讓食材分散到不同道菜)
            dup = sum(len(used_of(x) & used_of(y)) for x, y in itertools.combinations(dishes, 2))
            score -= 0.03 * dup
            kc = [x['kcal'] for x in dishes if x['kcal'] == x['kcal'] and x['kcal'] is not None]
            plans.append(dict(dishes=dishes, used=sorted(used), buy=sorted(buy), score=round(score, 3), kcal=int(sum(kc)), kcal_missing=len(dishes) - len(kc)))
    if must_use: plans = [p for p in plans if _c(must_use) <= set(p['used'])]     # 指定一定要用到的食材,整餐合起來要用到
    plans.sort(key=lambda p: -p['score'])
    out, mains = [], set()
    for p in plans:
        if p['dishes'][0]['idx'] in mains: continue
        mains.add(p['dishes'][0]['idx']); out.append(p)
        if len(out) >= n_plans: break
    return out



def plan_week(df, have, n_meals=3, **kw):
    """連續配幾餐:每餐用到的食材視為「吃掉了」,下一餐用剩下的食材接著配;
    需要採買的食材最後合併成一張清單(標出是哪一餐要用)。
    回傳 dict(meals=[plan...], shopping={食材: [第幾餐...]}, left=[沒用到的食材])"""
    remaining, skip, meals, shopping = list(have), set(), [], {}
    cap = max(3, -(-len(_c(have)) // n_meals) + 1)         # 平均每餐大約用幾樣
    for i in range(n_meals):
        if not remaining: break
        ps = plan_meal(df, remaining, n_plans=1, skip=skip, cap=cap, **kw)
        if not ps or not ps[0]['used']: break
        p = ps[0]; meals.append(p)
        skip |= {d['idx'] for d in p['dishes']}
        used = set(p['used'])
        remaining = [h for h in remaining if SAME.get(h, h) not in used]
        for b in p['buy']: shopping.setdefault(b, []).append(len(meals))
    return dict(meals=meals, shopping=shopping, left=remaining)


def _get_key(user_key=None):
    """金鑰來源順序:使用者自己輸入 > 環境變數 > Streamlit Secrets"""
    if user_key: return user_key
    k = os.environ.get('GEMINI_API_KEY')
    if k: return k.strip()
    try:
        import streamlit as st
        return str(st.secrets['GEMINI_API_KEY']).strip()
    except Exception:
        return None


def identify_ingredients(img_bytes, media_type="image/jpeg", api_key=None):
    import time
    key = _get_key(api_key)
    if not key:
        raise RuntimeError("沒有設定 Gemini 金鑰(請到 Streamlit 的 Secrets 設定 GEMINI_API_KEY)")
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=key)
    prompt = "列出圖中可辨識的食材,繁體中文,只用頓號分隔,不要其他文字。"
    names = [m.name.replace('models/', '') for m in client.models.list()
             if 'flash' in m.name and 'generateContent' in (m.supported_actions or [])
             and not any(x in m.name for x in ('image', 'tts', 'live', 'audio', 'embedding'))]
    names.sort(key=lambda n: ('lite' in n, n))
    err = None
    for model in names[:4]:
        for i in range(3):
            try:
                r = client.models.generate_content(
                    model=model,
                    contents=[types.Part.from_bytes(data=img_bytes, mime_type=media_type), prompt])
                return r.text
            except Exception as e:
                err = e
                if '503' in str(e) or '429' in str(e): time.sleep(2 * (i + 1))
                else: break
    raise err
