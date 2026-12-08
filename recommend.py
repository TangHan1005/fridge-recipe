import ast
import json, os, re, unicodedata
import pandas as pd
from opencc import OpenCC
t2s = OpenCC('t2s')
S2T = OpenCC('s2t')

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


# ---------- 用量:使用者可以輸入「青椒 1個」,系統比對食譜需要的量 ----------
_UNITS = r'個|顆|根|條|片|塊|瓣|把|隻|粒|g|公克|克|kg|公斤'
_CN = {'半': 0.5, '一': 1, '兩': 2, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}
def _num(x):
    return float(x) if re.fullmatch(r'\d+(?:\.\d+)?', x) else _CN.get(x)
def _unit_kind(u):
    return 'g' if u in ('g', '克', '公克', 'kg', '公斤') else 'count'
def _to_amount(n, u):
    return n * 1000 if u in ('kg', '公斤') else n


def parse_have_qty(text):
    """從輸入文字拆出食材名稱與數量。回傳 (只剩名稱的文字, {標準食材名: {'count': 個數, 'g': 公克}})
    支援:青椒 1個、青椒1、青椒x2、豬肉 300g;沒寫數量的食材不檢查用量。"""
    text = unicodedata.normalize('NFKC', text or '')
    toks = [t for t in re.split(r'[、,;\s]+', text) if t]
    names, qty_raw = [], []                    # qty_raw: (名稱, 數字, 單位)
    num_pat = re.compile(r'^[x×*]?(\d+(?:\.\d+)?)(' + _UNITS + r')?$')
    glued = re.compile(r'^(.*?[^\d.x×*])[x×*]?(\d+(?:\.\d+)?)(' + _UNITS + r')?$')
    for t in toks:
        m = num_pat.match(t)
        if m and names:
            qty_raw.append((names[-1], float(m.group(1)), m.group(2))); continue
        g = glued.match(t)
        if g and not re.search(r'\d', g.group(1)):
            names.append(g.group(1)); qty_raw.append((g.group(1), float(g.group(2)), g.group(3))); continue
        names.append(t)
    qty = {}
    for name, n, u in qty_raw:
        found = normalize(name)
        if len(found) != 1: continue
        c = SAME.get(found[0], found[0])
        kind = _unit_kind(u) if u else 'count'
        d = qty.setdefault(c, {})
        d[kind] = d.get(kind, 0) + _to_amount(n, u)
    return ' '.join(names), qty


def fmt_qty(d):
    parts = []
    if d.get('count'): parts.append(('%g' % d['count']) + ' 個')
    if d.get('g'): parts.append(('%g' % d['g']) + ' g')
    return '、'.join(parts)


def recipe_need(r, c):
    """食譜用量欄裡,食材 c 需要多少。回傳 {'count':…, 'g':…, 'text': 原文} 或 None"""
    terms = _title_terms(c) | {c}
    for line in (r.get('amounts_tw') or []):
        line = str(line)
        if not any(t in line for t in terms): continue
        need = {}
        for m in re.finditer(r'(\d+(?:\.\d+)?|[半一兩二三四五六七八九十])\s*(' + _UNITS + r')', line):
            n = _num(m.group(1)); u = m.group(2)
            if n is None: continue
            k = _unit_kind(u)
            need.setdefault(k, _to_amount(n, u))        # 同一種單位只取第一個
        if need:
            need['text'] = line
            return need
    return None


def qty_check(r, hit_c, qty, scale=1.0):
    """你輸入了數量的食材,食譜要的量(乘上人數倍數)超過你有的,就列出來"""
    out = []
    for c in sorted(hit_c):
        q = qty.get(c)
        if not q: continue
        need = recipe_need(r, c)
        if not need: continue
        for kind, unit in (('count', '個'), ('g', 'g')):
            if q.get(kind) and need.get(kind) and need[kind] * scale > q[kind] + 1e-9:
                out.append(dict(ing=c, need='%g %s' % (need[kind] * scale, unit), have='%g %s' % (q[kind], unit)))
                break
    return out


# ---------- 廚房電器:食譜需要的特殊電器(瓦斯爐、平底鍋、炒鍋視為每個家都有) ----------
APPLIANCES = {'烤箱': ['烤箱'], '氣炸鍋': ['氣炸鍋', '氣炸'], '微波爐': ['微波爐', '微波'], '壓力鍋': ['高壓鍋', '壓力鍋'],
              '蒸籠/蒸鍋': ['蒸籠', '蒸鍋'], '果汁機/調理機': ['攪拌機', '料理機', '果汁機', '破壁機', '調理機', '食物處理機']}


def needs_appliances(r):
    """這道食譜(名稱、用量、步驟)提到哪些特殊電器"""
    t = str(r['name_tw']) + ' '.join(map(str, r['amounts_tw'])) + ' '.join(map(str, r['steps_tw']))
    return sorted(k for k, ws in APPLIANCES.items() if any(w in t for w in ws))


# ---------- 份量換算:把用量文字裡「數字+單位」依人數倍數換算(假設原食譜約 2 人份,是估計) ----------
_SU = r'個|顆|根|條|片|塊|瓣|把|隻|粒|張|包|盒|罐|段|枝|朵|克|公克|g|kg|公斤|ml|毫升|大匙|小匙|茶匙|湯匙|匙|杯|碗|勺'
_SCALE_PAT = re.compile(r'(\d+/\d+|\d+(?:\.\d+)?)(\s*[-~～至到]\s*(\d+/\d+|\d+(?:\.\d+)?))?(\s*(?:' + _SU + r'))')


def _fmt_num(v):
    if v >= 10: return str(int(round(v)))
    h = round(v * 2) / 2
    return ('%g' % h) if h > 0 else '少許'


def scale_amount_line(line, k):
    if abs(k - 1) < 1e-9: return line
    def val(x): a, _, b = x.partition('/'); return float(a) / float(b) if b else float(a)
    def f(m):
        a = _fmt_num(val(m.group(1)) * k)
        if m.group(3): a += '-' + _fmt_num(val(m.group(3)) * k)
        return '少許' if a == '少許' else a + m.group(4)
    return _SCALE_PAT.sub(f, str(line))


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
              must_use=None, diversity=True, max_same=3, hide=None, categories=None, use_sub=True, exclude=None, qty=None, scale=1.0):
    """have: 使用者有的主食材(標準名稱清單)
       pantry: 使用者家裡有的調味料(None = 全部都有)
       strict_pantry: True 時,缺任何調味料的食譜直接排除
       must_use: 一定要用到的食材(例如 ['雞肉'])
       diversity: True 時,避免一堆差不多的食譜擠在前面,並讓每種食材都有機會出現
       max_same: 「主食材完全相同」的食譜,最多先排幾道(例如一堆只用雞蛋的食譜)
       hide: 要隱藏的食譜類型(HIDE_TAGS 的名稱清單)
       categories: 只看這些料理類型(例如 ['soup', 'meat_dish'])
       qty: 食材數量 {食材: {'count':個數, 'g':公克}},食譜要的量(乘 scale)超過就算「量不夠」
       scale: 人數倍數(假設食譜約 2 人份,4 人 = 2 倍)"""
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
        short = qty_check(r, hit_c, qty, scale) if qty else []              # 你有這樣食材,但數量不夠
        if len(miss_c) - len(solved) + len(short) > max_missing: continue    # 只有「需採買」的才算缺料;可替代、可省略的不算;量不夠也要補買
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
        w -= 0.5 * len(short)                  # 量不夠的食材只算一半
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
                          subs=subs, omits=omits, name_alt=name_alt, n_unsolved=len(miss_c) - len(solved) + len(short), qty_short=short,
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
_MAIN, _SIDE, _VEG, _SOUP = ['meat_dish', 'aquatic'], ['meat_dish', 'aquatic', 'vegetable_dish'], ['vegetable_dish'], ['soup']
# 幾菜幾湯:每個位置 (名稱, 料理類型)。「二菜一湯」就是原本的 主菜+蔬菜+湯
MEAL_FORMATS = {
    '一菜一湯': [('主菜', _MAIN), ('湯', _SOUP)],
    '二菜一湯': MEAL_SLOTS,
    '三菜一湯': [('主菜', _MAIN), ('副菜', _SIDE), ('蔬菜', _VEG), ('湯', _SOUP)],
    '四菜一湯': [('主菜', _MAIN), ('副菜', _SIDE), ('蔬菜', _VEG), ('蔬菜', _VEG), ('湯', _SOUP)],
    '五菜一湯': [('主菜', _MAIN), ('主菜', _MAIN), ('副菜', _SIDE), ('蔬菜', _VEG), ('蔬菜', _VEG), ('湯', _SOUP)],
}


def suggest_format(people):
    """依人數建議幾菜幾湯(家常習慣:大約人數加一道菜,再一碗湯)"""
    return '一菜一湯' if people <= 1 else '二菜一湯' if people <= 2 else '三菜一湯' if people <= 4 else '四菜一湯' if people <= 6 else '五菜一湯'


def plan_meal(df, have, n_plans=3, per_slot=18, pantry=None, hide=None, exclude=None, use_sub=True, max_missing=2, strict_pantry=False, must_use=None, skip=None, cap=None, fmt='二菜一湯', qty=None, scale=1.0):
    """配一餐:依 fmt(幾菜幾湯)配出主菜、副菜、蔬菜、湯。目標是「用掉最多你有的食材、要另外買的最少」。
    每個位置先挑出可做的候選,再把組合的分數算出來(用到的食材越多越好,要採買的越少越好)。
    組合少時全部試過;位置多時用 beam search(每加一道只留分數最高的一批)。
    回傳 [dict(dishes=[(位置, 食譜列)...], used=[...], buy=[...], score=...)],組合之間主菜不重複。"""
    have_c = _c(have)
    if not have_c: return []
    slots = MEAL_FORMATS.get(fmt, MEAL_SLOTS)
    ps = per_slot if len(slots) <= 4 else max(8, per_slot - 4 * (len(slots) - 4))
    pools, cache = [], {}
    for label, cats in slots:
        key = tuple(cats)
        if key not in cache:
            d = recommend(df, have, max_missing=max_missing, top_n=ps, pantry=pantry, strict_pantry=strict_pantry, hide=hide, categories=cats,
                          use_sub=use_sub, exclude=exclude, diversity=False, qty=qty, scale=scale)
            cache[key] = [] if d.empty else [dict(r) for r in d.to_dict('records') if r['idx'] not in (skip or ())]
        pools.append([dict(r, slot=label) for r in cache[key]])
    if not pools[0]: return []
    import itertools
    def used_of(r): return _c(r['have']) | {_c([s['alt']]).pop() for s in r['subs']}
    def buy_of(r): return set(r['missing']) | {q['ing'] for q in r.get('qty_short', [])}
    def make(dishes):
        used = set().union(*(used_of(x) for x in dishes)) & have_c
        buy = set().union(*(buy_of(x) for x in dishes))
        u = len(used)
        score = (min(u, cap) if cap else u) / len(have_c) - 0.12 * len(buy) + 0.15 * (len(dishes) - 1)
        if cap: score -= 0.15 * max(0, u - cap)       # 連續配餐時,一餐不要把食材一次用光,留一些給後面的餐
        # 同一樣食材重複出現在多道菜,稍微扣分(讓食材分散到不同道菜)
        score -= 0.03 * sum(len(used_of(x) & used_of(y)) for x, y in itertools.combinations(dishes, 2))
        kc = [x['kcal'] for x in dishes if x['kcal'] == x['kcal'] and x['kcal'] is not None]
        return dict(dishes=dishes, used=sorted(used), buy=sorted(buy), score=round(score, 3), kcal=int(sum(kc)), kcal_missing=len(dishes) - len(kc))
    size = len(pools[0])
    for p in pools[1:]: size *= (len(p) + 1)
    plans = []
    if size <= 150000:                                # 組合不多:全部試過
        options = [p + [None] for p in pools[1:]]     # 其他位置可以沒有(找不到合適的就空著)
        for main in pools[0]:
            for combo in itertools.product(*options):
                dishes = [main]
                for x in combo:
                    if x and all(x['idx'] != y['idx'] for y in dishes): dishes.append(x)
                plans.append(make(dishes))
    else:                                             # 組合太多:一個位置一個位置往下配,每步只留分數最高的 60 組
        beam = [[m] for m in pools[0]]
        finished = []
        for pool in pools[1:]:
            nxt = []
            for dishes in beam:
                nxt.append(dishes)
                for x in pool:
                    if all(x['idx'] != y['idx'] for y in dishes): nxt.append(dishes + [x])
            nxt.sort(key=lambda ds: -make(ds)['score'])
            beam = nxt[:60]
        plans = [make(ds) for ds in beam]
    if must_use: plans = [p for p in plans if _c(must_use) <= set(p['used'])]     # 指定一定要用到的食材,整餐合起來要用到
    plans.sort(key=lambda p: -p['score'])
    out, mains, sets = [], set(), set()
    for p in plans:
        ids = frozenset(d['idx'] for d in p['dishes'])
        if p['dishes'][0]['idx'] in mains or ids in sets: continue     # 主菜不重複、同一組菜只出現一次
        mains.add(p['dishes'][0]['idx']); sets.add(ids); out.append(p)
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



def _gemini_models(client):
    names = [m.name.replace('models/', '') for m in client.models.list()
             if 'flash' in m.name and 'generateContent' in (m.supported_actions or [])
             and not any(x in m.name for x in ('image', 'tts', 'live', 'audio', 'embedding'))]
    names.sort(key=lambda n: ('lite' in n, n))
    return names[:4]


def generate_text(prompt, api_key=None):
    """呼叫 Gemini 產生文字(金鑰來源同照片辨識)。失敗會丟出例外,由呼叫端顯示。"""
    import time
    key = _get_key(api_key)
    if not key:
        raise RuntimeError("沒有設定 Gemini 金鑰(請到 Streamlit 的 Secrets 設定 GEMINI_API_KEY,或在照片辨識區填入自己的金鑰)")
    from google import genai
    client = genai.Client(api_key=key)
    err = None
    for model in _gemini_models(client):
        for i in range(3):
            try:
                return client.models.generate_content(model=model, contents=[prompt]).text
            except Exception as e:
                err = e
                if '503' in str(e) or '429' in str(e): time.sleep(2 * (i + 1))
                else: break
    raise err


def build_chef_prompt(have, qty, people, fmt, note, exclude, pantry, refs):
    """AI 主廚的提示詞:冰箱食材(含數量)、人數、幾菜幾湯、飲食限制,再附上資料庫裡最接近的食譜當參考。"""
    items = '、'.join(h + (('(' + fmt_qty(qty[SAME.get(h, h)]) + ')') if qty.get(SAME.get(h, h)) else '') for h in have)
    ref_txt = '\n'.join(f"- {r['name']}:主要食材 {'、'.join(r['ing'])}" for r in refs) or '(無)'
    return f"""你是台灣家庭的料理顧問。請依下面的冰箱食材,設計一桌菜。

【冰箱食材】{items}
(括號內是實際數量;沒標數量的視為夠用)
【用餐人數】{people} 人
【菜單形式】{fmt}
【家裡有的調味料】{'、'.join(pantry)}
【飲食限制】{'、'.join(exclude) if exclude else '無'}
【使用者備註】{note or '無'}

【資料庫裡最接近的現成食譜(可以參考、融合或改良,不用照抄)】
{ref_txt}

請遵守:
1. 全部用繁體中文與台灣用語。
2. 盡量用掉冰箱食材;依人數估算份量,數量不夠要明講,不要假裝夠用。
3. 冰箱沒有的食材一律列入「需要補買」,不要偷偷加進菜裡。
4. 每道菜寫:菜名、用到的食材與份量、3 到 5 個步驟、一句話說明為什麼這樣搭配或替換。
5. 若食材不足以湊滿 {fmt},就盡量湊,並說明少了哪一道、為什麼。
6. 最後寫「需要補買」清單。
7. 不要寫開場白或客套話,直接給菜單。"""


def ai_menu(have, qty, people, fmt, note='', exclude=None, pantry=None, refs=None, api_key=None):
    return generate_text(build_chef_prompt(have, qty or {}, people, fmt, note, exclude or [], pantry or DEFAULT_PANTRY, refs or []), api_key)


# ================= 推薦理由:為什麼推這道 =================
_FRIED = re.compile(r'油炸|(?<![氣气轟])炸(?![醬酱])')
def is_fried(r):
    """食譜是不是要油炸(看菜名與步驟的關鍵字;氣炸鍋、炸醬不算)"""
    return bool(_FRIED.search(str(r.get('name_tw', '')) + ' '.join(map(str, r.get('steps_tw', [])))))


def explain(r, n_have, qty_given=False, need_app=None, fried=False):
    """把一道推薦菜的排序依據翻成幾句話(r = recommend() 輸出的一列)。
    只列出系統真的有算進去的事:用到幾樣、缺什麼、怎麼變通、量夠不夠、難度、電器。"""
    out = []
    used = list(r['have']) + [s['alt'] for s in r['subs'] if s['alt'] not in r['have']]
    out.append(f"用到你輸入的 {n_have} 樣食材中的 {len(used)} 樣")
    if r['missing'] or r.get('qty_short'):
        out.append(f"還要買 {len(r['missing']) + len(r.get('qty_short') or [])} 樣")
    elif r['subs'] or r['omits']:
        out.append("不用買東西,靠變通就能做")
    else:
        out.append("食材都齊全,不用買")
    for s in r['subs']:
        out.append(f"缺{s['need']}→用你的{s['alt']}代替(相似度{s['level']})")
    for o in r['omits']:
        out.append(f"缺{o['need']}→可省略")
    if qty_given and not r.get('qty_short') and r['have']:
        out.append("你輸入的數量夠用")
    d = r.get('difficulty')
    if d and d <= 2: out.append("難度低")
    if need_app: out.append("需要" + '、'.join(need_app))
    if fried: out.append("要油炸")
    return out


# ================= 食譜標籤:辣、蔬菜為主、低熱量 =================
_SPICY = re.compile(r'辣椒|辣油|辣醬|豆瓣|花椒|剁椒|泡椒|小米椒|朝天椒|麻辣|泡菜|辣')
_VEGW = {'白菜', '高麗菜', '青江菜', '菠菜', '小白菜', '空心菜', '花椰菜', '青花菜', '芹菜', '韭菜', '茄子', '番茄', '小黃瓜', '香菇', '金針菇',
         '豆芽菜', '青椒', '彩椒', '南瓜', '蘆筍', '四季豆', '秋葵', '萵苣', '櫛瓜', '紅蘿蔔', '白蘿蔔', '洋蔥', '木耳', '蒜苗', '青蔥', '蔥',
         '娃娃菜', '菜心', '茼蒿', '毛豆', '山藥', '蓮藕'}
LOWCAL_KCAL = 500          # 「低熱量」的門檻:食譜標示的整道熱量 ≤ 500 大卡(資料裡的估計值,不是每人份)


def _lst(x):
    if isinstance(x, str):
        try: return list(ast.literal_eval(x))
        except Exception: return []
    return list(x) if x is not None else []


def is_spicy(r):
    """食譜的主要食材、調味或菜名帶辣椒、豆瓣醬、花椒、泡菜等(「可選」的行不算)"""
    items = _lst(r.get('ing_main')) + _lst(r.get('ing_pantry')) + _lst(r.get('ing_minor'))
    amt = [x for x in _lst(r.get('amounts_tw')) if not re.search('可選|可选', str(x))]
    return bool(_SPICY.search(str(r.get('name_tw', '')) + ' '.join(map(str, items)) + ' '.join(map(str, amt))))


def is_veggie(r):
    """蔬菜類料理,或主要食材有一半以上是蔬菜(馬鈴薯、地瓜這類澱粉類不算)"""
    if r.get('category') == 'vegetable_dish': return True
    m = _lst(r.get('ing_main'))
    return bool(m) and sum(1 for x in m if x in _VEGW or x.endswith(('菜', '瓜', '筍', '菇'))) / len(m) >= 0.5


def is_lowcal(r):
    k = r.get('kcal')
    try: return k is not None and float(k) == float(k) and float(k) <= LOWCAL_KCAL
    except (TypeError, ValueError): return False


# ================= 一句話下條件 =================
_QUICK = re.compile(r'快一?點|快速|簡單|省事|懶|趕時間|不想煮太久|沒時間|很累|好煮|方便')
_LIGHT = re.compile(r'清爽|清淡|不油|少油|不要太油|不想吃油|不要炸|不吃炸|低油|健康|減脂|減肥')
_MILD = re.compile(r'不要太辣|不太辣|別太辣|不想吃辣|不吃辣|不能吃辣|不敢吃辣|不要辣(?!椒)|不辣|小孩|小朋友|孩子|兒童|寶寶|幼兒')
_VEG = re.compile(r'多蔬菜|蔬菜多|多吃菜|多一點菜|多菜|想吃菜|青菜|吃菜|蔬食')
_LOWCAL = re.compile(r'低卡|低熱量|低脂|少熱量|熱量低|控制熱量|減肥|減脂|瘦身|減重|健康')
_NEG = re.compile(r'(?:不要|不吃|不想吃|不想用|別放|別加|不加|不放|避開|沒有要|過敏)\s*(?:放|加|用|有|吃)?\s*([^,。,、;;!!\s和跟及]{1,8})')


_FILLER = re.compile(r'今天|今晚|晚餐|午餐|早餐|晚上|中午|現在|想吃|想喝|想要|想|要|我|很|有點|就好|一點|點|吃|的|比較|最好|可以|希望|給我|幫我|請|一下|還有|而且|然後|跟|和|及|也|都|是|有|啊|喔|吧|了|不太|太')
def _leftover(text):
    """規則沒用到的詞:把已認得的說法、食材、語助詞拿掉,剩下的(兩個字以上)就是「沒聽懂」。"""
    s = _NEG.sub(' ', _QUICK.sub(' ', _LIGHT.sub(' ', unicodedata.normalize('NFKC', text or ''))))
    s = t2s.convert(s).lower()
    for sa in SAUCE_S: s = s.replace(sa, ' ')
    for al in ALIAS_SORTED: s = s.replace(al, ' ')
    s = _FILLER.sub(' ', s)
    return [S2T.convert(w) for w in re.split(r'[\s,。,、;!?？~]+', s) if len(w) >= 2]


def _prefs(text):
    return dict(mild=bool(_MILD.search(text)), veg=bool(_VEG.search(text)), lowcal=bool(_LOWCAL.search(text)))


def parse_request_rules(text, have):
    """不靠 AI 的備案:用關鍵字抓「快/清爽/不要○○/想用○○」。看不懂的字會被略過。"""
    text = unicodedata.normalize('NFKC', text or '')
    prefs = _prefs(text)
    text = _VEG.sub(' ', _LOWCAL.sub(' ', _MILD.sub(' ', text)))        # 偏好說法先拿掉,免得被當成食材或沒聽懂
    excl = set()
    unk = []
    for m in _NEG.finditer(text):
        got = set(normalize(m.group(1)))
        excl |= got
        if not got: unk.append('不要' + m.group(1))        # 抓得到「不要○○」,但○○不是資料庫裡的食材
    pos = re.sub(_NEG, ' ', text)
    pos_ing = set(normalize(pos)) - excl
    have_c = _c(have)
    must = sorted(h for h in have if SAME.get(h, h) in _c(pos_ing))
    ignored = sorted(i for i in pos_ing if SAME.get(i, i) not in have_c)
    return dict(quick=bool(_QUICK.search(text)), light=bool(_LIGHT.search(text)), **prefs,
                must_use=must, exclude=sorted(excl), ignored=ignored + unk + _leftover(text), source='關鍵字規則')


def parse_request_ai(text, have, api_key=None):
    """請 Gemini 把一句話轉成條件(JSON)。AI 只負責「聽懂」,結果還會用規則檢查:
    must_use 只能是你輸入的食材、exclude 要能對應到資料庫的食材名稱,否則丟掉。"""
    prompt = f"""你是食譜推薦系統的「條件解析器」。使用者輸入一句話,請轉成 JSON,只輸出 JSON,不要其他文字。
使用者冰箱裡有:{'、'.join(have)}
使用者說:「{text}」

輸出格式:
{{"quick": true或false,    // 想要簡單、快速、省力
  "light": true或false,    // 想要清爽、少油、不油炸
  "mild": true或false,     // 不要辣,或是小孩、小朋友要一起吃
  "veg": true或false,      // 想多吃蔬菜
  "lowcal": true或false,   // 想低熱量、減肥、減脂
  "must_use": [],          // 使用者明確想吃或想先用掉的食材,只能從冰箱食材中選
  "exclude": [],           // 使用者明確不要的食材(例如 香菜、辣椒),用中文食材名稱
  "unmatched": []          // 使用者說了、但上面都放不進去的需求(例如 多蔬菜、低卡),照原話列出
}}
沒有明確說到的就用 false 或空陣列,不要猜。"""
    raw = generate_text(prompt, api_key)
    m = re.search(r'\{.*\}', raw, re.S)
    j = json.loads(m.group(0))
    excl, ign = set(), []
    for x in j.get('exclude') or []:
        got = set(normalize(str(x)))
        excl |= got
        if not got: ign.append('不要' + str(x))                       # AI 說不要,但資料庫沒有這個食材
    must = set()
    for x in j.get('must_use') or []:
        hit = {h for h in have if h == x or SAME.get(h, h) == SAME.get(x, x)}
        must |= hit
        if not hit: ign.append(str(x))                                # AI 說要用,但不在你輸入的食材裡
    ign += [str(x) for x in (j.get('unmatched') or [])]
    return dict(quick=bool(j.get('quick')), light=bool(j.get('light')), mild=bool(j.get('mild')), veg=bool(j.get('veg')),
                lowcal=bool(j.get('lowcal')), must_use=sorted(must - excl),
                exclude=sorted(excl), ignored=ign, source='AI(Gemini)')


def parse_request(text, have, api_key=None, use_ai=True):
    """一句話 → 條件。有金鑰且 use_ai 時用 AI,失敗就退回關鍵字規則。回傳 dict,多一個 'error' 說明退回原因。"""
    if not (text or '').strip():
        return dict(quick=False, light=False, mild=False, veg=False, lowcal=False, must_use=[], exclude=[], ignored=[], source='', error=None)
    err = None
    if use_ai and _get_key(api_key):
        try:
            return dict(parse_request_ai(text, have, api_key), error=None)
        except Exception as e:
            err = str(e)[:120]
    return dict(parse_request_rules(text, have), error=err)


# ================= 簡易湯:資料庫配不出湯時的補位 =================
_SOUP_PROT = ['豬肉', '雞肉', '牛肉', '排骨', '雞蛋', '豆腐', '蝦', '魚']
_SOUP_HARD = ['玉米', '馬鈴薯', '紅蘿蔔', '洋蔥', '白蘿蔔', '冬瓜', '南瓜', '山藥', '蓮藕', '番茄']      # 要煮久一點
_SOUP_SOFT = ['白菜', '高麗菜', '青江菜', '菠菜', '小白菜', '豆芽菜', '菇類', '金針菇', '香菇', '小黃瓜', '青菜']   # 最後再下


def simple_soup(have, used=(), exclude=None):
    """用你有的食材組一碗最基本的湯(不是資料庫食譜,做法是一般煮湯的通則)。
    優先用這餐其他菜沒用到的食材;沒有可煮湯的食材就回傳 None。"""
    excl_c = _c(exclude or [])
    ok = lambda h: SAME.get(h, h) not in excl_c
    used_c = _c(used)
    def pick(pool, n):
        c = [h for h in have if h in pool and ok(h)]
        c.sort(key=lambda h: (SAME.get(h, h) in used_c, pool.index(h)))        # 沒被其他菜用掉的排前面
        return c[:n]
    prot, hard, soft = pick(_SOUP_PROT, 1), pick(_SOUP_HARD, 1), pick(_SOUP_SOFT, 1)
    uses = prot + hard + soft
    if not uses or (len(uses) == 1 and not (prot and prot[0] in ('雞蛋', '豆腐'))): return None
    name = ''.join(uses[:2]) + ('湯' if prot else '清湯')
    steps = []
    if prot and prot[0] not in ('雞蛋', '豆腐'):
        steps.append(f"{prot[0]}切成薄片或小塊,冷水下鍋煮滾,撇掉浮沫。")
    if hard:
        steps.append(f"{hard[0]}切塊放入,煮約 15 到 20 分鐘,煮到軟。")
    if soft:
        steps.append(f"{soft[0]}切好,最後放入再煮 3 到 5 分鐘。")
    if prot and prot[0] in ('雞蛋', '豆腐'):
        steps.append(("蛋打散,湯滾後慢慢倒入成蛋花。" if prot[0] == '雞蛋' else "豆腐切塊,湯滾後放入煮 3 分鐘。"))
    steps.append("加鹽調味(可加一點胡椒),水量約淹過食材再多一些。")
    return dict(name=name, uses=uses, steps=steps)


# ================= 這是什麼菜:菜名白話說明 =================
# 菜名看不懂時,卡片上補一行白話說明。只收有把握的;沒收錄的菜就不顯示,不亂猜。
DISH_NOTE = {
    '乾煸雞': '雞腿肉切塊醃過,和馬鈴薯、青椒一起過油炸,再裹上豆瓣醬、花椒調的香辣醬汁',
    '地三鮮': '東北家常菜,茄子、馬鈴薯、青椒一起炒或燒',
    '殺豬菜': '東北大鍋燉菜,酸菜加豬肉一起燉',
    '螞蟻上樹': '絞肉炒冬粉,肉末黏在冬粉上像螞蟻爬樹',
    '魚香肉絲': '肉絲配木耳、紅蘿蔔,用泡辣椒、醋、糖調出酸甜微辣的「魚香味」,菜裡沒有魚',
    '魚香茄子': '茄子用酸甜微辣的「魚香味」醬汁燒,菜裡沒有魚',
    '宮保雞丁': '雞丁配花生和乾辣椒,酸甜微辣',
    '回鍋肉': '五花肉先煮熟、切片,再回鍋爆炒,常配高麗菜或青蒜,川菜',
    '麻婆豆腐': '豆腐加肉末、辣豆瓣醬和花椒煮成的麻辣豆腐',
    '咕嚕肉': '裹粉炸過的豬肉,淋酸甜醬汁(類似糖醋肉)',
    '荔枝肉': '豬肉炸過再裹酸甜醬汁,形狀像荔枝',
    '小酥肉': '豬肉裹粉炸成一口大小的酥脆肉塊',
    '梅菜扣肉': '五花肉和梅乾菜蒸到軟爛,倒扣盛盤',
    '粉蒸肉': '豬肉裹上米粉後蒸到軟嫩',
    '水煮牛肉': '川菜做法:牛肉片燙熟後,淋上滾油與乾辣椒、花椒,麻辣',
    '水煮肉片': '川菜做法:豬肉片燙熟後,淋上滾油與乾辣椒、花椒,麻辣',
    '水煮魚': '川菜做法:魚片燙熟後,淋上滾油與乾辣椒、花椒,麻辣',
    '老式鍋包肉': '東北酸甜炸豬肉片',
    '山西過油肉': '豬肉片先過油,再和木耳、蔬菜快炒',
    '小炒肉': '辣椒炒豬肉片,湖南家常菜',
    '孜然牛肉': '牛肉用孜然和辣椒爆炒,北方燒烤風味',
    '柱候牛腩': '廣式牛腩,用柱侯醬燉煮',
    '豉汁排骨': '排骨用豆豉醬汁蒸熟',
    '虎皮青椒': '青椒煎到表皮起皺像虎皮,再用醬汁燒入味',
    '蒲燒茄子': '茄子用日式蒲燒風味的甜鹹醬汁煎烤',
    '拔絲馬鈴薯': '炸過的馬鈴薯裹上熬成絲的糖漿,夾起來會牽絲',
    '松仁玉米': '玉米粒炒松子,微甜',
    '乾鍋花椰菜': '花椰菜不加湯汁,用大火煸到乾香,偏辣',
    '水油燜蔬菜': '加少量水和油,蓋鍋蓋燜熟的蔬菜',
    '手撕高麗菜': '高麗菜用手撕成片,大火快炒',
    '欖菜絞肉四季豆': '四季豆和絞肉用潮汕的橄欖菜(鹹菜)一起炒',
    '口水雞': '煮熟的雞肉放涼切塊,淋上紅油辣椒、花椒的麻辣醬汁,涼拌吃',
    '涼皮': '蒸好的麵皮切條,拌上辣油、醋和黃瓜絲,冷吃',
    '涼粉': '用豆類澱粉凝成的涼凍,切條後拌辣醬汁冷吃',
    '冰粉': '用冰粉籽做成的透明涼凍,加糖水和配料,冰涼的甜品',
    '陝西油潑面': '寬麵放上辣椒粉、蒜末,淋上燒熱的油激出香氣',
    '熱乾麵': '武漢的拌麵,淋芝麻醬、不帶湯',
    '響油鱔絲': '黃鱔絲炒好後淋上熱油,滋滋作響',
    '陽朔啤酒魚': '魚用啤酒加番茄、辣椒燒煮,廣西陽朔名菜',
    '拔絲地瓜': '炸過的地瓜裹上熬成絲的糖漿',
}
METHOD_NOTE = [      # (菜名裡的關鍵字, 說明);越前面越優先
    ('乾煸', '乾煸:不加水,用少量油把食材煸炒到表面乾香'),
    ('糖醋', '糖醋:酸甜口味,用糖和醋調醬'),
    ('魚香', '魚香:用泡辣椒、醋、糖調出的酸甜微辣味,菜裡沒有魚'),
    ('宮保', '宮保:乾辣椒加花生,酸甜微辣'),
    ('回鍋', '回鍋:先煮熟再回鍋爆炒'),
    ('水煮', '水煮:川菜做法,食材燙熟後淋滾油與辣椒、花椒,麻辣'),
    ('白灼', '白灼:用滾水燙熟,再淋上醬汁'),
    ('乾鍋', '乾鍋:不帶湯汁,用大火煸到乾香,通常偏辣'),
    ('油潑', '油潑:食材放上調味料,淋上燒熱的油激出香氣'),
    ('拔絲', '拔絲:炸過後裹上熬成絲的糖漿'),
    ('蒲燒', '蒲燒:日式蒲燒風味的甜鹹醬汁'),
    ('照燒', '照燒:日式醬油加味醂的甜鹹醬汁'),
    ('孜然', '孜然:用孜然粉調味,北方燒烤風味'),
    ('粉蒸', '粉蒸:食材裹上米粉後蒸軟'),
    ('清蒸', '清蒸:用蒸的,吃原味'),
    ('紅燒', '紅燒:用醬油和糖燉煮上色,偏鹹甜'),
    ('蔥燒', '蔥燒:用蔥爆香後燒煮'),
    ('椒鹽', '椒鹽:用花椒鹽或胡椒鹽調味'),
    ('豉汁', '豉汁:用豆豉調味'),
    ('蒜蓉', '蒜蓉:加大量蒜末提香'),
    ('麻辣', '麻辣:花椒的麻加辣椒的辣'),
    ('酸辣', '酸辣:酸加辣'),
    ('釀', '釀:把餡料填進食材裡再煮或蒸'),
    ('燴', '燴:食材一起煮成帶芡汁的菜'),
    ('燜', '燜:加少量水或醬汁,蓋鍋小火煮軟'),
    ('煲', '煲:用砂鍋或小鍋燉煮'),
    ('滷', '滷:用醬油加香料的滷汁慢煮入味'),
]


def describe(name):
    """菜名的白話說明;沒有把握的菜回傳空字串"""
    name = str(name)
    if name in DISH_NOTE: return DISH_NOTE[name]
    if name in {'完美水煮蛋', '水煮玉米', '酒釀醪糟', '油潑辣子', '糖醋汁'}: return ''      # 字面會誤判成做法的品項
    for k, v in METHOD_NOTE:
        if k in name: return f"「{k}」是" + v.split(':', 1)[1]
    return ''
