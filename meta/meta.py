# -*- coding: utf-8 -*-
r"""중등 메타정보(11/24 개발팀 파일) 일괄 확인 → 검토 엑셀 → 원래 양식 그대로 수정본 6개 파일.
HML_DOWNLOAD 폴더에서 실행:
  python 메타검사.py 점검                       규칙 점검만(AI 없음) + 내용(items.json) 없는 시험지 목록
  python 메타검사.py 준비 No1-37                 시험지 고르기: No1-37 / 전체 / 파일명 일부(예: 중1-1_특급기출_부록)
  python 메타검사.py 실행 --B D:\\codex_B        Codex(계정 A·B) 동시 실행, 끝나면 정리까지
  python 메타검사.py 2차준비                    1차에서 바꾸자고 한 문항(--전부: 모든 문항)을 2차 검증 묶음으로
  python 메타검사.py 실행 --2차 --B D:\\codex_B  2차 검증 실행(강도 xhigh 권장)
  python 메타검사.py 정리                       → 메타검토.xlsx (2차가 있으면 2차 판단이 최종) (반영 칸 O/X, 제안 값은 고쳐도 됨)
  python 메타검사.py 우선순위                    메타검토.xlsx에 확인 순서(1 꼭/2 표본/3 단원 따라감)·단원 패턴·표본 60 시트 붙이기
  python 메타검사.py 반영                       메타검토.xlsx에서 반영=O 만 → 메타정보_수정본_날짜\ (받은 6개 파일과 같은 양식)
  python 메타검사.py 상태
원본 메타 파일과 CMS는 건드리지 않는다.
"""
import json, os, re, sys, csv, glob, html, time, shutil, argparse, datetime, subprocess, collections
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
try: import openpyxl
except ImportError: sys.exit('openpyxl이 필요합니다:  pip install openpyxl')

ROOT = os.getcwd()
META_DIR = r'D:\claude\CMS\메타정보_중학 2026-11-24'
WORK = os.path.join(ROOT, '메타검사_작업'); RES = os.path.join(WORK, '결과'); LOG = os.path.join(WORK, 'log')
W1 = WORK; W2 = os.path.join(W1, '2차')   # 2차: 1차 제안을 AI가 한 번 더 검증
W5 = os.path.join(W1, '교차')   # 교차 검수: 고친 결과를 다른 AI(GPT-6.1 Sol, Claude Opus 5.5)가 따로 검수
W4 = os.path.join(W1, '4차')   # 4차(단원 다시): 시험지명의 학년·대단원 안에서만, 중단원 예시 붙여 꼼꼼히
PEOPLE = os.path.join(ROOT, '메타_사람정답.json')   # 형순 님이 직접 적은 정답(문항ID → 칸별 코드)
W6 = os.path.join(W1, '재검수')   # 12/1 재검수: 책 단원 매핑 + 중등수학팀 유형-단원표로 후보를 좁혀 다시
W7 = os.path.join(W1, '전수의견')   # 12/12 전체 단원·유형 의견(책 단원→교과서 단원 매핑, Codex B Astra)
W3 = os.path.join(W1, '3차')   # 3차(재검수): 그림(캡처)까지 보고 성취기준표·절대등급 규칙으로 다시
# 교육과정 문서 + 교과서 단원: 대단원(학년+대단원 4자리) → 쓸 수 있는 성취기준 (형순 님: 학년·단원이 딱 나뉨)
def _r(a, b, c): return [f'9수0{a}-{i:02d}' for i in range(b, c + 1)]
ALLOWED = {'1001': _r(1, 1, 2), '1002': _r(1, 3, 5), '1003': _r(2, 1, 4), '1004': _r(2, 5, 7), '1005': _r(3, 1, 4), '1006': _r(3, 5, 6),
           '1007': _r(3, 7, 8), '1008': _r(4, 1, 4), '2001': _r(1, 6, 6), '2002': _r(2, 8, 10), '2003': _r(2, 11, 13), '2004': _r(2, 14, 18),
           '2005': _r(3, 9, 10), '2006': _r(3, 11, 11), '2007': _r(3, 12, 15), '2008': _r(4, 5, 6), '3001': _r(1, 7, 10), '3002': _r(2, 19, 19),
           '3003': _r(2, 20, 20), '3004': _r(2, 21, 22), '3005': _r(3, 16, 17), '3006': _r(3, 18, 19), '3007': _r(4, 7, 9)}
FIXED_ACH = {'300701': '9수04-07', '300702': '9수04-08', '300703': '9수04-09'}   # 산포도·상자그림·산점도
def file_scope(name):
    """시험지 이름 → (학년, 허용 대단원 set 또는 None=학년만). 형순 님(11/27): 파일명에 단원이 있으면 그 대단원 안, 학년도 안 바뀜"""
    n = str(name); m = re.match(r'중(\d)(?:-(\d))?', n)
    if not m: return None, None
    g, t = m.group(1), m.group(2)
    for pat in (r'해결해요추가_(\d+)_\d+단원', r'_(\d+)-\d+단원', r'_(\d+)단원'):
        mm = re.search(pat, n)
        if mm: return g, {f'{int(mm.group(1)):02d}'}
    if t: return g, ({'01', '02', '03', '04'} if t == '1' else {'05', '06', '07', '08'})
    return g, None
def unit_ok(name, code):
    g, b = file_scope(name); c = str(code)
    if g is None or len(c) < 14: return True
    return c[10] == g and (b is None or c[12:14] in b)
def allowed(unit_code): return ALLOWED.get(str(unit_code)[10:14], [])
def no_low(name): return '절대등급' in str(name)   # 형순 님: 절대등급에는 '하' 난이도 없음
REVIEW = os.path.join(ROOT, '메타검토.xlsx')
safe = lambda s: re.sub(r'[\\/:*"<>|?]', '_', str(s or '')).strip()
LIMIT = re.compile(r'usage limit|rate limit|quota|limit reached|session limit|weekly limit|hit your limit|사용 한도|429', re.I)
def reset_wait(text):
    """'resets 7:50pm' 같은 문구 → 기다릴 초(없으면 None)"""
    m = None
    for m in re.finditer(r'resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)', text, re.I): pass
    if not m: return None
    h, mi = int(m.group(1)) % 12 + (12 if m.group(3).lower() == 'pm' else 0), int(m.group(2) or 0)
    now = datetime.datetime.now(); t = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    if t <= now: t += datetime.timedelta(days=1)
    return (t - now).total_seconds() + 180
FILES = {'item': '1. 문항 정보', 'unit': '2. 단원 매핑정보', 'type': '3. 유형 매핑정보', 'ach': '4. 성취기준 매핑정보',
         'dom': '5. 내용영역', 'comp': '6. 교과역량'}
LV = {1: '최하', 2: '하', 3: '중', 4: '상', 5: '최상'}; LV_R = {'하': 2, '중': 3, '상': 4}
# 리스트 No 1~37 (형순 님: 41행(No 38)부터 난이도 봄 → 그 앞은 전부 난이도 확인)
NO1_37 = """중1-1_수매씽유형_워크북_1-01단원 중1-1_수매씽유형_워크북_1-02단원 중1-1_수매씽유형_워크북_2-03단원 중1-1_수매씽유형_워크북_2-04단원
중1-1_수매씽유형_워크북_3-05단원 중1-1_수매씽유형_워크북_3-06단원 중1-1_수매씽유형_워크북_3-07단원 중1-1_수매씽유형_워크북_4-08단원
중1-1_수매씽유형_유형북_1-01단원 중1-1_수매씽유형_유형북_1-02단원 중1-1_수매씽유형_유형북_2-03단원 중1-1_수매씽유형_유형북_2-04단원
중1-1_수매씽유형_유형북_3-05단원 중1-1_수매씽유형_유형북_3-06단원 중1-1_수매씽유형_유형북_3-07단원 중1-1_수매씽유형_유형북_4-08단원
중1-1_절대등급_1-01단원 중1-1_절대등급_1-02단원 중1-1_절대등급_2-03단원 중1-1_절대등급_2-04단원 중1-1_절대등급_3-05단원
중1-1_절대등급_3-06단원 중1-1_절대등급_3-07단원 중1-1_절대등급_4-08단원 중1-1_절대등급_4-09단원
중1-1_수매씽개념_개념북_1-01단원 중1-1_수매씽개념_개념북_2-02단원 중1-1_수매씽개념_개념북_2-03단원 중1-1_수매씽개념_개념북_3-04단원
중1-1_수매씽개념_개념북_3-05단원 중1-1_수매씽개념_개념북_4-06단원 중1-1_수매씽개념_개념북_4-07단원 중1-1_수매씽개념_워크북_교과서쏙빼온문제
중1-1_수매씽개념_워크북_1-01단원 중1-1_수매씽개념_워크북_2-02단원 중1-1_수매씽개념_워크북_2-03단원 중1-1_수매씽개념_워크북_3-04단원""".split()

def load(p, d=None):
    try: return json.load(open(p, encoding='utf-8-sig'))
    except Exception: return d
def save(p, v):
    tmp = p + '.tmp'; json.dump(v, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); os.replace(tmp, p)
def tag(model): return safe(model or '기본')

# ───────── 메타 파일 읽기 ─────────
def meta_path(k):
    fs = [f for f in glob.glob(os.path.join(META_DIR, '*.xlsx')) if os.path.basename(f).startswith(FILES[k])]
    if not fs: sys.exit(f'메타 파일을 못 찾음: {META_DIR}\\{FILES[k]}*.xlsx  (--메타폴더 로 지정)')
    return fs[0]
def sheet_rows(k, sheet=0):
    wb = openpyxl.load_workbook(meta_path(k), read_only=True)
    out = [r for i, r in enumerate(wb.worksheets[sheet].iter_rows(values_only=True)) if i >= 2 and r and r[0] is not None]
    wb.close(); return out

_M = None
def META():
    global _M
    if _M: return _M
    cache = os.path.join(W1, '메타캐시.json')
    sig = [os.path.getmtime(meta_path(k)) for k in FILES]
    c = load(cache)
    if c and c.get('sig') == sig: _M = c; return _M
    print('메타 파일 읽는 중(1~2분)…')
    M = {'sig': sig}
    M['item'] = {str(r[5]): list(r) for r in sheet_rows('item')}
    M['unit'] = {str(r[0]): list(r) for r in sheet_rows('unit')}
    M['type'] = {str(r[0]): list(r) for r in sheet_rows('type')}
    M['ach'] = {str(r[0]): list(r) for r in sheet_rows('ach')}
    M['dom'] = {str(r[0]): list(r) for r in sheet_rows('dom')}
    M['unitref'] = {r[16]: list(r) for r in sheet_rows('unit', 1)}
    M['achref'] = {r[13]: list(r) for r in sheet_rows('ach', 1) if r[13]}
    os.makedirs(W1, exist_ok=True); json.dump(M, open(cache, 'w', encoding='utf-8'), ensure_ascii=False); _M = M
    return M

def catalogs(M):
    """유형 목록(받은 파일에 중학 유형 참고표가 없어 실제 매핑에서 만듦)·단원/성취기준 사용 빈도"""
    tname, t2u, u2a = {}, collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    for i, t in M['type'].items():
        u = M['unit'].get(i); a = M['ach'].get(i)
        tname[t[1]] = t[2]
        if u: t2u[t[1]][u[1]] += 1
        if u and a: u2a[u[1]][a[15]] += 1
    return tname, t2u, u2a
def uname(M, code):
    r = M['unitref'].get(code)
    return f'{r[9]} > {r[11]}' if r else '?'
def big(code): return str(code)[:14]   # 22MMAT0KOK + 학년 + 학기 + 대단원

# ───────── 문항 글자(items.json) ─────────
def h2t(h):
    if h is None: return ''
    if isinstance(h, list): return '\n'.join(h2t(x) for x in h)
    if isinstance(h, dict):
        for k in ('html', 'content', 'text', 'value', 'body', 'choiceHtml'):
            if k in h: return h2t(h[k])
        return ''
    h = str(h)
    h = re.sub(r'<img[^>]*>', ' [그림] ', h)
    h = re.sub(r'</t[dh]>', ' | ', h, flags=re.I)
    h = re.sub(r'<br\s*/?>|</p>|</div>|</li>|</tr>|</d-question>|</table>', '\n', h, flags=re.I)
    h = html.unescape(re.sub(r'<[^>]+>', '', h))
    return re.sub(r'[ \t ]+', ' ', re.sub(r'\n\s*\n+', '\n', h)).strip()
def cut(s, n): s = str(s or '').strip(); return s if len(s) <= n else s[:n] + '…'

def folders_for(name):
    dirs = [f for f in os.listdir(ROOT) if os.path.isdir(os.path.join(ROOT, f)) and re.match(r'\d+_', f)]
    hit = [f for f in dirs if f.split('_', 1)[1] == name]
    return hit or [f for f in dirs if f.split('_', 1)[1].startswith(name + '_') and re.search(r'_\d+부$', f)]

def contents(name):
    out = {}
    for f in folders_for(name):
        j = load(os.path.join(ROOT, f, 'items.json')) or {}
        pas = {}
        for p in j.get('passages') or []:
            d = p.get('data') if isinstance(p, dict) and isinstance(p.get('data'), dict) else (p if isinstance(p, dict) else {})
            c = d.get('content') if isinstance(d.get('content'), dict) else d
            pas[str(d.get('passageKey') or (p.get('passageKey') if isinstance(p, dict) else '') or '')] = h2t(c.get('passageHtml') or '') or c.get('promptText') or ''
        for it in j.get('items') or []:
            d = it.get('data') or {}; c = d.get('content') or {}
            q = h2t(c.get('questionHtml')) or c.get('promptText') or ''
            ch = h2t(c.get('choices'))
            if ch and ch[:20] not in q: q += '\n' + ch
            if d.get('passageKey') and pas.get(str(d['passageKey'])): q = '[지문] ' + cut(pas[str(d['passageKey'])], 500) + '\n' + q
            out[str(it.get('itemId'))] = {'no': str(it.get('no')), 'folder': f, '문제': cut(q, 1300),
                                          '정답': cut(c.get('answerText') or h2t(c.get('correctHtml')), 250),
                                          '풀이': cut(c.get('explanationText') or h2t(c.get('explanationHtml')), 700)}
    return out

def by_file(M):
    g = collections.defaultdict(list)
    for i, r in M['item'].items(): g[str(r[4])[:-4] if str(r[4]).lower().endswith('.hml') else str(r[4])].append(i)
    return g

def series(name):
    s = re.sub(r'^중\d(-\d)?_', '', name)
    return re.sub(r'_\d+회$', '', re.sub(r'_[^_]*단원.*$|_교과서.*$|_부록$|_전단원.*$', '', s))

# ───────── 점검(규칙, AI 없음) ─────────
def cmd_점검(a):
    M = META(); tname, t2u, u2a = catalogs(M); g = by_file(M)
    rows = []
    for i, r in M['item'].items():
        u, t, ac, dm = M['unit'][i], M['type'][i], M['ach'][i], M['dom'][i]
        f = str(r[4])[:-4]
        if not str(u[1]).startswith('22MMA'): rows.append([f, i, '단원', u[1], '중학 단원코드가 아님'])
        mu = t2u[t[1]].most_common(1)[0][0]
        if big(mu) != big(u[1]): rows.append([f, i, '유형', f'{t[1]} {t[2]}', f'유형이 주로 쓰이는 대단원({uname(M, mu)})과 문항 단원({uname(M, u[1])})이 다름'])
        if ac[9] != dm[9]: rows.append([f, i, '내용영역', dm[9], f'성취기준 {ac[15]}({ac[9]})과 영역이 다름'])
        if not str(ac[15]).startswith('9수'): rows.append([f, i, '성취기준', ac[15], '중학(9수) 성취기준이 아님'])
        if r[6] in (1, 5): rows.append([f, i, '난이도', LV.get(r[6]), '상·중·하가 아님'])
    p = os.path.join(ROOT, '메타_규칙점검.csv')
    with open(p, 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.writer(fh); w.writerow(['파일', '문항ID', '항목', '현재 값', '내용']); w.writerows(rows)
    print(f'규칙 점검 {len(rows)}건 → {p}')
    miss = [(n, len(ids)) for n, ids in sorted(g.items()) if not folders_for(n)]
    part = []
    for n, ids in sorted(g.items()):
        if not folders_for(n): continue
        c = contents(n); lack = [i for i in ids if i not in c]
        if lack: part.append((n, len(lack), len(ids)))
    q = os.path.join(ROOT, '메타_내용없음.txt')
    with open(q, 'w', encoding='utf-8') as fh:
        fh.write('# HML_DOWNLOAD에 폴더가 없는 시험지 → CMS에서 미수집받기(메타) 즐겨찾기로 받기\n')
        for n, k in miss: fh.write(f'{n}\t{k}문항\n')
        fh.write('\n# 폴더는 있는데 일부 문항 내용이 없는 시험지(문항ID가 바뀌었을 수 있음)\n')
        for n, k, t in part: fh.write(f'{n}\t{k}/{t}문항 없음\n')
    print(f'내용 없는 시험지 {len(miss)}개({sum(k for _, k in miss)}문항), 일부 없음 {len(part)}개 → {q}')

# ───────── 준비 ─────────
AGENTS = r"""# 메타정보 확인 (Codex 작업 지시)

묶음 파일(묶음_NN.json)의 문항마다 메타정보가 맞는지 판단하고, 결과를 `결과/묶음_NN.<모델>.json`에 저장한다.

## 규칙
- 이 폴더의 파일만 읽고, 쓰는 파일은 `결과/묶음_NN.<모델>.json` 하나뿐이다. 인터넷 접속 금지.
- 각 칸은 반드시 묶음 파일의 `후보` 목록에 있는 코드 중에서 고른다. 지어내지 않는다.
- 맞으면 현재 값을 그대로 적는다(바꿀 때만 바꾼다). 애매하면 현재 값을 두고 확신도를 낮게.

## 판단 기준
- **단원(중단원)**: 가장 중요한 항목이다. 꼼꼼히 본다. 문항이 *최종적으로 묻는 것*이 어느 중단원 개념인지로 정한다. 풀이 중에 잠깐 쓰는 개념이나 낱말에 끌리지 않는다.
  - 예) 최소공배수를 구하는 문항인데 '서로소'라는 말이 나와도 → 최소공배수(최대공약수와 최소공배수 단원). '서로소' 때문에 최대공약수로 하면 틀림.
  - 예) 수직선 위에 수를 나타내기, 수직선에서 점이 나타내는 수 → '정수와 유리수'(개념). 대소 관계·덧셈 단원이 아님.
  - 단원코드는 **교과서(22개정) 단원 체계** 기준이다. 교재(시리즈)의 목차·단원 구성은 교과서와 다를 수 있으니, 교재 단원 이름이나 같은 시험지의 다른 문항에 끌리지 말고 그 개념이 *교과서에서* 속한 중단원을 고른다. 그래서 같은 학년의 다른 대단원이 맞을 수도 있다.
  - 예) 교재에서는 소인수분해 단원에 있는 서로소·기약분수 문제라도, 교과서에서 서로소는 '최대공약수' 중단원 → 최대공약수.
- **유형**: 현재 유형이 문항 내용과 *적당히 비슷하면 그대로 둔다*. 문항과 동떨어졌거나 단원과 짝이 안 맞을 때만 바꾼다(단원을 바꿨으면 그 단원의 유형으로).
- **성취기준**: 문항 내용에 맞는 성취기준. 단원과 영역이 어긋나면 틀린 것(예: 좌표평면 단원 문항에 9수01-05 수와 연산).
- **난이도**(`난이도대상`이 true인 문항만): 상·중·하 셋 중 하나. 복잡하게 보지 않는다. 한 단계 차이(하↔중, 중↔상)는 괜찮으니, **하↔상처럼 두 단계가 어긋난 것**만 신경 쓴다.
  - 하: 개념을 바로 적용, 한두 단계 계산, 기본 확인 문제
  - 중: 여러 단계, 개념 두 개 이상 결합, 조건을 해석해야 하는 문제, 기본 서술형
  - 상: 응용·추론이 필요하거나 함정이 있는 문제, 교재의 고난도/최고수준 코너 수준
  - 묶음의 `난이도참고`(같은 시리즈에서 편집자가 확인한 비율·예시)에 맞춰 판단한다. 현재 '최하'는 '하'로 본다.

## 저장 형식
```json
{"items": {"<문항ID>": {"단원": "22MMAT0KOK1001030000", "유형": "MA123400", "성취기준": "9수01-02", "난이도": "중", "확신도": 0.8, "이유": "최소공배수를 구하는 문제"}}}
```
- 난이도대상이 아니면 "난이도"는 빼도 된다. "이유"는 바꾼 칸이 있을 때만 짧게(30자 안팎).
- 확신도: 바꾼 칸에 대한 확신(0~1). 바꾼 칸이 없으면 1.
- 문항을 처리할 때마다 파일을 덮어써서 중간 결과가 남게 한다. 이미 들어 있는 문항은 건너뛴다.
"""
AGENTS2 = r"""# 메타정보 2차 검증 (Codex 작업 지시)

1차 AI가 낸 수정 제안을 **비판적으로 다시 검증**한다. 사람은 이 2차 결과를 보고 최종 확인하므로, 틀린 제안이 사람에게 넘어가지 않게 꼼꼼히 본다.
묶음 파일(묶음_NN.json)의 문항마다 `현재`(받은 메타), `1차`(1차 AI 제안과 이유)가 있다. 최종 값을 정해 `결과/묶음_NN.<모델>.json`에 저장한다.

## 규칙
- 이 폴더의 파일만 읽고, 쓰는 파일은 `결과/묶음_NN.<모델>.json` 하나뿐. 인터넷 접속 금지.
- 각 칸은 `후보` 목록의 코드에서만 고른다.
- 1차 제안에 끌리지 말고 문제·정답·풀이를 직접 읽고 판단한다. 1차가 맞으면 1차 값, 1차가 틀렸으면 현재 값(또는 더 맞는 후보).

## 판단 기준 (1차와 같음, 편집자 기준)
- **단원**: 가장 중요. 단원코드는 **교과서(22개정) 단원 체계** 기준이다. 교재 목차·대단원 구성은 교과서와 다를 수 있으니 교재 단원명·같은 시험지 다른 문항에 끌리지 않는다. 문항이 *최종적으로 묻는 것*이 교과서의 어느 중단원 개념인지로 정한다.
  - 예) 최소공배수를 구하는 문항에 '서로소'가 나와도 → 최소공배수. 수직선 위에 수 나타내기 → 정수와 유리수. 서로소·기약분수 자체를 묻는 문제 → 최대공약수.
- **유형**: 현재 유형이 문항과 적당히 비슷하면 그대로. 동떨어졌거나 단원과 짝이 안 맞을 때만 바꾼다.
- **성취기준**: 문항 내용·단원과 맞는지. 영역이 어긋나면 틀린 것.
- **난이도**(난이도대상만): 상·중·하. 한 단계 차이는 그대로 두고, 하↔상처럼 두 단계 어긋날 때만 바꾼다. `난이도참고` 비율을 참고.

## 저장 형식
```json
{"items": {"<문항ID>": {"단원": "...", "유형": "...", "성취기준": "...", "난이도": "중", "판정": "동의|일부동의|되돌림", "확신도": 0.9, "이유": "30자 안팎"}}}
```
- 판정: 1차 제안을 모두 받아들이면 동의, 일부만이면 일부동의, 모두 틀렸으면 되돌림.
- 문항을 처리할 때마다 파일을 덮어써서 중간 결과가 남게 한다. 이미 들어 있는 문항은 건너뛴다.
"""
ACH_TABLE = '\n'.join(f'  - {k[0]}학년 {k[2:]}대단원: {", ".join(v)}' for k, v in ALLOWED.items())
AGENTS3 = r"""# 메타정보 재검수(3차) (Codex 작업 지시)

이미 1차·2차 AI가 본 문항을 **그림까지 보고** 다시 최종 판단한다. 사람은 이 결과를 마지막으로 확인한다.
묶음 파일(묶음_NN.json)의 문항마다 `현재`(받은 메타), `앞선판단`(1차·2차 제안과 이유, 있을 때), `그림`(HML 캡처 파일 경로, 있을 때)이 있다.

## 규칙
- 이 폴더 파일과 `그림`에 적힌 이미지 파일만 읽는다. 쓰는 파일은 `결과/묶음_NN.<모델>.json` 하나뿐. 인터넷 금지.
- 문제에 `[그림]`이 있고 `그림` 경로가 있으면 **반드시 이미지를 열어 보고** 판단한다(그림.Q=문제, 그림.A=정답·풀이). 이미지 판정을 스크립트로 하지 않는다.
- 각 칸은 `후보` 목록의 코드에서만 고른다. 앞선 판단에 끌리지 말고 직접 판단한다.

## 판단 기준 (편집자 기준)
- **단원**: 가장 중요. **교과서(22개정) 단원 체계** 기준. 교재 목차·대단원 구성은 교과서와 다를 수 있다. 문항이 *최종적으로 묻는 것*이 교과서의 어느 중단원인지로 정한다.
  - 예) 최소공배수를 구하는 문항에 '서로소'가 나와도 → 최소공배수. 수직선 위에 수 나타내기 → 정수와 유리수. 서로소·기약분수 자체 → 최대공약수.
- **성취기준**: 교육과정에서 학년·대단원별로 딱 나뉜다. **고른 단원의 대단원에 해당하는 성취기준만** 쓴다(아래 표). 예) 9수02-08~10은 중2 2단원 식의 계산. 상자그림은 9수04-08.
__ACH__
- **유형**: 현재 유형이 문항과 적당히 비슷하면 그대로. 동떨어졌거나 단원과 짝이 안 맞을 때만 바꾼다.
- **난이도**(난이도대상만): 상·중·하. 한 단계 차이는 그대로, 하↔상처럼 두 단계 어긋날 때만 바꾼다. `난이도참고` 비율 참고.
  - `하불가`가 true인 문항(절대등급)은 **'하'를 쓰지 않는다** → 중 또는 상 중에서 고른다.

## 저장 형식
```json
{"items": {"<문항ID>": {"단원": "...", "유형": "...", "성취기준": "9수02-08", "난이도": "중", "그림봄": true, "확신도": 0.9, "이유": "30자 안팎"}}}
```
- 문항을 처리할 때마다 파일을 덮어써서 중간 결과가 남게 한다. 이미 들어 있는 문항은 건너뛴다.
""".replace('__ACH__', ACH_TABLE)

AGENTS4 = r"""# 메타정보 단원 다시 보기(4차) (Codex 작업 지시)

1~3차 AI가 단원을 바꾸자고 한 문항을 **편집자 기준으로 꼼꼼히 다시** 본다. 편집자가 보니 틀린 제안이 많았다. 사람은 이 결과를 바로 반영한다.
묶음 파일(묶음_NN.json)의 문항마다 `현재`(받은 메타), `앞선판단`(1~3차), `그림`(캡처 경로, 있을 때)이 있다.

## 규칙
- 이 폴더 파일과 `그림`의 이미지 파일만 읽는다. 쓰는 파일은 `결과/묶음_NN.<모델>.json` 하나뿐. 인터넷 금지.
- 문제에 `[그림]`이 있고 `그림` 경로가 있으면 반드시 이미지를 열어 본다.
- **단원은 `후보.단원`에서만** 고른다. 후보는 시험지 이름에 적힌 학년·대단원 안의 중단원뿐이다(대단원·학년은 절대 안 바뀜).
- 각 후보 단원에는 `예시`(편집자가 그 단원으로 둔 문항 앞부분)와 `유형`(그 단원에 쓰인 유형 이름)이 있다. **예시·유형과 비교해서** 정한다.
- **현재 단원을 기본으로 둔다.** 현재 단원이 문항과 분명히 안 맞을 때만 바꾼다. 앞선 판단은 틀린 게 많으니 그대로 따르지 않는다.

## 편집자가 고친 예 (같은 원리로)
- 삼각형에서 ∠A의 대변·대각 찾기 → 기본 도형과 작도 > 삼각형의 작도 (각의 뜻, 점·선·면, 삼각형의 내각 아님)
- 좌표평면 위 점과 x축·y축 사이 거리(기본 도형 단원 문제) → 기본 도형과 작도 > 각의 뜻과 성질 (점과 직선 사이 거리). 좌표평면 단원으로 옮기지 않음
- 주사위 두 개에서 '두 직선이 만날 확률' 같은 기본 확률 → 확률의 뜻 / 카드 두 장으로 짝수 만들기, 두 눈의 차가 3일 확률 → 확률의 성질
- 중3 곱셈 공식 단원의 근호 계산: (3√3-√2)², (3-3√3)(a+5√3) → 다항식의 곱셈(3), (4) / (2-√5)(a√5+6), 1/(√2+1) 같은 분모 유리화 → 다항식의 곱셈 (2). 제곱근과 실수 단원으로 옮기지 않음
- 인수분해 결과로 계수 구하기 → 다항식의 인수분해 (3), (4) (곱셈 단원 아님)
- 교재 목차가 교과서와 달라도, 시험지에 적힌 대단원 안에서 교과서 중단원으로 고른다.

## 다른 칸
- **유형**: 고른 단원과 짝이 맞게. 현재 유형이 고른 단원에 쓰이는 유형이고 적당히 비슷하면 그대로.
- **성취기준**: 고른 단원의 대단원 성취기준만(`후보.성취기준`).

## 저장 형식
```json
{"items": {"<문항ID>": {"단원": "...", "유형": "...", "성취기준": "9수02-08", "그림봄": true, "확신도": 0.9, "이유": "예시와 비교한 근거 30자 안팎"}}}
```
- 확신도는 엄격하게: 현재 단원이 틀렸다고 확실할 때만 0.8 이상.
- 문항을 처리할 때마다 파일을 덮어써서 중간 결과가 남게 한다. 이미 들어 있는 문항은 건너뛴다.
"""

AGENTS5 = r"""# 메타정보 교차 검수 (작업 지시, Codex·Claude 공통)

다른 AI가 고친 메타정보를 **독립적으로 검수**한다. 문항마다 `원래`(받은 값)와 `최종`(고친 값)이 있다. 둘 중 맞는 것, 둘 다 틀리면 후보에서 맞는 값을 고른다.
묶음 파일(묶음_NN.json)의 문항마다 문제·정답·풀이, `그림`(캡처 경로, 있을 때)이 있다.

## 규칙
- 이 폴더 파일과 `그림`의 이미지 파일만 읽는다. 쓰는 파일은 지시받은 결과 파일 하나뿐. 인터넷 금지. 질문하지 말고 끝까지 한다.
- 문제에 `[그림]`이 있고 `그림` 경로가 있으면 반드시 이미지를 열어 본다.
- 코드는 묶음의 `후보`에서만 고른다.

## 판단 기준 (편집자 기준)
- **단원**(가장 중요): 시험지 이름의 학년·대단원 안에서만(후보가 그 범위). 교과서(22개정) 중단원 기준. 후보 단원의 `예시`·`유형`과 비교한다.
  - 편집자가 고친 예: 삼각형에서 대변·대각 → 삼각형의 작도 / 좌표평면 위 점과 축 사이 거리(기본 도형 단원) → 각의 뜻과 성질 / 주사위로 두 직선이 만날 확률 → 확률의 뜻 / 카드로 짝수 만들기·두 눈의 차 → 확률의 성질 / (3√3-√2)² 같은 근호 곱셈 공식 → 다항식의 곱셈(3), (4), (2-√5)(a√5+6)·분모 유리화 → 다항식의 곱셈 (2) / 인수분해 결과로 계수 구하기 → 다항식의 인수분해 (3), (4) / 최소공배수 문제에 서로소가 나와도 → 최소공배수.
- **유형**: 단원과 짝이 맞고 적당히 비슷하면 통과.
- **성취기준**: 고른 단원의 대단원 성취기준만(후보 표). 상자그림 9수04-08, 산포도 9수04-07, 산점도 9수04-09.
- **난이도**: 상·중·하. 절대등급 시험지는 '하' 없음(중·상).

## 저장 형식
```json
{"items": {"<문항ID>": {"단원": "...", "유형": "...", "성취기준": "9수02-08", "난이도": "중", "그림봄": true, "확신도": 0.9, "이유": "최종이 틀렸으면 근거 30자 안팎"}}}
```
- 네 칸 모두 적는다(맞으면 `최종` 값 그대로).
- 문항을 처리할 때마다 파일을 덮어써서 중간 결과가 남게 한다. 이미 들어 있는 문항은 건너뛴다.
"""
AGENTS6 = r"""# 메타정보 재검수 (책 단원·유형표 기준) (Codex 작업 지시)

앞서 AI가 고친 메타정보에 틀린 것이 많았다(편집자 확인). 이번에는 **책 목차와 중등수학팀 유형표**로 후보를 좁혀 다시 정한다.
묶음 파일(묶음_NN.json)의 문항마다 문제·정답·풀이, `지금`(현재 값), `원래`(개발팀 값), `재검수이유`, `그림`(캡처 경로, 있을 때)이 있다.

## 규칙
- 이 폴더 파일과 `그림`의 이미지 파일만 읽는다. 쓰는 파일은 `결과/묶음_NN.<모델>.json` 하나뿐. 인터넷 금지. 질문하지 말고 끝까지 한다.
- 문제에 `[그림]`이 있고 `그림` 경로가 있으면 반드시 이미지를 열어 본다.
- **단원은 `후보.단원`에서만.** 후보는 이 시험지의 책 단원(`책단원`)에 해당하는 교과서(22개정) 중단원뿐이다.
- **유형은 고른 단원의 `유형` 목록에서만.** (중등수학팀 유형표에서 그 단원에 연결된 유형) 단원과 연결 안 된 유형, 초등 유형은 절대 안 됨.
  알맞은 유형이 딱 없으면 그 단원 목록에서 가장 가까운 것을 고른다(예: 삼각형의 대변·대각 → '삼각형의 작도' 단원의 유형 중 가장 가까운 것).
- **성취기준**: 고른 단원의 `성취기준` 목록에서만.
- `지금` 값이 후보 안에 있고 문항과 맞으면 그대로 둔다. `원래`·`지금`이 둘 다 틀렸으면 후보에서 고른다.

## 저장 형식
```json
{"items": {"<문항ID>": {"단원": "22MMAT0KOK...", "유형": "MA......", "성취기준": "9수02-08", "그림봄": true, "확신도": 0.9, "이유": "근거 30자 안팎"}}}
```
- 코드만 적는다(이름 말고). 문항을 처리할 때마다 파일을 덮어써서 중간 결과가 남게 한다. 이미 들어 있는 문항은 건너뛴다.
"""
PROMPT = "AGENTS.md 지시대로 묶음_{n:02d}.json 의 모든 문항을 판단해 결과/묶음_{n:02d}.{t}.json 에 저장하세요. 이미 있는 문항은 건너뛰세요."

def pick(a, g):
    names = []
    for x in a.시험지:
        if x.lower() in ('no1-37', '1-37'): names += NO1_37
        elif x in ('전체', 'all'): names += sorted(g)
        else: names += [n for n in sorted(g) if x in n]
    return list(dict.fromkeys(n for n in names if n in g))

def diff_ref(M, g, ser, tname):
    """같은 시리즈 중 편집자가 확인한 시험지(No 38~)의 난이도 비율 + 예시 몇 개"""
    cnt = collections.Counter(); ex = {'하': [], '중': [], '상': []}
    for n, ids in g.items():
        if n in NO1_37 or series(n) != ser: continue
        for i in ids: cnt[LV.get(M['item'][i][6])] += 1
    tot = sum(cnt.values())
    if not tot: return None
    rate = {k: f'{cnt[k] / tot:.0%}' for k in ('하', '중', '상')}
    for n, ids in sorted(g.items()):
        if n in NO1_37 or series(n) != ser or not folders_for(n): continue
        c = contents(n)
        for i in ids:
            lv = LV.get(M['item'][i][6]);
            if lv in ex and len(ex[lv]) < 2 and i in c: ex[lv].append({'난이도': lv, '문제': cut(c[i]['문제'], 350)})
        if all(len(v) >= 2 for v in ex.values()): break
    return {'시리즈': ser, '확인된 비율': rate, '예시': ex['하'] + ex['중'] + ex['상']}

def cmd_준비(a):
    if not a.시험지: sys.exit('예: python 메타검사.py 준비 No1-37   /  준비 전체  /  준비 중1-1_특급기출_부록')
    M = META(); tname, t2u, u2a = catalogs(M); g = by_file(M)
    os.makedirs(RES, exist_ok=True); os.makedirs(LOG, exist_ok=True)
    open(os.path.join(WORK, 'AGENTS.md'), 'w', encoding='utf-8').write(AGENTS)
    done = set()
    for f in glob.glob(os.path.join(WORK, '묶음_*.json')):
        for t in (load(f) or {}).get('items') or []: done.add(t['문항ID'])
    used = [int(m.group(1)) for f in glob.glob(os.path.join(WORK, '묶음_*.json')) for m in [re.search(r'묶음_(\d+)\.json$', f)] if m]
    n = max(used or [0]) + 1; made = []; nocont = []; refs = {}
    for name in pick(a, g):
        ids = [i for i in g[name] if i not in done]
        if not ids: continue
        c = contents(name)
        if not c: nocont.append(name); continue
        grades = {str(M['unit'][i][1])[:12] for i in ids}   # 교재 단원 구성이 교과서와 달라 대단원이 바뀔 수 있음 → 같은 학년 전체
        units = sorted(u for u in M['unitref'] if u[:12] in grades)
        types = sorted(t for t, cu in t2u.items() if any(u in units and k >= 2 for u, k in cu.items()) or any(M['type'][i][1] == t for i in ids))
        achs = sorted({ac for u in units for ac, k in u2a[u].items() if k >= 3} | {M['ach'][i][15] for i in ids})
        cand = {'단원': [{'코드': u, '이름': uname(M, u)} for u in units],
                '유형': [{'코드': t, '이름': tname[t], '주 단원': t2u[t].most_common(1)[0][0]} for t in types],
                '성취기준': [{'코드': x, '내용': (M['achref'].get(x) or [''] * 10)[9]} for x in achs]}
        isdiff = name in NO1_37
        if isdiff and series(name) not in refs: refs[series(name)] = diff_ref(M, g, series(name), tname)
        recs = []
        def order(i):
            no = (c.get(i) or {}).get('no') or ''
            m = re.match(r'(\d+)', no)
            return (int(m.group(1)) if m else 99999, no)
        for i in sorted(ids, key=order):
            if i not in c: continue
            r, u, t, ac = M['item'][i], M['unit'][i], M['type'][i], M['ach'][i]
            rec = {'문항ID': i, '번호': c[i]['no'], '문제': c[i]['문제'], '정답': c[i]['정답'], '풀이': c[i]['풀이'],
                   '현재': {'단원': u[1], '단원이름': uname(M, u[1]), '유형': t[1], '유형이름': t[2], '성취기준': ac[15]}}
            if isdiff: rec['난이도대상'] = True; rec['현재']['난이도'] = LV.get(r[6], r[6])
            recs.append(rec)
        for k in range(0, len(recs), a.크기):
            b = {'묶음': n, '시험지': name, '후보': cand, 'items': recs[k:k + a.크기]}
            if isdiff and refs.get(series(name)): b['난이도참고'] = refs[series(name)]
            save(os.path.join(WORK, f'묶음_{n:02d}.json'), b); made.append(n); n += 1
        lack = len([i for i in ids if i not in c])
        print(f'{name}: {len(recs)}문항' + (f' (내용 없음 {lack})' if lack else '') + (' · 난이도 대상' if isdiff else ''))
    if nocont: print(f'\nHML_DOWNLOAD에 폴더가 없어 건너뛴 시험지 {len(nocont)}개 → 미수집받기(메타)로 받은 뒤 다시 준비:', ', '.join(nocont[:8]), '…' if len(nocont) > 8 else '')
    if made: print(f'\n새 묶음 {len(made)}개: {made[0]}~{made[-1]}번\n다음: python 메타검사.py 실행 --B D:\\codex_B')
    else: print('새로 만든 묶음이 없습니다.')

def cmd_2차준비(a):
    t = tag(a.모델); os.makedirs(os.path.join(W2, '결과'), exist_ok=True); os.makedirs(os.path.join(W2, 'log'), exist_ok=True)
    open(os.path.join(W2, 'AGENTS.md'), 'w', encoding='utf-8').write(AGENTS2)
    done = set()
    for f in glob.glob(os.path.join(W2, '묶음_*.json')):
        for it in (load(f) or {}).get('items') or []: done.add(it['문항ID'])
    used = [int(m.group(1)) for f in glob.glob(os.path.join(W2, '묶음_*.json')) for m in [re.search(r'묶음_(\d+)\.json$', f)] if m]
    n = max(used or [0]) + 1; made = []; cnt = 0
    for f in sorted(glob.glob(os.path.join(W1, '묶음_*.json'))):
        b = load(f) or {}; r1 = (load(os.path.join(W1, '결과', f'묶음_{b.get("묶음", 0):02d}.{t}.json')) or {}).get('items') or {}
        recs = []
        for it in b.get('items') or []:
            i = it['문항ID']; v = r1.get(i)
            if not v or i in done: continue
            if not (a.전부 or changes(it, v)): continue
            x = dict(it); x['1차'] = {k: v.get(k) for k in ('단원', '유형', '성취기준', '난이도', '이유', '확신도') if v.get(k) is not None}
            recs.append(x)
        for k in range(0, len(recs), a.크기):
            nb = {kk: vv for kk, vv in b.items() if kk != 'items'}; nb['묶음'] = n; nb['items'] = recs[k:k + a.크기]
            save(os.path.join(W2, f'묶음_{n:02d}.json'), nb); made.append(n); n += 1
        cnt += len(recs)
    if made: print(f'2차 검증 {cnt}문항 · 묶음 {len(made)}개({made[0]}~{made[-1]})\n다음: python 메타검사.py 실행 --2차 --강도 xhigh --B D:\\codex_B')
    else: print('2차로 보낼 문항이 없습니다(1차 결과가 없거나 이미 준비됨).')

def cmd_3차준비(a):
    """재검수 대상: 1·2차에서 바꾸자고 한 문항 + 절대등급 '하' + 성취기준이 대단원 표 밖 (--전부: 모든 문항)"""
    M = META(); tname, t2u, u2a = catalogs(M); t = tag(a.모델)
    os.makedirs(os.path.join(W3, '결과'), exist_ok=True); os.makedirs(os.path.join(W3, 'log'), exist_ok=True)
    open(os.path.join(W3, 'AGENTS.md'), 'w', encoding='utf-8').write(AGENTS3)
    r1 = {}; r2 = {}
    for f in glob.glob(os.path.join(W1, '결과', f'묶음_*.{t}.json')): r1.update((load(f) or {}).get('items') or {})
    for f in glob.glob(os.path.join(W2, '결과', f'묶음_*.{t}.json')): r2.update((load(f) or {}).get('items') or {})
    done = set(); noimg = set()
    for f in glob.glob(os.path.join(W3, '묶음_*.json')):
        for it in (load(f) or {}).get('items') or []:
            done.add(it['문항ID'])
            if '[그림]' in (it.get('문제', '') + it.get('풀이', '')) and not it.get('그림'): noimg.add(it['문항ID'])
    if a.그림만: done -= noimg   # 그림 없이 본 문항만 다시(캡처받기 뒤)
    used = [int(m.group(1)) for f in glob.glob(os.path.join(W3, '묶음_*.json')) for m in [re.search(r'묶음_(\d+)\.json$', f)] if m]
    n = max(used or [0]) + 1; made = []; why = collections.Counter(); nimg = nnoimg = 0; capdir = {}
    for f in sorted(glob.glob(os.path.join(W1, '묶음_*.json'))):
        b = load(f) or {}; name = b.get('시험지'); recs = []
        if name not in capdir: capdir[name] = [os.path.join(ROOT, d, 'captures') for d in folders_for(name)]
        for it in b.get('items') or []:
            i = it['문항ID']
            if i in done or i not in M['item']: continue
            if a.그림만 and i not in noimg: continue
            v1, v2 = r1.get(i), r2.get(i)
            fin = changes(it, v2) if v2 else (changes(it, v1) if v1 else {})
            lv = LV.get(M['item'][i][6]); fu = fin.get('단원', it['현재']['단원']); fa = fin.get('성취기준', it['현재']['성취기준'])
            r = []
            if a.그림만: r.append('그림 다시')
            if a.전부: r.append('전부')
            if v1 and changes(it, v1): r.append('1·2차 제안')
            if no_low(name) and lv in ('하', '최하'): r.append('절대등급 하')
            if fa not in allowed(fu): r.append('성취기준 표 밖')
            if not r: continue
            for x in r: why[x] += 1
            x = dict(it); x['현재'] = dict(it['현재']); x['현재']['난이도'] = lv
            if no_low(name): x['난이도대상'] = True; x['하불가'] = True
            x['앞선판단'] = {k: {kk: vv for kk, vv in v.items() if kk in ('단원', '유형', '성취기준', '난이도', '판정', '이유')} for k, v in (('1차', v1), ('2차', v2)) if v}
            if '[그림]' in (it.get('문제', '') + it.get('풀이', '')):
                g = {}
                for d in capdir[name]:
                    for s_ in ('Q', 'A'):
                        pth = os.path.join(d, f'{i}_{s_}.png')
                        if os.path.exists(pth): g[s_] = pth
                if g: x['그림'] = g; nimg += 1
                else: nnoimg += 1
            if a.그림만 and not x.get('그림'): continue
            recs.append(x)
        if not recs: continue
        units = [c['코드'] for c in (b.get('후보') or {}).get('단원', [])]
        achs = sorted({ac for u in units for ac in allowed(u)})
        for k in range(0, len(recs), a.크기):
            nb = {kk: vv for kk, vv in b.items() if kk != 'items'}; nb['묶음'] = n; nb['items'] = recs[k:k + a.크기]
            nb['후보'] = dict(nb.get('후보') or {}); nb['후보']['성취기준'] = [{'코드': c, '내용': (M['achref'].get(c) or [''] * 10)[9]} for c in achs]
            if no_low(name) and '난이도참고' not in nb:
                nb['난이도참고'] = {'안내': '절대등급은 하가 없음. 중·상 중에서. 같은 시리즈에서 편집자가 확인한 중·상 문항과 비교'}
            save(os.path.join(W3, f'묶음_{n:02d}.json'), nb); made.append(n); n += 1
    tot = sum(len((load(os.path.join(W3, f'묶음_{m:02d}.json')) or {}).get('items') or []) for m in made)
    print(f'재검수 {tot}문항 · 묶음 {len(made)}개 · 이유별 {dict(why)} · 그림 붙임 {nimg} / 그림 필요한데 캡처 없음 {nnoimg}')
    if nnoimg: print('  → 캡처받기.bat을 돌린 뒤 메타검사_그림다시.bat(3차준비 --그림만)을 누르면 그 문항만 그림 보고 다시 봅니다.')
    if made: print('다음: python 메타검사.py 실행 --3차 --B D:\\codex_B')

def stage_results(t):
    """1·2·3차 결과(뒤 묶음이 이김)와 3차 문항 기록"""
    bn = lambda f: int((re.search(r'묶음_(\d+)', os.path.basename(f)) or [0, 0])[1])
    R = {}
    for k, W in (('1차', W1), ('2차', W2), ('3차', W3), ('4차', W4)):
        d = {}
        for f in sorted(glob.glob(os.path.join(W, '결과', f'묶음_*.{t}.json')), key=bn): d.update((load(f) or {}).get('items') or {})
        R[k] = d
    it3 = {}
    for f in sorted(glob.glob(os.path.join(W3, '묶음_*.json')), key=bn):
        for x in (load(f) or {}).get('items') or []: it3[x['문항ID']] = x
    return R, it3

def cmd_4차준비(a):
    """단원 다시 보기: 앞 단계가 단원을 바꾸자고 한 문항(시험지명 학년·대단원 안에서만, 단원별 예시 붙임)"""
    M = META(); tname, t2u, u2a = catalogs(M); t = tag(a.모델)
    os.makedirs(os.path.join(W4, '결과'), exist_ok=True); os.makedirs(os.path.join(W4, 'log'), exist_ok=True)
    open(os.path.join(W4, 'AGENTS.md'), 'w', encoding='utf-8').write(AGENTS4)
    R, it3 = stage_results(t); people = load(PEOPLE) or {}
    def last(it):
        i = it['문항ID']; base = it3.get(i, it)
        for k in ('3차', '2차', '1차'):
            v = R[k].get(i)
            if v: return changes(base if k == '3차' else it, v)
        return {}
    # 1) 단원별 예시: 어느 단계도 단원을 안 바꾼 문항 중 짧은 것
    ex = collections.defaultdict(list); B = []
    for f in sorted(glob.glob(os.path.join(W1, '묶음_*.json'))):
        b = load(f) or {}; B.append(b)
        for it in b.get('items') or []:
            u = it['현재']['단원']
            if len(ex[u]) >= 5 or '단원' in last(it): continue
            q = re.sub(r'\s+', ' ', it.get('문제', '')).strip()
            if 15 <= len(q) and (len(ex[u]) < 2 or '개념' in str(b.get('시험지')) or '유형' in str(b.get('시험지'))): ex[u].append(cut(q, 90))
    utypes = collections.defaultdict(collections.Counter)
    for tc, cu in t2u.items():
        for u, k in cu.items(): utypes[u][tc] += k
    done = set()
    for f in glob.glob(os.path.join(W4, '묶음_*.json')):
        for it in (load(f) or {}).get('items') or []: done.add(it['문항ID'])
    used = [int(m.group(1)) for f in glob.glob(os.path.join(W4, '묶음_*.json')) for m in [re.search(r'묶음_(\d+)\.json$', f)] if m]
    n = max(used or [0]) + 1; made = []; why = collections.Counter(); allunits = sorted(M['unitref'])
    for b in B:
        name = b.get('시험지'); recs = []
        scope = [u for u in allunits if unit_ok(name, u)]
        for it in b.get('items') or []:
            i = it['문항ID']
            if i in done or i in people or i not in M['item']: continue
            fin = last(it); r = []
            if a.전부: r.append('전부')
            if '단원' in fin: r.append('단원 제안' if unit_ok(name, fin['단원']) else '단원 제안(시험지 밖)')
            if not unit_ok(name, it['현재']['단원']): r.append('현재가 시험지 밖')
            if not r: continue
            for x in r: why[x] += 1
            x = dict(it3.get(i, it)); x['현재'] = dict(x['현재']); x.pop('난이도대상', None); x.pop('하불가', None)
            x['앞선판단'] = {k: {kk: vv for kk, vv in R[k][i].items() if kk in ('단원', '유형', '성취기준', '이유')} for k in ('1차', '2차', '3차') if R[k].get(i)}
            recs.append(x)
        if not recs: continue
        cu = scope or [c['코드'] for c in (b.get('후보') or {}).get('단원', [])]
        cand = {'단원': [{'코드': u, '이름': uname(M, u), '예시': ex.get(u, [])[:4],
                         '유형': [tname.get(tc, '?') for tc, _ in utypes[u].most_common(12)]} for u in cu]}
        types = sorted({tc for u in cu for tc, k in utypes[u].items() if k >= 2} | {x['현재']['유형'] for x in recs})
        cand['유형'] = [{'코드': tc, '이름': tname.get(tc, '?'), '주 단원': uname(M, t2u[tc].most_common(1)[0][0]) if t2u[tc] else ''} for tc in types]
        cand['성취기준'] = [{'코드': c, '내용': (M['achref'].get(c) or [''] * 10)[9]} for c in sorted({ac for u in cu for ac in allowed(u)})]
        step = a.크기 if a.크기 != 25 else 15   # 꼼꼼히: 기본 15문항씩
        for k in range(0, len(recs), step):
            nb = {'묶음': n, '시험지': name, '후보': cand, 'items': recs[k:k + step]}
            save(os.path.join(W4, f'묶음_{n:02d}.json'), nb); made.append(n); n += 1
    tot = sum(len((load(os.path.join(W4, f'묶음_{m:02d}.json')) or {}).get('items') or []) for m in made)
    print(f'단원 다시 보기 {tot}문항 · 묶음 {len(made)}개 · 이유별 {dict(why)} · 사람 정답 {len(people)}문항은 그대로 씀')
    print('다음: python 메타검사.py 실행 --4차 --B D:\\codex_B --강도 xhigh')

def review_final(path):
    """검토 파일(반영=O 줄) → {문항ID: {항목: 최종 값}}"""
    wb = openpyxl.load_workbook(path, read_only=True); out = collections.defaultdict(dict)
    for r in wb.worksheets[0].iter_rows(min_row=2, values_only=True):
        if str(r[0] or '').strip().upper() != 'O': continue
        v = str(r[6] or '').strip(); out[str(r[3])][r[4]] = v if r[4] == '난이도' else v.split(' ')[0]
    return out

def nlv(x): return {'최하': '하', '최상': '상'}.get(x, x)

def cmd_교차준비(a):
    """교차 검수 묶음: 고친 문항(--전부: 모든 문항)의 원래·최종 값 + 단원 후보(시험지 단원 안, 예시 붙임)"""
    M = META(); tname, t2u, u2a = catalogs(M)
    src = a.검토 or (os.path.join(ROOT, '메타_수정기록_1128.xlsx') if os.path.exists(os.path.join(ROOT, '메타_수정기록_1128.xlsx')) else REVIEW)
    fin = review_final(src); print('최종 값:', os.path.basename(src), f'{len(fin)}문항')
    os.makedirs(os.path.join(W5, '결과'), exist_ok=True); os.makedirs(os.path.join(W5, 'log'), exist_ok=True)
    for nm in ('AGENTS.md', 'CLAUDE.md'): open(os.path.join(W5, nm), 'w', encoding='utf-8').write(AGENTS5)
    _, it3 = stage_results(tag(a.모델))
    ex = collections.defaultdict(list); B = []
    for f in sorted(glob.glob(os.path.join(W1, '묶음_*.json'))):
        b = load(f) or {}; B.append(b)
        for it in b.get('items') or []:
            u = it['현재']['단원']; i = it['문항ID']
            if len(ex[u]) >= 4 or i in fin: continue
            q = re.sub(r'\s+', ' ', it.get('문제', '')).strip()
            if len(q) >= 15: ex[u].append(cut(q, 90))
    utypes = collections.defaultdict(collections.Counter)
    for tc, cu in t2u.items():
        for u, k in cu.items(): utypes[u][tc] += k
    if glob.glob(os.path.join(W5, '묶음_*.json')): sys.exit('교차 폴더에 묶음이 이미 있습니다(이어서 하려면 바로 실행).')
    n = 1; tot = 0; allunits = sorted(M['unitref'])
    for b in B:
        name = b.get('시험지'); recs = []
        for it in b.get('items') or []:
            i = it['문항ID']
            if i not in M['item'] or (i not in fin and not a.전부): continue
            x = dict(it3.get(i, it)); cur = dict(x['현재']); cur['난이도'] = nlv(LV.get(M['item'][i][6]))
            for k in ('난이도대상', '하불가', '앞선판단', '현재'): x.pop(k, None)
            f2 = dict(cur); f2.update(fin.get(i, {}))
            x['원래'] = {k: cur.get(k) for k in ('단원', '유형', '성취기준', '난이도')}
            x['최종'] = {k: f2.get(k) for k in ('단원', '유형', '성취기준', '난이도')}
            for d in (x['원래'], x['최종']):
                d['단원이름'] = uname(M, d['단원']); d['유형이름'] = tname.get(d['유형'], '?')
            recs.append(x)
        if not recs: continue
        cu = [u for u in allunits if unit_ok(name, u)]
        units = set(cu) | {x['최종']['단원'] for x in recs} | {x['원래']['단원'] for x in recs}
        cand = {'단원': [{'코드': u, '이름': uname(M, u), '예시': ex.get(u, [])[:3], '유형': [tname.get(tc, '?') for tc, _ in utypes[u].most_common(10)]} for u in sorted(units)]}
        types = sorted({tc for u in units for tc, k in utypes[u].items() if k >= 2} | {x[w]['유형'] for x in recs for w in ('원래', '최종')})
        cand['유형'] = [{'코드': tc, '이름': tname.get(tc, '?'), '주 단원': uname(M, t2u[tc].most_common(1)[0][0]) if t2u[tc] else ''} for tc in types]
        cand['성취기준'] = [{'코드': c, '내용': (M['achref'].get(c) or [''] * 10)[9]} for c in sorted({ac for u in units for ac in allowed(u)})]
        step = a.크기 if a.크기 != 25 else 15
        for k in range(0, len(recs), step):
            save(os.path.join(W5, f'묶음_{n:02d}.json'), {'묶음': n, '시험지': name, '후보': cand, 'items': recs[k:k + step]}); n += 1; tot += len(recs[k:k + step])
    print(f'교차 검수 {tot}문항 · 묶음 {n - 1}개')
    print('다음: python 메타검사.py 실행 --교차 --모델 gpt-6.1-sol --B D:\\codex_B   /   python 메타검사.py 실행 --교차 --엔진 claude --모델 claude-opus-5-5')

def cmd_교차정리(a):
    """최종(Terra)·Sol·Opus 세 판단을 칸마다 다수결 → 메타검토.xlsx(반영용, 이전 파일 백업) + 교차검수.xlsx(비교 기록)"""
    from openpyxl.styles import PatternFill, Font
    M = META(); tname, *_ = catalogs(M)
    judges = [x.strip() for x in a.심사.split(',') if x.strip()]   # 'a|b' = 같은 자리(a 결과 먼저, 없으면 b)
    R = {j: {} for j in judges}
    for j in judges:
        for m in reversed(j.split('|')):
            for f in glob.glob(os.path.join(W5, '결과', f'묶음_*.{tag(m.strip())}.json')): R[j].update((load(f) or {}).get('items') or {})
    def show(k, c):
        if k == '단원': return f'{c} {uname(M, c)}'
        if k == '유형': return f"{c} {tname.get(c, '?')}"
        return c or ''
    rec, newrev, cnt = [], [], collections.Counter(); nitem = 0; people = load(PEOPLE) or {}
    for f in sorted(glob.glob(os.path.join(W5, '묶음_*.json')), key=lambda f: int(re.search(r'묶음_(\d+)', f).group(1))):
        b = load(f) or {}; cand = b.get('후보') or {}
        ok = {'단원': {x['코드'] for x in cand.get('단원', [])}, '유형': {x['코드'] for x in cand.get('유형', [])}, '성취기준': {x['코드'] for x in cand.get('성취기준', [])}, '난이도': {'상', '중', '하'}}
        for it in b.get('items') or []:
            i = it['문항ID']; orig, fin = it['원래'], it['최종']; got = {j: R[j].get(i) for j in judges}
            judged = any(got.values()); nitem += judged; tops, sts, vss = {}, {}, {}
            for k in ('단원', '유형', '성취기준', '난이도'):
                vs = {}
                for j, v in got.items():
                    if not v: continue
                    x = str(v.get(k) or fin[k]).strip(); x = nlv(x) if k == '난이도' else x.split(' ')[0]
                    ju = str(v.get('단원') or fin['단원']).split(' ')[0]
                    if x not in ok[k] or (k == '단원' and not unit_ok(b.get('시험지'), x)) or (k == '성취기준' and x not in allowed(ju)):
                        x = fin[k]   # 후보 밖·시험지 단원 밖·대단원 밖 성취기준은 무시
                    vs[j] = x
                votes = collections.Counter([fin[k]] + list(vs.values()))
                top, nv = votes.most_common(1)[0]
                if not vs: top, st = fin[k], '검수 없음(최종 유지)'
                elif nv < 2: top, st = fin[k], '갈림(최종 유지)'
                elif all(v == fin[k] for v in vs.values()): st = '모두 같음'
                elif top == fin[k]: st = '다수 = 최종'
                else: st = '다수가 바꿈'
                if k in (people.get(i) or {}): top, st = people[i][k], '사람 정답'
                if no_low(b.get('시험지')) and k == '난이도' and top == '하': top = '중'
                tops[k], sts[k], vss[k] = top, st, vs
            if tops['성취기준'] not in allowed(tops['단원']):   # 단원이 바뀌면 성취기준도 그 대단원 안으로
                c = [x for x in list(vss['성취기준'].values()) + [fin['성취기준']] if x in allowed(tops['단원'])] or allowed(tops['단원'])
                if c: tops['성취기준'] = c[0]; sts['성취기준'] = '규칙(대단원 성취기준)'
            for k in ('단원', '유형', '성취기준', '난이도'):
                top, st, vs = tops[k], sts[k], vss[k]
                cnt[(k, st)] += 1
                if st != '모두 같음':
                    rec.append([st, b.get('시험지'), it['번호'], i, k, show(k, orig[k]), show(k, fin[k])] + [show(k, vs.get(j, '')) for j in judges] + [show(k, top)] +
                               [(got[j] or {}).get('이유', '') for j in judges] + [cut(it.get('문제', '').replace('\n', ' '), 120), f'https://itemcms.dongahub.com/item/all/detail.donga?itemId={i}'])
                if top != orig[k]:
                    newrev.append(['O', b.get('시험지'), it['번호'], i, k, show(k, orig[k]), show(k, top), show(k, fin[k]), st, 1.0, '교차 검수 다수결', cut(it.get('문제', '').replace('\n', ' '), 160), '', orig[k], 0, ''])
    if not nitem: sys.exit('교차 검수 결과가 아직 없습니다.')
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = '다른 판단'
    ws.append(['상태', '시험지', '번호', '문항ID', '항목', '원래', '최종(Terra)'] + [f'{j}' for j in judges] + ['다수결(반영)'] + [f'{j} 이유' for j in judges] + ['문제 앞부분', 'CMS'])
    order = {'다수가 바꿈': 0, '갈림(최종 유지)': 1, '다수 = 최종': 2}
    for r in sorted(rec, key=lambda r: (order.get(r[0], 9), r[1] or '', r[3])): ws.append(r)
    for c in ws[1]: c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor='DDEBF7')
    fill = {'다수가 바꿈': 'FCE4D6', '갈림(최종 유지)': 'FFF2CC'}
    for row in ws.iter_rows(min_row=2):
        if row[0].value in fill:
            for c in row: c.fill = PatternFill('solid', fgColor=fill[row[0].value])
    ws.freeze_panes = 'B2'; ws.auto_filter.ref = ws.dimensions
    s = wb.create_sheet('요약'); s.append(['검수한 문항', nitem]); s.append(['심사', ', '.join(['최종(Terra)'] + judges)]); s.append([])
    s.append(['항목', '상태', '칸 수'])
    for (k, st), v in sorted(cnt.items()): s.append([k, st, v])
    s.append([]); s.append(['뜻', '다수가 바꿈 = Sol·Opus 등 둘 이상이 최종과 다른 같은 값 → 그 값으로 반영 / 갈림 = 셋이 다 다름 → 최종 유지(나중에 확인)'])
    out = os.path.join(ROOT, f'교차검수_{datetime.datetime.now():%m%d_%H%M}.xlsx'); wb.save(out)
    if os.path.exists(REVIEW): shutil.copy2(REVIEW, REVIEW.replace('.xlsx', f'_교차전_{datetime.datetime.now():%m%d_%H%M}.xlsx'))
    wr = openpyxl.Workbook(); w = wr.active; w.title = '검토'
    w.append(['반영(O/X)', '시험지', '번호', '문항ID', '항목', '현재', '최종 제안(고쳐도 됨)', '1차 제안', '판정(최종 단계)', '확신도', '이유', '문제 앞부분', 'CMS', '_현재코드', '확인 순서', '단원 패턴'])
    for r in newrev: w.append(r)
    wr.save(REVIEW)
    print('교차 검수 ' + f'{nitem}문항 · ' + ', '.join(f'{k} {st} {v}' for (k, st), v in sorted(cnt.items()) if st != '모두 같음'))
    print(f'비교 기록 → {out}')
    print(f'반영할 줄 {len(newrev)}개(원래와 다른 최종 값) → {REVIEW}  (다음: 메타검사_반영.bat)')

# ───────── 12/1 재검수: 책 단원 매핑 + 중등수학팀 유형-단원표 ─────────
def _bm():
    sys.path.insert(0, ROOT); import 책단원매핑 as BM; return BM
HS_FIX = {'MA175900': 'MA143700', 'MA194600': 'MA144900'}   # 12/17 형순 님: 고등 유형 금지(미정계수법→항등식의 뜻, 거리로 도형 넓이→좌표평면 위의 점의 좌표)
def _tu():
    T = load(os.path.join(ROOT, '유형단원표.json')) or sys.exit('유형단원표.json 이 없습니다.')
    return {k: v for k, v in T['단원'].items() if k not in HS_FIX}
def cur_from(M, i):
    return {'단원': str(M['unit'][i][1]) if i in M['unit'] else '', '유형': str(M['type'][i][1]) if i in M['type'] else '',
            '성취기준': str(M['ach'][i][15]) if i in M['ach'] else '', '난이도': nlv(LV.get(M['item'][i][6]))}
def scope_units(name):
    BM = _bm(); b = BM.book_unit(name)
    allu = sorted(_META_UNITS())
    if b: return [u for u in allu if BM.code5(u) in set(b[1])], b[0]
    return [u for u in allu if unit_ok(name, u)], '(시험지 대단원)'
def _META_UNITS(): return META()['unitref']

def cmd_재검수준비(a):
    M = META(); tname, t2u, u2a = catalogs(M); TU = _tu()
    tgt = load(os.path.join(ROOT, '재검수대상_1201.json')) or sys.exit('재검수대상_1201.json 이 없습니다.')
    people = load(PEOPLE) or {}
    cur_rev = a.검토 or REVIEW
    keep = os.path.join(ROOT, '메타_수정기록_1316.xlsx')
    if not os.path.exists(keep): shutil.copy2(cur_rev, keep); print('지금 수정 기록 보관 →', os.path.basename(keep))
    fin = review_final(keep)
    if glob.glob(os.path.join(W6, '묶음_*.json')): sys.exit('재검수 폴더에 묶음이 이미 있습니다(이어서 하려면 바로 실행).')
    os.makedirs(os.path.join(W6, '결과'), exist_ok=True); os.makedirs(os.path.join(W6, 'log'), exist_ok=True)
    open(os.path.join(W6, 'AGENTS.md'), 'w', encoding='utf-8').write(AGENTS6)
    _, it3 = stage_results(tag('gpt-6.1-terra'))
    base = {}
    for f in sorted(glob.glob(os.path.join(W1, '묶음_*.json'))):
        for it in (load(f) or {}).get('items') or []: base.setdefault(it['문항ID'], it)
    G = by_file(M); n = 1; tot = 0; miss = []
    for name in sorted(G):
        ids = [i for i in G[name] if i in tgt and i not in people]
        if not ids: continue
        units, bname = scope_units(name); txt = None; recs = []
        for i in ids:
            x = it3.get(i) or base.get(i)
            if not x:
                txt = txt if txt is not None else contents(name)
                c = txt.get(i)
                if not c: miss.append(i); continue
                x = {'문항ID': i, '번호': c['no'], '문제': c['문제'], '정답': c['정답'], '풀이': c['풀이']}
            x = {k: v for k, v in x.items() if k not in ('현재', '난이도대상', '하불가', '앞선판단', '원래', '최종')}
            o = cur_from(M, i); now = dict(o); now.update(fin.get(i, {}))
            x['원래'] = {k: o[k] for k in ('단원', '유형', '성취기준')}
            x['지금'] = {k: now[k] for k in ('단원', '유형', '성취기준')}
            for d in (x['원래'], x['지금']): d['단원이름'] = uname(M, d['단원']); d['유형이름'] = tname.get(d['유형'], '?')
            x['재검수이유'] = sorted(set(tgt[i])); recs.append(x)
        if not recs: continue
        cand = {'책단원': bname, '단원': []}
        for u in units:
            ts = [tc for tc in sorted(tname) if u in (TU.get(tc) or [])]
            cand['단원'].append({'코드': u, '이름': uname(M, u), '유형': [{'코드': tc, '이름': tname[tc]} for tc in ts],
                                '성취기준': [{'코드': c, '내용': (M['achref'].get(c) or [''] * 10)[9]} for c in allowed(u)]})
        step = a.크기 if a.크기 != 25 else 15
        for k in range(0, len(recs), step):
            save(os.path.join(W6, f'묶음_{n:02d}.json'), {'묶음': n, '시험지': name, '후보': cand, 'items': recs[k:k + step]}); n += 1; tot += len(recs[k:k + step])
    print(f'재검수 {tot}문항 · 묶음 {n - 1}개' + (f' · 내용(items.json) 없어 뺀 문항 {len(miss)}' if miss else ''))
    if miss: open(os.path.join(W6, '내용없음.txt'), 'w', encoding='utf-8').write('\n'.join(miss))

def cmd_재검수정리(a):
    """재검수 결과를 지금 수정 기록(1316) 위에 덮어 메타검토.xlsx를 새로 만듦 + 재검수 기록 엑셀"""
    from openpyxl.styles import PatternFill, Font
    M = META(); tname, t2u, u2a = catalogs(M); TU = _tu(); t = tag(a.모델); people = load(PEOPLE) or {}
    keep = os.path.join(ROOT, '메타_수정기록_1316.xlsx'); fin = review_final(keep)
    R = {}
    for f in glob.glob(os.path.join(W6, '결과', f'묶음_*.{t}.json')): R.update((load(f) or {}).get('items') or {})
    if not R: sys.exit('재검수 결과가 아직 없습니다.')
    def show(k, c):
        if k == '단원': return f'{c} {uname(M, c)}'
        if k == '유형': return f"{c} {tname.get(c, '?')}"
        return c or ''
    new = {}; log = []; cnt = collections.Counter()
    for f in sorted(glob.glob(os.path.join(W6, '묶음_*.json')), key=lambda f: int(re.search(r'묶음_(\d+)', f).group(1))):
        b = load(f) or {}; cu = {d['코드']: d for d in b['후보']['단원']}
        for it in b.get('items') or []:
            i = it['문항ID']; v = R.get(i); now = it['지금']
            if not v: cnt['결과 없음'] += 1; continue
            g = lambda k: str(v.get(k) or '').strip().split(' ')[0]
            u, ty, ac = g('단원'), g('유형'), g('성취기준'); note = []
            if u not in cu: note.append('단원 후보 밖→지금 값'); u = now['단원'] if now['단원'] in cu else u
            if u not in (TU.get(ty) or []):
                note.append('유형이 단원과 안 맞음')
                ty = now['유형'] if u in (TU.get(now['유형']) or []) else ty
            if ac not in allowed(u):
                c = [x for x in [now['성취기준']] + [x for x, _ in u2a[u].most_common()] if x in allowed(u)] or allowed(u)
                ac = FIXED_ACH.get(str(u)[10:16]) or (c[0] if c else ac); note.append('성취기준 규칙')
            res = {'단원': u, '유형': ty, '성취기준': ac}
            for k in res:
                if res[k] != now[k]: cnt[k + ' 바뀜'] += 1
            if note: cnt['보정'] += 1
            ok = u in cu and u in (TU.get(ty) or [])
            if not ok: cnt['확인 필요'] += 1
            new[i] = res
            log.append([b['시험지'], it.get('번호'), i, ', '.join(it.get('재검수이유') or [])] + sum([[show(k, now[k]), show(k, res[k]) if res[k] != now[k] else ''] for k in ('단원', '유형', '성취기준')], []) +
                       [v.get('확신도', ''), v.get('이유', ''), ', '.join(note) + ('' if ok else ' / 확인 필요'), cut(it.get('문제', '').replace('\n', ' '), 120), f'https://itemcms.dongahub.com/item/all/detail.donga?itemId={i}'])
    # 메타검토.xlsx 새로: 지금 기록(1316) + 재검수 덮기
    rows = [list(r) for r in openpyxl.load_workbook(keep, read_only=True).worksheets[0].iter_rows(min_row=2, values_only=True)]
    rows = [r[:16] + [None] * (16 - len(r[:16])) for r in rows if not (str(r[3]) in new and r[4] in ('단원', '유형', '성취기준'))]
    for i, res in new.items():
        o = cur_from(M, i)
        for k in ('단원', '유형', '성취기준'):
            val = (people.get(i) or {}).get(k, res[k])
            if val != o[k]:
                r0 = M['item'][i]
                rows.append(['O', str(r0[4]).replace('.hml', ''), str(r0[3] or ''), i, k, show(k, o[k]), show(k, val), '', '재검수(12/1)', 1.0, '책 단원·유형표 재검수', '', '', o[k], 0, ''])
    bak = REVIEW.replace('.xlsx', f'_재검수전_{datetime.datetime.now():%m%d_%H%M}.xlsx')
    if os.path.exists(REVIEW): shutil.copy2(REVIEW, bak)
    wr = openpyxl.Workbook(); w = wr.active; w.title = '검토'
    w.append(['반영(O/X)', '시험지', '번호', '문항ID', '항목', '현재', '최종 제안(고쳐도 됨)', '1차 제안', '판정(최종 단계)', '확신도', '이유', '문제 앞부분', 'CMS', '_현재코드', '확인 순서', '단원 패턴'])
    for r in rows: w.append(r)
    wr.save(REVIEW)
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = '재검수'
    ws.append(['시험지', '번호', '문항ID', '재검수 이유', '단원 지금', '단원 바뀜', '유형 지금', '유형 바뀜', '성취기준 지금', '성취기준 바뀜', '확신도', 'AI 이유', '보정', '문제 앞부분', 'CMS'])
    for r in sorted(log, key=lambda r: (r[0], r[2])): ws.append(r)
    for c in ws[1]: c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor='DDEBF7')
    for row in ws.iter_rows(min_row=2):
        if ' 확인 필요' in str(row[12].value):
            for c in row: c.fill = PatternFill('solid', fgColor='FCE4D6')
        elif any(row[j].value for j in (5, 7, 9)):
            for c in row[:10]: c.fill = PatternFill('solid', fgColor='FFF2CC')
    ws.freeze_panes = 'D2'; ws.auto_filter.ref = ws.dimensions
    s = wb.create_sheet('요약')
    for k, v in sorted(cnt.items()): s.append([k, v])
    out = os.path.join(ROOT, f'메타_재검수기록_{datetime.datetime.now():%m%d_%H%M}.xlsx'); wb.save(out)
    print('재검수 ' + ', '.join(f'{k} {v}' for k, v in sorted(cnt.items())))
    print(f'기록 → {out}\n반영할 줄 {len(rows)}개 → {REVIEW} (이전 파일 {os.path.basename(bak)})  다음: 반영')

AGENTS7 = r"""# 메타정보 전체 의견 (단원·유형) (Codex 작업 지시)

참고서(책) 단원대로 입력된 메타정보가 교과서(22개정) 단원·유형에 맞는지 **전체 문항**을 본다. 이번에는 **의견만** 낸다(바로 반영 안 함).
묶음 파일(묶음_NN.json)에 시험지 이름, `후보`(이 시험지의 책 단원 → 교과서 중단원 매핑, 단원별 유형 목록), 문항마다 문제·정답·풀이, `지금`(현재 값), `유형확인`, `그림`(캡처 경로, 있을 때)이 있다.

## 규칙
- 이 폴더 파일과 `그림`의 이미지 파일만 읽는다. 쓰는 파일은 `결과/묶음_NN.<모델>.json` 하나뿐. 인터넷 금지. 질문하지 말고 끝까지 한다.
- 문제에 `[그림]`이 있고 `그림` 경로가 있으면 이미지를 열어 본다.
- **단원**: `후보.단원`에서만 고른다. `책단원매핑: true`인 단원(이 책 단원에 맞춘 교과서 중단원)을 먼저 본다. 시험지 이름의 학년·대단원 밖으로는 절대 안 됨.
  책 단원과 교과서 단원이 살짝 다를 수 있으니, 문제 내용이 실제로 배우는 교과서 중단원을 고른다.
- **유형**: 고른 단원의 `유형` 목록에서만(중등수학팀 유형표). 고등 유형(예: 미정계수법, 거리를 이용한 도형의 넓이)은 절대 안 됨. 단원을 바꾸면 유형도 반드시 새 단원의 유형으로. 비슷하면 지금 유형을 그대로 둔다.
- `유형확인: false` 문항(연산학습지·준비학습지·세트문항 등)은 **단원만** 본다. 단원이 그대로면 유형은 `지금` 값 그대로 적는다. 단원을 바꿀 때만 새 단원 유형을 고른다.
- `지금` 값이 맞으면 그대로 적고 판정 '맞음'. 확실히 틀렸을 때만 바꾼다.

## 저장 형식
```json
{"items": {"<문항ID>": {"단원": "22MMAT0KOK...", "유형": "MA......", "판정": "맞음|단원틀림|유형틀림|둘다틀림", "확신도": 0.9, "이유": "근거 30자 안팎"}}}
```
- 코드만 적는다(이름 말고). 문항을 처리할 때마다 파일을 덮어써서 중간 결과가 남게 한다. 이미 들어 있는 문항은 건너뛴다.
"""
SKIP_TYPE_NAMES = ('다각형의 대각선의 개수',)
def type_check_off(name, no, tnm):
    """형순 님: 연산학습지·준비학습지·세트문항(번호에 '-')은 유형 확인 안 함, '다각형의 대각선의 개수'도"""
    n = str(name)
    return '연산' in n or '준비학습' in n or '-' in str(no or '') or tnm in SKIP_TYPE_NAMES

def jeonsu_now(M):
    fin = review_final(REVIEW) if os.path.exists(REVIEW) else {}
    people = load(PEOPLE) or {}
    def now(i):
        v = cur_from(M, i); v.update({k: x for k, x in fin.get(i, {}).items() if k in v}); v.update({k: x for k, x in (people.get(i) or {}).items() if k in v})
        return v
    return now, people

def jeonsu_cand(M, name, tname, TU):
    BM = _bm(); b = BM.book_unit(name); bset = set(b[1]) if b else set()
    allu = [u for u in sorted(M['unitref']) if str(u).startswith('22MMAT0KOK')]
    units = [u for u in allu if unit_ok(name, u)]
    if b: units = [u for u in allu if BM.code5(u) in bset] + [u for u in units if BM.code5(u) not in bset]   # 책 매핑 단원 먼저(절대등급 2-1처럼 책 대단원 번호가 교과서와 달라도)
    cand = {'책단원': b[0] if b else '(책 단원 못 찾음 → 시험지 대단원)', '근거': b[2] if b and len(b) > 2 else '', '단원': []}
    for u in units:
        ts = [tc for tc in sorted(tname) if u in (TU.get(tc) or [])]
        cand['단원'].append({'코드': u, '이름': uname(M, u), '책단원매핑': bool(b) and BM.code5(u) in bset,
                            '유형': [{'코드': tc, '이름': tname[tc]} for tc in ts]})
    return cand

def cmd_전수준비(a):
    M = META(); tname, t2u, u2a = catalogs(M); TU = _tu()
    for k, v in (load(os.path.join(ROOT, '유형단원표.json')) or {}).get('이름', {}).items(): tname.setdefault(k, v)
    if glob.glob(os.path.join(W7, '묶음_*.json')): sys.exit('전수의견 폴더에 묶음이 이미 있습니다(이어서 하려면 바로 실행).')
    os.makedirs(os.path.join(W7, '결과'), exist_ok=True); os.makedirs(os.path.join(W7, 'log'), exist_ok=True)
    open(os.path.join(W7, 'AGENTS.md'), 'w', encoding='utf-8').write(AGENTS7)
    now, people = jeonsu_now(M)
    _, it3 = stage_results(tag('gpt-6.1-terra'))
    base = {}
    for f in sorted(glob.glob(os.path.join(W1, '묶음_*.json'))):
        for it in (load(f) or {}).get('items') or []: base.setdefault(it['문항ID'], it)
    G = by_file(M); n = 1; tot = 0; miss = []; noff = 0; mp = []
    for name in sorted(G):
        ids = [i for i in G[name] if i not in people]
        if not ids: continue
        cand = jeonsu_cand(M, name, tname, TU)
        mp.append([name, cand['책단원'], ', '.join(f"{d['코드'][10:16]} {d['이름']}" for d in cand['단원'] if d['책단원매핑']) or '(없음 → 시험지 대단원 전체)', len(ids)])
        txt = None; recs = []; caps = [os.path.join(ROOT, d, 'captures') for d in folders_for(name)]
        for i in ids:
            x = it3.get(i) or base.get(i)
            if not x:
                txt = txt if txt is not None else contents(name); c = txt.get(i)
                if not c: miss.append(i); continue
                x = {'문항ID': i, '번호': c['no'], '문제': c['문제'], '정답': c['정답'], '풀이': c['풀이']}
            x = {k: v for k, v in x.items() if k in ('문항ID', '번호', '문제', '정답', '풀이', '그림')}
            v = now(i); x['지금'] = {'단원': v['단원'], '단원이름': uname(M, v['단원']), '유형': v['유형'], '유형이름': tname.get(v['유형'], '?')}
            off = type_check_off(name, x.get('번호'), x['지금']['유형이름'])
            x['유형확인'] = not off; noff += off
            if '[그림]' in (x.get('문제', '') + x.get('풀이', '')) and not x.get('그림'):
                g = {s_: p for d in caps for s_ in ('Q', 'A') for p in [os.path.join(d, f'{i}_{s_}.png')] if os.path.exists(p)}
                if g: x['그림'] = g
            recs.append(x)
        for k in range(0, len(recs), a.크기):
            save(os.path.join(W7, f'묶음_{n:02d}.json'), {'묶음': n, '시험지': name, '후보': cand, 'items': recs[k:k + a.크기]}); n += 1; tot += len(recs[k:k + a.크기])
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = '책단원 매핑'
    ws.append(['시험지', '책 단원', '맞춘 교과서 중단원', '문항 수'])
    for r in mp: ws.append(r)
    wb.save(os.path.join(ROOT, '전수_책단원매핑.xlsx'))
    print(f'전수 의견 {tot}문항 · 묶음 {n - 1}개 · 사람정답 {len(people)} 뺌 · 유형 확인 안 함 {noff}' + (f' · 내용 없어 뺀 문항 {len(miss)}' if miss else ''))
    print('책 단원 → 교과서 단원 매핑표 → 전수_책단원매핑.xlsx')
    if miss: open(os.path.join(W7, '내용없음.txt'), 'w', encoding='utf-8').write('\n'.join(miss))

def cmd_전수정리(a, W=None, prefix='전수의견'):
    """AI 의견 → 전수의견_날짜.xlsx (지금 값과 다른 것만 목록 + 시험지별 요약). 메타검토.xlsx·CMS는 안 건드림"""
    from openpyxl.styles import PatternFill, Font
    M = META(); tname, t2u, u2a = catalogs(M); TU = _tu(); t = tag(a.모델)
    for k, v in (load(os.path.join(ROOT, '유형단원표.json')) or {}).get('이름', {}).items(): tname.setdefault(k, v)
    R = {}
    W = W or W7
    for f in glob.glob(os.path.join(W, '결과', f'묶음_*.{t}.json')): R.update((load(f) or {}).get('items') or {})
    if not R: sys.exit('결과가 아직 없습니다.')
    rows = []; hs = []; summ = collections.defaultdict(collections.Counter); cnt = collections.Counter()
    for f in sorted(glob.glob(os.path.join(W, '묶음_*.json'))):
        b = load(f) or {}; cu = {d['코드']: d for d in b['후보']['단원']}; nm = b['시험지']
        for it in b.get('items') or []:
            i = it['문항ID']; v = R.get(i); now = it['지금']; s = summ[nm]; s['문항'] += 1
            if not v: s['결과 없음'] += 1; cnt['결과 없음'] += 1; continue
            g = lambda k: str(v.get(k) or '').strip().split(' ')[0]
            u, ty = g('단원') or now['단원'], g('유형') or now['유형']; note = []
            if not it.get('유형확인', True) and u == now['단원']: ty = now['유형']
            if ty in HS_FIX or (u not in (TU.get(ty) or []) and u == now['단원'] and u in (TU.get(now['유형']) or [])):
                hs.append([nm, it.get('번호'), i, 'AI 제안 버림', f"{now['유형']} {now['유형이름']}", f"{ty} {tname.get(ty, '?')}", v.get('이유', '')])
                ty = now['유형'] if u == now['단원'] else ty
            if now['유형'] in HS_FIX and ty == now['유형']:
                ty = HS_FIX[now['유형']] if u in (TU.get(HS_FIX[now['유형']]) or []) else ty
                hs.append([nm, it.get('번호'), i, '지금 값이 고등 유형 → 고침', f"{now['유형']} {now['유형이름']}", f"{ty} {tname.get(ty, '?')}", ''])
            if u not in cu: note.append('AI 단원이 후보 밖')
            elif any(d['책단원매핑'] for d in cu.values()) and not cu[u]['책단원매핑']: note.append('책 단원 매핑 밖')
            if u not in (TU.get(ty) or []): note.append('AI 유형이 단원과 안 맞음')
            du, dt = u != now['단원'], ty != now['유형']
            kind = '둘다틀림' if du and dt else '단원틀림' if du else '유형틀림' if dt else '맞음'
            s[kind] += 1; cnt[kind] += 1
            if kind == '맞음' and not note: continue
            if note: cnt['규칙 걸림'] += 1
            rows.append([nm, it.get('번호'), i, kind, f"{now['단원']} {now['단원이름']}", f'{u} {uname(M, u)}' if du else '',
                         f"{now['유형']} {now['유형이름']}", f"{ty} {tname.get(ty, '?')}" if dt else '', '' if it.get('유형확인', True) else '안 함',
                         v.get('확신도', ''), v.get('이유', ''), ', '.join(note), cut((it.get('문제') or '').replace('\n', ' '), 120),
                         f'https://itemcms.dongahub.com/item/all/detail.donga?itemId={i}', v.get('매쓰티어유형', ''), '사람정답' if it.get('사람정답') else ''])
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = '다른 의견'
    ws.append(['시험지', '번호', '문항ID', 'AI 판정', '단원 지금', '단원 AI', '유형 지금', '유형 AI', '유형 확인', '확신도', 'AI 이유', '규칙 메모', '문제 앞부분', 'CMS', '매쓰티어 유형', '지금 값 출처'])
    for r in sorted(rows, key=lambda r: (r[0], str(r[1]))): ws.append(r)
    for c in ws[1]: c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor='DDEBF7')
    for row in ws.iter_rows(min_row=2):
        if row[11].value:
            for c in row: c.fill = PatternFill('solid', fgColor='FCE4D6')
    ws.freeze_panes = 'D2'; ws.auto_filter.ref = ws.dimensions
    s = wb.create_sheet('시험지별'); keys = ['문항', '맞음', '단원틀림', '유형틀림', '둘다틀림', '결과 없음']
    s.append(['시험지'] + keys + ['다른 비율'])
    for nm in sorted(summ):
        c = summ[nm]; d = c['단원틀림'] + c['유형틀림'] + c['둘다틀림']
        s.append([nm] + [c[k] for k in keys] + [round(d / max(1, c['문항'] - c['결과 없음']), 3)])
    s3 = wb.create_sheet('고등 유형')
    s3.append(['시험지', '번호', '문항ID', '처리', '유형 지금', '유형 AI/고친 값', 'AI 이유'])
    for r in hs: s3.append(r)
    cnt['고등·단원 밖 유형 처리'] = len(hs)
    if W == W7: save(os.path.join(ROOT, '고등유형_고침.json'), {r[2]: r[5].split(' ')[0] for r in hs if r[3].startswith('지금')})
    s2 = wb.create_sheet('요약')
    for k, v in sorted(cnt.items()): s2.append([k, v])
    s2.append(['※', '의견만(메타검토.xlsx·CMS 반영 안 함). 사람정답 문항은 뺌. 주황=규칙 걸린 의견'])
    out = os.path.join(ROOT, f'{prefix}_{datetime.datetime.now():%m%d_%H%M}.xlsx'); wb.save(out)
    print('전수 의견 ' + ', '.join(f'{k} {v}' for k, v in sorted(cnt.items()))); print('→', out)


# ───────── 12/17 삼각비: 매쓰티어 유형 라이트 3-2 문제집 보고 다시 ─────────
W8 = os.path.join(W1, '삼각비')
AGENTS8 = r"""# 삼각비 단원·유형 다시 정하기 (매쓰티어 유형 라이트 3-2 참고) (Codex 작업 지시)

삼각비(중3-2 5단원) 문항의 단원·유형을 다시 정한다. **의견만** 낸다(바로 반영 안 함).
참고 문제집: `매쓰티어_삼각비.txt` (매쓰티어 유형 라이트 3-2의 '01 삼각비'(유형 01~16), '02 삼각비의 활용'(유형 01~12) 문항·정답·풀이·유형 제목).
편집자가 믿는 기준이다. 문항마다 이 문제집에서 가장 비슷한 유형을 먼저 찾고, 그 유형이 속한 교과서 단원·CMS 유형으로 옮긴다.

## 매쓰티어 → 교과서 중단원(기준)
- 01 삼각비 유형 01~07(삼각비의 값, 변의 길이, 다른 삼각비, 닮은 직각삼각형, 평면·입체도형에서 삼각비) → 300501 삼각비의 뜻
- 01 삼각비 유형 08~12(특수한 각의 삼각비 값·각·변·다른 각, 직선의 기울기) → 300502 30˚, 45˚, 60˚의 삼각비의 값
- 01 삼각비 유형 13~16(사분원, 대소 관계, 식의 계산, 삼각비의 표) → 300503 예각의 삼각비의 값
- 02 삼각비의 활용 유형 01~12(변의 길이·높이·넓이의 활용) → 300504 삼각비의 활용
문항이 여러 유형에 걸치면 **문제가 최종적으로 묻는 것**(구하는 값)을 기준으로 한다.

## 규칙
- 이 폴더 파일과 `그림`의 이미지 파일만 읽는다. 쓰는 파일은 `결과/묶음_NN.<모델>.json` 하나뿐. 인터넷 금지. 질문하지 말고 끝까지 한다.
- 단원은 `후보.단원`(삼각비 중단원 4개)에서만, 유형은 고른 단원의 `유형` 목록에서만. 고등 유형 금지.
- `지금` 값이 맞으면 그대로. `사람정답: true`는 예전에 사람이 정한 값이니 확실히 틀렸을 때만 바꾼다.

## 저장 형식
```json
{"items": {"<문항ID>": {"매쓰티어유형": "01-08 특수한 각의 삼각비의 값", "단원": "22MMAT0KOK3005020000", "유형": "MA171600", "확신도": 0.9, "이유": "근거 30자 안팎"}}}
```
- 코드만 적는다(매쓰티어유형만 이름). 문항을 처리할 때마다 파일을 덮어쓴다. 이미 들어 있는 문항은 건너뛴다.
"""
def cmd_삼각비준비(a):
    M = META(); tname, t2u, u2a = catalogs(M); TU = _tu()
    for k, v in (load(os.path.join(ROOT, '유형단원표.json')) or {}).get('이름', {}).items(): tname.setdefault(k, v)
    ref = os.path.join(ROOT, '매쓰티어_삼각비.txt')
    if not os.path.exists(ref): sys.exit('매쓰티어_삼각비.txt 가 없습니다.')
    if glob.glob(os.path.join(W8, '묶음_*.json')): sys.exit('삼각비 폴더에 묶음이 이미 있습니다(이어서 하려면 바로 실행).')
    os.makedirs(os.path.join(W8, '결과'), exist_ok=True); os.makedirs(os.path.join(W8, 'log'), exist_ok=True)
    open(os.path.join(W8, 'AGENTS.md'), 'w', encoding='utf-8').write(AGENTS8); shutil.copy2(ref, os.path.join(W8, '매쓰티어_삼각비.txt'))
    fin = review_final(REVIEW) if os.path.exists(REVIEW) else {}; people = load(PEOPLE) or {}
    _, it3 = stage_results(tag('gpt-6.1-terra'))
    base = {}
    for f in sorted(glob.glob(os.path.join(W1, '묶음_*.json'))):
        for it in (load(f) or {}).get('items') or []: base.setdefault(it['문항ID'], it)
    G = by_file(M); n = 1; tot = 0; miss = []; npp = 0
    units = [u for u in sorted(M['unitref']) if str(u).startswith('22MMAT0KOK3005')]
    cand = {'책단원': '삼각비(중3-2 5단원)', '단원': [{'코드': u, '이름': uname(M, u), '책단원매핑': True,
             '유형': [{'코드': tc, '이름': tname[tc]} for tc in sorted(tname) if u in (TU.get(tc) or [])]} for u in units]}
    for name in sorted(G):
        recs = []; txt = None; caps = [os.path.join(ROOT, d, 'captures') for d in folders_for(name)]
        for i in G[name]:
            v = cur_from(M, i); v.update({k: x for k, x in fin.get(i, {}).items() if k in v}); v.update({k: x for k, x in (people.get(i) or {}).items() if k in v})
            if not v['단원'].startswith('22MMAT0KOK3005'): continue
            x = it3.get(i) or base.get(i)
            if not x:
                txt = txt if txt is not None else contents(name); c = txt.get(i)
                if not c: miss.append(i); continue
                x = {'문항ID': i, '번호': c['no'], '문제': c['문제'], '정답': c['정답'], '풀이': c['풀이']}
            x = {k: y for k, y in x.items() if k in ('문항ID', '번호', '문제', '정답', '풀이', '그림')}
            x['지금'] = {'단원': v['단원'], '단원이름': uname(M, v['단원']), '유형': v['유형'], '유형이름': tname.get(v['유형'], '?')}
            if i in people: x['사람정답'] = True; npp += 1
            if '[그림]' in (x.get('문제', '') + x.get('풀이', '')) and not x.get('그림'):
                g = {s_: p for d in caps for s_ in ('Q', 'A') for p in [os.path.join(d, f'{i}_{s_}.png')] if os.path.exists(p)}
                if g: x['그림'] = g
            recs.append(x)
        for k in range(0, len(recs), a.크기):
            save(os.path.join(W8, f'묶음_{n:02d}.json'), {'묶음': n, '시험지': name, '후보': cand, 'items': recs[k:k + a.크기]}); n += 1; tot += len(recs[k:k + a.크기])
    print(f'삼각비 {tot}문항(사람정답 {npp}) · 묶음 {n - 1}개' + (f' · 내용 없어 뺀 문항 {len(miss)}' if miss else ''))
def cmd_삼각비정리(a): cmd_전수정리(a, W8, '삼각비의견')

# ───────── 12/17 나머지 단원: 전수의견 '다른 의견'(삼각비 뺌) → 매쓰티어 유형 라이트 1-1~3-2 보고 다시 ─────────
W9 = os.path.join(W1, '매쓰티어')
AGENTS9 = r"""# 단원·유형 다시 정하기 (매쓰티어 유형 라이트 참고) (Codex 작업 지시)

전체 검수에서 '지금 값과 AI 의견이 달랐던' 문항이다. 문제집 **매쓰티어 유형 라이트**(1-1~3-2)를 기준으로 단원·유형을 다시 정한다. **의견만** 낸다.
편집자가 믿는 기준이다. 문항마다 ① 매쓰티어에서 가장 비슷한 유형을 찾고 ② 그 유형이 속한 교과서 중단원 ③ 그 단원의 CMS 유형 순서로 정한다.

## 참고 자료
- 한 묶음에 여러 시험지 문항이 섞여 있을 수 있다(문항마다 `시험지`). 후보 단원은 같다.
- 묶음의 `매쓰티어`: 이 시험지와 관련된 매쓰티어 단원 목록(유형 제목, 대응 교과서 중단원 코드 6자리 = 단원코드 [10:16]).
- 원문: `매쓰티어/<권>_<단원>.txt` (문항·정답·풀이·유형 제목 글자, [EQ]=수식). 유형 제목만으로 애매하면 원문에서 그 유형 문항을 찾아 비교한다.
- 매쓰티어 단원 하나가 교과서 중단원 여러 개에 걸치면, 그 유형 내용(구하는 것)이 어느 중단원 개념인지 교과서 단원 이름으로 고른다.

## 규칙
- 이 폴더 파일과 `그림`의 이미지 파일만 읽는다. 쓰는 파일은 `결과/묶음_NN.<모델>.json` 하나뿐. 인터넷 금지. 질문하지 말고 끝까지 한다.
- 단원은 `후보.단원`에서만(책단원매핑 true 먼저), 유형은 고른 단원의 `유형` 목록에서만. 고등 유형 금지. 단원을 바꾸면 유형도 그 단원 것으로.
- 문항이 여러 유형에 걸치면 **문제가 최종적으로 묻는 것**(구하는 값)을 기준으로 한다.
- `유형확인: false`인 문항은 단원만 보고 유형은 `지금` 그대로 둔다(단원이 바뀌면 새 단원 유형).
- `지금` 값이 맞으면 그대로 둔다.

## 저장 형식
```json
{"items": {"<문항ID>": {"매쓰티어유형": "2-1_08 유형 09 일차함수의 그래프의 x절편과 y절편", "단원": "22MMAT0KOK2004030000", "유형": "MA123400", "확신도": 0.9, "이유": "근거 30자 안팎"}}}
```
- 코드만 적는다(매쓰티어유형만 이름). 맞는 매쓰티어 유형이 없으면 "없음". 문항을 처리할 때마다 파일을 덮어쓴다. 이미 들어 있는 문항은 건너뛴다.
"""
def mtl_src(a):
    p = a.원본 or max(glob.glob(os.path.join(ROOT, '전수의견_*.xlsx')), key=os.path.getmtime, default='')
    if not p or not os.path.exists(p): sys.exit('전수의견_*.xlsx 가 없습니다.')
    return p
def cmd_매쓰티어준비(a):
    M = META(); tname, t2u, u2a = catalogs(M); TU = _tu()
    for k, v in (load(os.path.join(ROOT, '유형단원표.json')) or {}).get('이름', {}).items(): tname.setdefault(k, v)
    ref = os.path.join(ROOT, '매쓰티어'); ML = load(os.path.join(ref, '목록.json'))
    if not ML: sys.exit('매쓰티어\\목록.json 이 없습니다.')
    if glob.glob(os.path.join(W9, '묶음_*.json')): sys.exit('매쓰티어 폴더에 묶음이 이미 있습니다(이어서 하려면 바로 실행).')
    src = mtl_src(a); ws = openpyxl.load_workbook(src, read_only=True)['다른 의견']
    want = {}
    for r in list(ws.iter_rows(values_only=True))[1:]:
        if not r[2]: continue
        if '22MMAT0KOK3005' in str(r[4] or '') + str(r[5] or ''): continue   # 삼각비는 따로
        want[str(r[2])] = r
    os.makedirs(os.path.join(W9, '결과'), exist_ok=True); os.makedirs(os.path.join(W9, 'log'), exist_ok=True)
    open(os.path.join(W9, 'AGENTS.md'), 'w', encoding='utf-8').write(AGENTS9)
    shutil.copytree(ref, os.path.join(W9, '매쓰티어'), dirs_exist_ok=True)
    now, people = jeonsu_now(M)
    _, it3 = stage_results(tag('gpt-6.1-terra'))
    base = {}
    for f in sorted(glob.glob(os.path.join(W1, '묶음_*.json'))):
        for it in (load(f) or {}).get('items') or []: base.setdefault(it['문항ID'], it)
    G = by_file(M); n = 1; tot = 0; miss = []; nomtl = collections.Counter(); pool = collections.OrderedDict()
    for name in sorted(G):
        ids = [i for i in G[name] if i in want and i not in people]
        if not ids: continue
        cand = jeonsu_cand(M, name, tname, TU)
        cu6 = {d['코드'][10:16] for d in cand['단원']}
        mt = {k: v for k, v in ML.items() if cu6 & set(v['교과서중단원'])}
        txt = None; recs = []; caps = [os.path.join(ROOT, d, 'captures') for d in folders_for(name)]
        for i in ids:
            x = it3.get(i) or base.get(i)
            if not x:
                txt = txt if txt is not None else contents(name); c = txt.get(i)
                if not c: miss.append(i); continue
                x = {'문항ID': i, '번호': c['no'], '문제': c['문제'], '정답': c['정답'], '풀이': c['풀이']}
            x = {k: y for k, y in x.items() if k in ('문항ID', '번호', '문제', '정답', '풀이', '그림')}
            v = now(i); x['지금'] = {'단원': v['단원'], '단원이름': uname(M, v['단원']), '유형': v['유형'], '유형이름': tname.get(v['유형'], '?')}
            if not mt: nomtl[name] += 1
            x['유형확인'] = not type_check_off(name, x.get('번호'), x['지금']['유형이름'])
            if '[그림]' in (x.get('문제', '') + x.get('풀이', '')) and not x.get('그림'):
                g = {s_: p for d in caps for s_ in ('Q', 'A') for p in [os.path.join(d, f'{i}_{s_}.png')] if os.path.exists(p)}
                if g: x['그림'] = g
            x['시험지'] = name; recs.append(x)
        key = json.dumps(cand, ensure_ascii=False, sort_keys=True)   # 후보가 같은 시험지끼리 한 묶음(묶음 수 줄이기)
        pool.setdefault(key, {'후보': cand, '매쓰티어': mt, '시험지': [], 'items': []})
        pool[key]['시험지'].append(name); pool[key]['items'] += recs
    for P in pool.values():
        recs = P['items']
        for k in range(0, len(recs), a.크기):
            part = recs[k:k + a.크기]
            save(os.path.join(W9, f'묶음_{n:02d}.json'), {'묶음': n, '시험지': ' / '.join(sorted({x['시험지'] for x in part})), '후보': P['후보'], '매쓰티어': P['매쓰티어'], 'items': part}); n += 1; tot += len(part)
    print(f'매쓰티어 다시 {tot}문항 · 묶음 {n - 1}개 (원본 {os.path.basename(src)}, 다른 의견 삼각비 뺀 {len(want)})' + (f' · 내용 없어 뺀 {len(miss)}' if miss else '') + (f' · 사람정답이라 뺀 {sum(1 for i in want if i in people)}' if any(i in people for i in want) else ''))
    if nomtl: print('매쓰티어 자료 없는 시험지:', dict(nomtl))
def cmd_매쓰티어정리(a):
    """매쓰티어 AI 의견 vs 지금 값 vs 전수 AI 의견(+ 패턴 확인 결정 json) → 매쓰티어의견_날짜.xlsx"""
    from openpyxl.styles import PatternFill, Font
    M = META(); tname, t2u, u2a = catalogs(M); TU = _tu(); t = tag(a.모델)
    for k, v in (load(os.path.join(ROOT, '유형단원표.json')) or {}).get('이름', {}).items(): tname.setdefault(k, v)
    R = {}; R7 = {}
    for f in glob.glob(os.path.join(W9, '결과', f'묶음_*.{t}.json')): R.update((load(f) or {}).get('items') or {})
    for f in glob.glob(os.path.join(W7, '결과', f'묶음_*.{t}.json')): R7.update((load(f) or {}).get('items') or {})
    if not R: sys.exit('결과가 아직 없습니다.')
    D = {}; dsrc = []
    for f in sorted(glob.glob(os.path.join(ROOT, '전수결정_*.json')) + glob.glob(os.path.join(os.path.expanduser('~'), 'Downloads', '전수결정_*.json'))):
        d = load(f) or {}; dsrc.append(os.path.basename(f))
        for i, v in (d.get('결과') or {}).items(): D[i] = dict(v, 작업자=d.get('작업자', ''))
    g = lambda v, k: str((v or {}).get(k) or '').strip().split(' ')[0]
    nm6 = lambda u: f'{u[10:16]} {uname(M, u)}' if u else ''
    tn = lambda ty: f'{ty} {tname.get(ty, "?")}' if ty else ''
    rows = []; cnt = collections.Counter()
    for f in sorted(glob.glob(os.path.join(W9, '묶음_*.json'))):
        b = load(f) or {}; cu = {d['코드']: d for d in b['후보']['단원']}
        for it in b.get('items') or []:
            i = it['문항ID']; v = R.get(i); now = it['지금']; nm = it.get('시험지') or b['시험지']
            if not v: cnt['결과 없음'] += 1; continue
            u, ty = g(v, '단원') or now['단원'], g(v, '유형') or now['유형']
            if not it.get('유형확인', True) and u == now['단원']: ty = now['유형']
            note = []
            if ty in HS_FIX: note.append('고등 유형'); ty = now['유형'] if u == now['단원'] else ty
            if u not in cu: note.append('단원 후보 밖')
            if u not in (TU.get(ty) or []): note.append('유형이 단원과 안 맞음')
            v7 = R7.get(i) or {}; u7, t7 = g(v7, '단원') or now['단원'], g(v7, '유형') or now['유형']
            m = (u, ty); kind = '지금과 같음' if m == (now['단원'], now['유형']) else '전수 AI와 같음' if m == (u7, t7) else '셋 다 다름'
            cnt[kind] += 1
            if note: cnt['규칙 걸림'] += 1
            dd = D.get(i) or {}; dk = ''
            if dd:
                pu = dd.get('단원') or (u7 if dd.get('판정') == 'AI' else now['단원']); pt = dd.get('유형') or (t7 if dd.get('판정') == 'AI' else now['유형'])
                dk = '사람=매쓰티어' if (pu, pt) == m else '사람≠매쓰티어'; cnt[dk] += 1
            rows.append([nm, it.get('번호'), i, kind, nm6(now['단원']), tn(now['유형']), nm6(u7), tn(t7), nm6(u), tn(ty), v.get('매쓰티어유형', ''),
                         v.get('확신도', ''), v.get('이유', ''), ', '.join(note), dd.get('판정', ''), dk, dd.get('작업자', ''),
                         cut((it.get('문제') or '').replace('\n', ' '), 120), f'https://itemcms.dongahub.com/item/all/detail.donga?itemId={i}'])
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = '매쓰티어 의견'
    ws.append(['시험지', '번호', '문항ID', '매쓰티어 판정', '단원 지금', '유형 지금', '단원 전수AI', '유형 전수AI', '단원 매쓰티어AI', '유형 매쓰티어AI', '매쓰티어 유형', '확신도', '이유', '규칙 메모', '사람 결정(패턴)', '사람 vs 매쓰티어', '작업자', '문제 앞부분', 'CMS'])
    for r in sorted(rows, key=lambda r: (r[0], str(r[1]))): ws.append(r)
    for c in ws[1]: c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor='DDEBF7')
    col = {'지금과 같음': 'E2EFDA', '전수 AI와 같음': 'FFF2CC', '셋 다 다름': 'FCE4D6'}
    for row in ws.iter_rows(min_row=2):
        row[3].fill = PatternFill('solid', fgColor=col.get(row[3].value, 'FFFFFF'))
    ws.freeze_panes = 'D2'; ws.auto_filter.ref = ws.dimensions
    s = wb.create_sheet('시험지별'); summ = collections.defaultdict(collections.Counter)
    for r in rows: summ[r[0]][r[3]] += 1
    s.append(['시험지', '지금과 같음', '전수 AI와 같음', '셋 다 다름'])
    for k in sorted(summ): s.append([k] + [summ[k][x] for x in ('지금과 같음', '전수 AI와 같음', '셋 다 다름')])
    s2 = wb.create_sheet('요약')
    for k, v in sorted(cnt.items()): s2.append([k, v])
    s2.append(['사람 결정 파일', ', '.join(dsrc) or '(아직 없음)'])
    s2.append(['※', '의견만(메타검토.xlsx·CMS 반영 안 함). 초록=지금 값 맞음, 노랑=전수 AI 의견 맞음, 주황=새 의견'])
    out = os.path.join(ROOT, f'매쓰티어의견_{datetime.datetime.now():%m%d_%H%M}.xlsx'); wb.save(out)
    print('매쓰티어 의견 ' + ', '.join(f'{k} {v}' for k, v in sorted(cnt.items()))); print('→', out)

def changes(it, v):
    """1차 결과에서 실제로 바뀌는 칸(난이도는 두 단계 이상만)"""
    cur = it['현재']; out = {}
    for k in ('단원', '유형', '성취기준'):
        nv = str(v.get(k) or cur[k])
        if nv != cur[k]: out[k] = nv
    if it.get('난이도대상'):
        old = '하' if cur.get('난이도') == '최하' else cur.get('난이도'); new = str(v.get('난이도') or '').strip()
        if new in LV_R and old in LV_R and abs(LV_R[new] - LV_R[old]) >= 2: out['난이도'] = new
        elif it.get('하불가') and old == '하' and new in ('중', '상'): out['난이도'] = new
    return out

# ───────── 실행 (Codex 여러 개 동시, 엄격검사와 같은 방식) ─────────
ONLY = set()   # 실행 --단원만: 교차 검수에서 단원·성취기준이 바뀐 문항만
def bundles():
    out = {}
    for f in glob.glob(os.path.join(WORK, '묶음_*.json')):
        m = re.search(r'묶음_(\d+)\.json$', f)
        if not m: continue
        its = (load(f) or {}).get('items') or []
        if ONLY: its = [t for t in its if any((t.get('원래') or {}).get(k) != (t.get('최종') or {}).get(k) for k in ONLY)]
        if its: out[int(m.group(1))] = [t['문항ID'] for t in its]
    return out
def rpath(n, t): return os.path.join(RES, f'묶음_{n:02d}.{t}.json')
EXTRA = []   # 실행 --이미: 다른 모델 결과가 있는 문항도 끝난 것으로(예: Opus로 한 것은 Sonnet이 건너뜀)
def remaining(n, keys, t):
    got = dict((load(rpath(n, t)) or {}).get('items') or {})
    for e in EXTRA: got.update((load(rpath(n, tag(e))) or {}).get('items') or {})
    return sum(1 for k in keys if k not in got)

def cmd_실행(a):
    claude = a.엔진 == 'claude'
    codex = (shutil.which('claude') or shutil.which('claude.cmd')) if claude else (shutil.which('codex') or shutil.which('codex.cmd'))
    if not codex: sys.exit(('claude' if claude else 'codex') + ' 명령을 찾지 못했습니다(PATH 확인).')
    if not glob.glob(os.path.join(WORK, '묶음_*.json')): sys.exit('먼저 준비: python 메타검사.py 준비 No1-37  (2차는 2차준비)')
    for nm in ('AGENTS.md', 'CLAUDE.md'): open(os.path.join(WORK, nm), 'w', encoding='utf-8').write(AGENTS9 if WORK == W9 else AGENTS8 if WORK == W8 else AGENTS7 if WORK == W7 else AGENTS6 if WORK == W6 else AGENTS5 if WORK == W5 else AGENTS4 if WORK == W4 else AGENTS3 if WORK == W3 else AGENTS2 if WORK == W2 else AGENTS)
    os.makedirs(RES, exist_ok=True); os.makedirs(LOG, exist_ok=True)
    try: HELP = '' if claude else subprocess.run([codex, 'exec', '--help'], capture_output=True, timeout=60).stdout.decode('utf-8', 'replace')
    except Exception: HELP = ''
    has = lambda flag: re.search(r'(^|[\s,])' + re.escape(flag) + r'(?=[\s,=<\[]|$)', HELP, re.M) is not None
    if a.codex인자: X = a.codex인자.split()
    else:
        X = ['--sandbox', 'workspace-write'] if has('--sandbox') else (['--full-auto'] if has('--full-auto') else [])
        if has('--skip-git-repo-check'): X += ['--skip-git-repo-check']
    CFG = has('-c') or has('--config')
    t = tag(a.모델); B = bundles()
    if a.묶음:
        lo, _, hi = a.묶음.partition('-'); B = {k: v for k, v in B.items() if int(lo) <= k <= int(hi or lo)}
    todo = [n for n in sorted(B) if remaining(n, B[n], t) > 0]
    total = sum(len(v) for v in B.values())
    accounts = [('Claude', None)] if claude else ([] if a.A안씀 and a.B else [('A', None)]) + ([('B', a.B)] if a.B else [])
    slots = {nm: a.창 for nm, _ in accounts}; stopped = set(); limwait = {}; running = {}; noprog = {}; failed = []; t0 = time.time()
    print(f'모델 {a.모델} · 강도 {a.강도} · 묶음 {len(todo)}개 (전체 {total}문항) · 계정 {", ".join(x for x, _ in accounts)} · 계정당 {a.창}개')

    def start(n, acc):
        nm, home = acc; env = dict(os.environ)
        if home: env['CODEX_HOME'] = home
        cmd = [codex, 'exec'] + X + (['-m', a.모델] if a.모델 else []) + (['-c', f'model_reasoning_effort={a.강도}'] if a.강도 and CFG else []) + ['-']
        if claude: cmd = [codex, '-p', '--model', a.모델, '--dangerously-skip-permissions']
        lf = open(os.path.join(LOG, f'묶음_{n:02d}.{t}.log'), 'a', encoding='utf-8', errors='replace')
        lf.write(f'\n===== {datetime.datetime.now():%m-%d %H:%M:%S} 계정 {nm} 시작\n'); lf.flush()
        p = subprocess.Popen(cmd, cwd=WORK, env=env, stdin=subprocess.PIPE, stdout=lf, stderr=subprocess.STDOUT, shell=(os.name == 'nt' and codex.lower().endswith('.cmd')))
        pr = PROMPT.format(n=n, t=t)
        if ONLY: pr += ' 이번에는 다음 문항만 판단하고 나머지 문항은 보지 마세요: ' + ', '.join(B[n])
        p.stdin.write(pr.encode('utf-8')); p.stdin.close()
        running[n] = (p, nm, remaining(n, B[n], t), lf, time.time())
    def tail(n):
        try: return open(os.path.join(LOG, f'묶음_{n:02d}.{t}.log'), encoding='utf-8', errors='replace').read()[-3000:]
        except Exception: return ''
    last = 0
    try:
        while todo or running:
            for n in list(running):
                p, nm, before, lf, st = running[n]
                if p.poll() is None: continue
                lf.write(f'\n===== 끝 ({time.time() - st:.0f}초)\n'); lf.close(); del running[n]; slots[nm] += 1
                left = remaining(n, B[n], t)
                if left == 0: continue
                tl = tail(n)
                if re.search(r'unexpected argument|unrecognized|invalid value|Usage: codex|model[^\n]{0,80}(not found|does not exist|not supported|unknown|invalid)', tl) and left >= before:
                    print('\n\ncodex 실행 인자/모델 이름 오류로 멈춥니다. 로그 끝부분:\n' + tl[-600:])
                    for p2, *_ in running.values(): p2.terminate()
                    sys.exit(1)
                if LIMIT.search(tl) and left >= before:
                    stopped.add(nm); todo.insert(0, n); noprog[n] = 0
                    w = reset_wait(tl[-400:]); limwait[nm] = w
                    print(f'\n계정 {nm} 한도 → 이 계정은 멈춤' + (f'(풀리는 시각까지 {w / 60:.0f}분 기다림)' if w else '')); continue
                noprog[n] = 0 if left < before else noprog.get(n, 0) + 1
                if noprog[n] >= 3: failed.append(n); print(f'\n묶음 {n}: 3번 연속 진전 없음 → 건너뜀'); continue
                todo.insert(0, n)
            for acc in accounts:
                while todo and slots[acc[0]] > 0 and acc[0] not in stopped:
                    n = todo.pop(0)
                    if remaining(n, B[n], t) == 0: continue
                    slots[acc[0]] -= 1; start(n, acc)
            if not running and todo and len(stopped) == len(accounts):
                if not a.한도대기: print('\n모든 계정 한도. 풀린 뒤 같은 명령으로 이어서.'); break
                ws_ = [w for w in limwait.values() if w] ; wait = min(ws_) if ws_ else a.한도대기 * 60
                print(f'\n모든 계정 한도 → {wait / 60:.0f}분 뒤 다시 ({datetime.datetime.now():%H:%M})'); time.sleep(wait); stopped.clear(); limwait.clear(); continue
            if time.time() - last > 30:
                last = time.time(); done = total - sum(remaining(n, B[n], t) for n in B)
                print(f'\r[{datetime.datetime.now():%H:%M}] {done}/{total}문항 · 돌아가는 묶음 {sorted(running)} · 남은 묶음 {len(todo)} · {(time.time() - t0) / 60:.0f}분', end='', flush=True)
            time.sleep(5)
    except KeyboardInterrupt:
        print('\n멈춤(다시 실행하면 이어서).')
        for p, *_ in running.values(): p.terminate()
    print()
    if failed: print('진전 없이 멈춘 묶음:', failed, f'→ {LOG} 확인')
    if WORK == W5: print('교차 검수 실행 끝. 두 AI 다 끝나면: python 메타검사.py 교차정리'); return
    if WORK == W9:
        left = sum(remaining(n, B[n], t) for n in B)
        if left: print(f'매쓰티어 남은 문항 {left}개 → 다시 실행하면 이어서 합니다.'); sys.exit(2)
        cmd_매쓰티어정리(a); return
    if WORK == W8:
        left = sum(remaining(n, B[n], t) for n in B)
        if left: print(f'삼각비 남은 문항 {left}개 → 다시 실행하면 이어서 합니다.'); sys.exit(2)
        cmd_삼각비정리(a); return
    if WORK == W7:
        left = sum(remaining(n, B[n], t) for n in B)
        if left: print(f'전수 의견 남은 문항 {left}개 → 같은 bat을 다시 실행하면 이어서 합니다.'); sys.exit(2)
        cmd_전수정리(a); return
    if WORK == W6:
        left = sum(remaining(n, B[n], t) for n in B)
        if left: print(f'재검수 남은 문항 {left}개 → 같은 bat을 다시 실행하면 이어서 합니다.'); sys.exit(2)
        cmd_재검수정리(a); return
    cmd_정리(a)

# ───────── 정리 → 메타검토.xlsx ─────────
def cmd_정리(a):
    M = META(); tname, t2u, u2a = catalogs(M); t = tag(a.모델)
    from openpyxl.styles import PatternFill, Font
    from openpyxl.worksheet.datavalidation import DataValidation
    r2all, r3all, it3 = {}, {}, {}   # 2차·3차 결과(뒤 단계가 최종)
    for f in glob.glob(os.path.join(W2, '결과', f'묶음_*.{t}.json')): r2all.update((load(f) or {}).get('items') or {})
    bn = lambda f: int((re.search(r'묶음_(\d+)', os.path.basename(f)) or [0, 0])[1])
    for f in sorted(glob.glob(os.path.join(W3, '결과', f'묶음_*.{t}.json')), key=bn): r3all.update((load(f) or {}).get('items') or {})
    for f in sorted(glob.glob(os.path.join(W3, '묶음_*.json')), key=bn):
        for x in (load(f) or {}).get('items') or []: it3[x['문항ID']] = x
    r4all = {}
    for f in sorted(glob.glob(os.path.join(W4, '결과', f'묶음_*.{t}.json')), key=bn): r4all.update((load(f) or {}).get('items') or {})
    people = load(PEOPLE) or {}
    rows, back, n_items, n2, n3, nrule = [], [], 0, 0, 0, 0; n4 = nscope = 0
    def show(k, code):
        if k == '단원': return f'{code} {uname(M, code)}'
        if k == '유형': return f"{code} {tname.get(code, '?')}"
        return code
    def best_ach(u):   # 중단원 기본 성취기준: 고정값 → 그 대단원 표 안에서 가장 많이 쓰인 것
        if str(u)[10:16] in FIXED_ACH: return FIXED_ACH[str(u)[10:16]]
        al = allowed(u); c = [x for x, _ in u2a[u].most_common() if x in al]
        return c[0] if c else (al[0] if al else '')
    for f in sorted(glob.glob(os.path.join(W1, '묶음_*.json'))):
        b = load(f) or {}; r1 = (load(os.path.join(W1, '결과', f'묶음_{b.get("묶음", 0):02d}.{t}.json')) or {}).get('items') or {}
        cand = b.get('후보') or {}
        ok = {'단원': {x['코드'] for x in cand.get('단원', [])}, '유형': {x['코드'] for x in cand.get('유형', [])}, '성취기준': set(), '난이도': set(LV_R)}
        for x in cand.get('성취기준', []): ok['성취기준'].add(x['코드'])
        for it in b.get('items') or []:
            i = it['문항ID']; v1 = r1.get(i)
            if not v1: continue
            n_items += 1; base = it3.get(i, it); cur = dict(base['현재'])
            if i in M['item']: cur.setdefault('난이도', LV.get(M['item'][i][6]))
            c1 = changes(it, v1); v2 = r2all.get(i); v3 = r3all.get(i)
            if v2 is not None: n2 += 1
            if v3 is not None: n3 += 1
            if v3 is not None: fin, vf, st = changes(base, v3), v3, '3차'
            elif v2 is not None: fin, vf, st = changes(it, v2), v2, '2차'
            else: fin, vf, st = c1, v1, ''
            fin = dict(fin); rule = {}; human = {}
            v4 = r4all.get(i)
            if v4 is not None:   # 4차(단원 다시)가 단원·유형·성취기준 최종
                n4 += 1; c4 = changes(base, v4); vf, st = v4, '4차'
                for k in ('단원', '유형', '성취기준'):
                    if k in c4: fin[k] = c4[k]
                    else: fin.pop(k, None)
            # 규칙 0: 단원은 시험지 이름의 학년·대단원 안에서만(형순 님 11/27) → 밖이면 현재 그대로
            if '단원' in fin and not unit_ok(b.get('시험지'), fin['단원']):
                for k in ('단원', '유형', '성취기준'): fin.pop(k, None)
                nscope += 1
            # 편집자 정답(메타_사람정답.json)이 있으면 그것이 최종
            for k, v in (people.get(i) or {}).items():
                human[k] = v
                if v != cur.get(k): fin[k] = v
                else: fin.pop(k, None)
            # 규칙 1: 성취기준은 (최종) 단원의 대단원 표 안에서만, 산포도·상자그림·산점도는 고정
            fu = fin.get('단원', cur['단원']); fa = fin.get('성취기준', cur['성취기준'])
            want = FIXED_ACH.get(str(fu)[10:16]) or (fa if fa in allowed(fu) else best_ach(fu))
            if want and want != fa and '성취기준' not in human:
                if want != cur['성취기준']: fin['성취기준'] = want; rule['성취기준'] = f'{fa}는 이 대단원 성취기준이 아님(교육과정 표)'
                else: fin.pop('성취기준', None)
            # 규칙 2: 절대등급에는 '하' 없음
            fd = fin.get('난이도', cur.get('난이도'))
            if no_low(b.get('시험지')) and fd in ('하', '최하'): fin['난이도'] = '중'; rule['난이도'] = '절대등급에는 하가 없음'
            for k in ('단원', '유형', '성취기준', '난이도'):
                if k not in c1 and k not in fin: continue
                now = cur.get(k); p1 = c1.get(k, ''); fv = fin.get(k)
                if fv is not None and fv == now: fv = None
                if k in human and fv: 판정, conf, why = '사람', 1.0, '편집자가 적은 정답'
                elif k in rule and fv: 판정, conf, why = '규칙', 1.0, rule[k]; nrule += 1
                elif not st: 판정, conf, why = '(2차 없음)', v1.get('확신도', ''), v1.get('이유', '')
                elif fv is None: 판정, conf, why = '되돌림', vf.get('확신도', ''), vf.get('이유', '')
                elif fv == p1: 판정, conf, why = '동의', vf.get('확신도', ''), vf.get('이유', '') or v1.get('이유', '')
                else: 판정, conf, why = ('다른 제안' if p1 else '새 제안'), vf.get('확신도', ''), vf.get('이유', '')
                if st and 판정 not in ('규칙', '사람'): why = f'[{st}] ' + str(why or '')
                if v3 is not None and v3.get('그림봄'): why += ' (그림 봄)'
                line = [b.get('시험지'), it['번호'], i, k, show(k, now), show(k, fv) if fv else '', show(k, p1) if p1 else '', 판정, conf,
                        why + (' (후보 밖 코드)' if fv and k != '난이도' and 판정 != '규칙' and ok[k] and fv not in ok[k] else ''), cut(it['문제'].replace('\n', ' '), 160), now]
                (back if fv is None else rows).append(line)
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = '검토'
    head = ['반영(O/X)', '시험지', '번호', '문항ID', '항목', '현재', '최종 제안(고쳐도 됨)', '1차 제안', '판정(최종 단계)', '확신도', '이유', '문제 앞부분', 'CMS', '_현재코드']
    def sheet(ws, data, auto):
        ws.append(head)
        for x in data:
            conf = x[8] if isinstance(x[8], (int, float)) else 0
            o = 'O' if auto and ((conf >= a.기본반영 and x[7] in ('동의', '(2차 없음)')) or x[7] in ('규칙', '사람')) else ''
            ws.append([o] + x[:11] + [f'https://itemcms.dongahub.com/item/all/detail.donga?itemId={x[2]}', x[11]])
        for c in ws[1]: c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor='DDEBF7')
        for col, w in zip('ABCDEFGHIJKLMN', [9, 28, 6, 10, 8, 32, 32, 26, 10, 7, 30, 60, 8, 12]): ws.column_dimensions[col].width = w
        ws.freeze_panes = 'B2'; ws.auto_filter.ref = ws.dimensions
        for r in range(2, len(data) + 2): ws.cell(r, 13).hyperlink = ws.cell(r, 13).value; ws.cell(r, 13).value = '열기'
        for r in range(2, len(data) + 2):
            if ws.cell(r, 9).value in ('다른 제안', '새 제안'):
                for c in range(1, 15): ws.cell(r, c).fill = PatternFill('solid', fgColor='FFF2CC')
        ws.column_dimensions['N'].hidden = True
        if auto and data:
            dv = DataValidation(type='list', formula1='"O,X"', allow_blank=True); ws.add_data_validation(dv); dv.add(f'A2:A{len(data) + 1}')
    sheet(ws, rows, True)
    sheet(wb.create_sheet('AI가 되돌림(참고)'), back, False)
    s = wb.create_sheet('요약')
    cnt = collections.Counter(x[3] for x in rows); pj = collections.Counter(x[7] for x in rows + back)
    s.append(['확인한 문항', n_items]); s.append(['2차 검증한 문항', n2]); s.append(['3차(재검수) 문항', n3]); s.append(['규칙으로 고친 칸', nrule]); s.append(['최종 제안 건수', len(rows)])
    for k, v in cnt.most_common(): s.append([k, v])
    s.append([]); s.append(['2차 판정', '건수'])
    for k, v in pj.most_common(): s.append([k, v])
    s.append([]); s.append(['반영 칸', f'1차·2차가 같은 값이고 확신도 {a.기본반영} 이상이면 O로 미리 채움. 노란 줄(2차가 다른 값 제안)은 직접 확인. 제안 값을 고칠 때는 코드(앞부분)만 맞게 적으면 됨.'])
    s.append(['기준', '난이도는 하↔상(두 단계)만. 유형은 적당히 비슷하면 그대로. 단원은 교과서 단원 체계 기준.'])
    if os.path.exists(REVIEW):
        bak = REVIEW.replace('.xlsx', f'_이전_{datetime.datetime.now():%m%d_%H%M}.xlsx'); shutil.copy2(REVIEW, bak); print('이전 검토 파일 백업:', os.path.basename(bak))
    wb.save(REVIEW)
    print(f'4차(단원 다시) {n4}문항 · 시험지 단원 밖이라 되돌린 단원 {nscope}건 · 사람 정답 {len(people)}문항')
    print(f'확인 {n_items}문항(2차 {n2}, 3차 {n3}, 규칙 {nrule}) · 최종 제안 {len(rows)}건 ({", ".join(f"{k} {v}" for k, v in cnt.most_common())}) · AI가 되돌림 {len(back)}건 → {REVIEW}')

# ───────── 우선순위: 사람이 볼 양 줄이기 ─────────
def cmd_우선순위(a):
    """메타검토.xlsx에 '확인 순서'(1 꼭 확인 / 2 표본 확인 / 3 단원 따라감)와 '단원 패턴' 시트를 붙임. O/X 값은 그대로 둠."""
    import random
    from openpyxl.styles import PatternFill, Font
    if not os.path.exists(REVIEW): sys.exit('메타검토.xlsx가 없습니다(정리 먼저).')
    wb0 = openpyxl.load_workbook(REVIEW)
    rows = [list(r) for r in wb0.worksheets[0].iter_rows(min_row=2, values_only=True)]
    head = [c.value for c in wb0.worksheets[0][1]][:14]
    rows = [r[:14] + [None] * (14 - len(r[:14])) for r in rows]
    nm = lambda x: str(x or '').split(' ', 1)[1] if ' ' in str(x or '') else str(x or '')
    unit = {r[3]: r for r in rows if r[4] == '단원'}
    def pat(r):
        u = unit.get(r[3])
        return f'{nm(u[5])} → {nm(u[6])}' if u else ''
    def tier(r):
        c = r[9] if isinstance(r[9], (int, float)) else 0
        if r[8] in ('규칙', '사람'): return 0
        if r[4] == '난이도': return 0   # 형순 님(11/27): 난이도는 AI가 고쳐도 됨 → 자동 O
        if r[8] not in ('동의', '(2차 없음)') or c < a.기본반영 or r[4] == '난이도': return 1
        if r[4] == '단원': return 1 if str(r[5])[:14] != str(r[6])[:14] else 2   # 대단원이 바뀌면 꼭 확인
        return 3 if r[3] in unit else 2
    for r in rows: r += [tier(r), pat(r)]
    # 1번 줄이기(형순 님: 단원은 엄격, 유형은 비슷하면 통과): 단원은 패턴마다 대표 2줄만 1번,
    # 단원이 바뀐 문항의 유형·성취기준은 3번(단원 따라감), 나머지 유형·성취기준은 2번(표본). 내려간 줄은 O로 채움.
    seen = collections.Counter()
    for r in sorted([r for r in rows if r[14] == 1 and r[4] == '단원'], key=lambda r: (r[9] if isinstance(r[9], (int, float)) else 0)):
        seen[r[15]] += 1
        if seen[r[15]] > 2: r[14] = 2; r[10] = f'[패턴 대표 따라감] {r[10] or ""}'
    for r in rows:
        if r[14] == 1 and r[4] in ('유형', '성취기준'): r[14] = 3 if r[3] in unit else 2
        if r[14] in (0, 2, 3) and not r[0] and r[8] != '되돌림': r[0] = 'O'
    rows.sort(key=lambda r: (r[14], r[15] or 'ㅎ', r[1] or '', r[3], r[4]))
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = '검토'
    ws.append(head + ['확인 순서', '단원 패턴'])
    for r in rows: ws.append(r)
    fills = {0: 'E2EFDA', 1: 'FCE4D6', 2: 'FFFFFF', 3: 'EDEDED'}
    for i, r in enumerate(rows, 2):
        if r[14] in (0, 1):
            for c in range(1, 17): ws.cell(i, c).fill = PatternFill('solid', fgColor=fills[r[14]])
        if r[12] and str(r[12]).startswith('http'): ws.cell(i, 13).hyperlink = r[12]; ws.cell(i, 13).value = '열기'
    for c in ws[1]: c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor='DDEBF7')
    for col, w in zip('ABCDEFGHIJKLMNOP', [9, 28, 6, 10, 8, 32, 32, 26, 10, 7, 30, 60, 8, 12, 8, 40]): ws.column_dimensions[col].width = w
    ws.column_dimensions['N'].hidden = True; ws.freeze_panes = 'B2'; ws.auto_filter.ref = ws.dimensions
    # 단원 패턴: 같은 '현재 → 제안'을 한 줄로. X면 그 패턴(단원+따라 바뀐 유형·성취기준) 전부 반영 안 함
    g = collections.defaultdict(list)
    for r in rows:
        if r[4] == '단원': g[r[15]].append(r)
    ps = wb.create_sheet('단원 패턴')
    ps.append(['패턴 반영(O/X)', '건수', '현재 단원 → 제안 단원', '대단원 바뀜', '꼭 확인 건수', '예시1', '예시2', '예시3', '예시 CMS'])
    for k, v in sorted(g.items(), key=lambda kv: -len(kv[1])):
        ex = random.Random(k).sample(v, min(3, len(v)))
        ps.append(['', len(v), k, 'O' if str(v[0][5])[:14] != str(v[0][6])[:14] else '', sum(1 for x in v if x[14] == 1)]
                  + [f'{x[1]} {x[2]}번: {cut(x[11], 120)}' for x in ex] + [''] * (3 - len(ex)) + [' '.join(f'itemId={x[3]}' for x in ex)])
    for c in ps[1]: c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor='DDEBF7')
    for col, w in zip('ABCDEFGHI', [10, 6, 60, 8, 8, 50, 50, 50, 30]): ps.column_dimensions[col].width = w
    ps.freeze_panes = 'D2'; ps.auto_filter.ref = ps.dimensions
    # 표본: 2번(표본 확인) 중 무작위 60줄
    sp = wb.create_sheet('표본 60')
    sp.append(head[:13] + ['확인 순서', '단원 패턴', '맞음(O/X)'])
    for r in random.Random(1).sample([r for r in rows if r[14] == 2], min(60, sum(1 for r in rows if r[14] == 2))):
        sp.append(r[:13] + r[14:16] + [''])
    for x in wb0.worksheets[1:]:
        if x.title in ('검토', '단원 패턴', '표본 60'): continue
        y = wb.create_sheet(x.title)
        for r in x.iter_rows(values_only=True): y.append(list(r))
    cnt = collections.Counter(r[14] for r in rows)
    sm = wb['요약'] if '요약' in wb.sheetnames else wb.create_sheet('요약')
    sm.append([]); sm.append(['확인 순서', '줄 수', '뜻'])
    sm.append([0, cnt[0], '규칙(초록): 교육과정 성취기준표·절대등급 하 없음 → 확인 불필요'])
    sm.append([1, cnt[1], '꼭 확인: 최종 AI가 1차와 다름 / 확신도 낮음 / 대단원이 바뀜 / 난이도'])
    sm.append([2, cnt[2], '표본 확인: 1·2차 동의, 같은 대단원 안 단원 변경 또는 유형·성취기준만 변경 → 표본 60 시트로 정확도 확인'])
    sm.append([3, cnt[3], '단원 따라감: 단원이 바뀌어서 유형·성취기준이 같이 바뀐 것(단원 줄을 보면 됨)'])
    bak = REVIEW.replace('.xlsx', f'_이전_{datetime.datetime.now():%m%d_%H%M}.xlsx'); shutil.copy2(REVIEW, bak)
    wb.save(REVIEW)
    print(f'확인 순서 1: {cnt[1]}줄 · 2: {cnt[2]}줄 · 3: {cnt[3]}줄 · 단원 패턴 {len(g)}개 → {REVIEW} (이전: {os.path.basename(bak)})')

# ───────── 반영 → 원래 양식 6개 파일 ─────────
def cmd_반영(a):
    if not os.path.exists(REVIEW): sys.exit('메타검토.xlsx가 없습니다(정리 먼저).')
    M = META(); tname, *_ = catalogs(M)
    wbr = openpyxl.load_workbook(REVIEW); ws = wbr.worksheets[0]
    noX = set()   # '단원 패턴' 시트에서 X 한 패턴
    if '단원 패턴' in wbr.sheetnames:
        for r in wbr['단원 패턴'].iter_rows(min_row=2, values_only=True):
            if str(r[0] or '').strip().upper() == 'X': noX.add(r[2])
    ch = collections.defaultdict(dict)   # 문항ID → {항목: 새 값}
    for r in ws.iter_rows(min_row=2, values_only=True):
        if str(r[0] or '').strip().upper() != 'O': continue
        if len(r) > 15 and r[15] and r[15] in noX and (r[4] == '단원' or r[14] == 3): continue
        i, k, new = str(r[3]), r[4], str(r[6] or '').strip().split(' ')[0]
        if k == '난이도': new = str(r[6] or '').strip()
        if new: ch[i][k] = new
    if not ch: sys.exit('반영=O 인 줄이 없습니다.')
    # 바꿀 값의 '본보기 줄': 같은 코드를 이미 쓰는 문항 줄을 그대로 복사(자료형·열 구성 그대로)
    tmpl = {k: {} for k in ('unit', 'ach', 'dom')}
    for k, col in (('unit', 1), ('ach', 1), ('dom', 1)):
        for i, row in M[k].items(): tmpl[k].setdefault(str(row[col]), row)
    dom_by = {}
    for row in M['dom'].values(): dom_by.setdefault((str(row[7]), row[9]), row)
    achs = {str(row[15]): row for row in M['ach'].values()}
    def _int(x):
        try: return int(x)
        except Exception: return x
    for code, ref in M['achref'].items():   # 한 번도 안 쓰인 성취기준(예: 9수04-08)은 참고표로 만듦
        if code not in achs and len(ref) >= 14:
            achs[code] = [None, ref[12], _int(ref[0]), _int(ref[1]), ref[2], ref[3], ref[4], _int(ref[5]), _int(ref[6]), ref[7], _int(ref[8]), ref[9], _int(ref[10]), ref[11], ref[12], ref[13]]
    plan = collections.defaultdict(dict); errs = []
    for i, c in ch.items():
        if i not in M['item']: errs.append([i, '', '문항ID 없음']); continue
        if '난이도' in c:
            if c['난이도'] in LV_R: plan['item'][i] = {6: LV_R[c['난이도']]}
            else: errs.append([i, '난이도', c['난이도']])
        if '단원' in c:
            t = tmpl['unit'].get(c['단원']); ref = M['unitref'].get(c['단원'])
            if t: plan['unit'][i] = {j: t[j] for j in range(1, len(t))}
            elif ref: plan['unit'][i] = dict(enumerate([c['단원'], ref[0]] + ref[1:17], 1))
            else: errs.append([i, '단원', c['단원']])
        if '유형' in c:
            if c['유형'] in tname: plan['type'][i] = {1: c['유형'], 2: tname[c['유형']]}
            else: errs.append([i, '유형', c['유형']])
        if '성취기준' in c:
            t = achs.get(c['성취기준'])
            if not t: errs.append([i, '성취기준', c['성취기준']])
            else:
                plan['ach'][i] = {j: t[j] for j in range(1, len(t))}
                cur = M['dom'][i]
                if cur[9] != t[9]:   # 내용영역은 성취기준 영역을 따라감(학년은 그대로)
                    d = dom_by.get((str(cur[7]), t[9]))
                    if d: plan['dom'][i] = {j: d[j] for j in range(1, len(d))}
                    else: errs.append([i, '내용영역', t[9]])
    out = os.path.join(ROOT, f'메타정보_수정본_{datetime.datetime.now():%y%m%d_%H%M}'); os.makedirs(out, exist_ok=True)
    keycol = {'item': 5, 'unit': 0, 'type': 0, 'ach': 0, 'dom': 0}
    log = []
    for k in FILES:
        src = meta_path(k); dst = os.path.join(out, os.path.basename(src))
        if k not in plan: shutil.copy2(src, dst); continue
        print(f'{os.path.basename(src)} 고치는 중…')
        wb = openpyxl.load_workbook(src); sh = wb.worksheets[0]; todo = plan[k]; hit = 0
        for row in sh.iter_rows(min_row=3):
            i = str(row[keycol[k]].value)
            if i in todo:
                for j, v in todo[i].items():
                    if row[j].value != v: log.append([k, i, sh.cell(2, j + 1).value, row[j].value, v]); row[j].value = v
                hit += 1
        wb.save(dst); print(f'  {hit}줄')
    with open(os.path.join(out, '_바뀐칸.csv'), 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.writer(fh); w.writerow(['파일', '문항ID', '열', '전', '후']); w.writerows(log)
        if errs: w.writerow([]); w.writerow(['반영 못 함']); w.writerows(errs)
    print(f'\n바뀐 칸 {len(log)}개, 못 함 {len(errs)}건 → {out}\n(받은 6개 파일과 시트·열 구성 같음. _바뀐칸.csv는 전달하지 말고 확인용)')

def cmd_상태(a):
    B = bundles(); t = tag(a.모델)
    tot = sum(len(v) for v in B.values()); left = sum(remaining(n, B[n], t) for n in B)
    print(f'묶음 {len(B)}개 · {tot}문항 중 {tot - left} 완료')

def main():
    global META_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument('명령', choices=['점검', '준비', '2차준비', '3차준비', '4차준비', '교차준비', '교차정리', '재검수준비', '재검수정리', '전수준비', '전수정리', '삼각비준비', '삼각비정리', '매쓰티어준비', '매쓰티어정리', '실행', '정리', '우선순위', '반영', '상태'])
    ap.add_argument('--2차', dest='차2', action='store_true', help='실행/상태: 2차 검증 묶음으로')
    ap.add_argument('--3차', dest='차3', action='store_true', help='실행/상태: 3차(재검수) 묶음으로')
    ap.add_argument('--4차', dest='차4', action='store_true', help='실행/상태: 4차(단원 다시) 묶음으로')
    ap.add_argument('--재검수', dest='재검수', action='store_true', help='실행/상태: 12/1 재검수 묶음으로')
    ap.add_argument('--삼각비', dest='삼각비', action='store_true', help='실행/상태: 12/17 삼각비(매쓰티어 참고) 묶음으로')
    ap.add_argument('--매쓰티어', dest='매쓰티어', action='store_true', help='실행/상태: 12/17 나머지 단원(매쓰티어 참고) 묶음으로')
    ap.add_argument('--원본', default='', help='매쓰티어준비: 다른 의견을 읽을 전수의견 xlsx(기본 가장 새것)')
    ap.add_argument('--전수', dest='전수', action='store_true', help='실행/상태: 12/12 전체 단원·유형 의견 묶음으로')
    ap.add_argument('--교차', dest='교차', action='store_true', help='실행/상태: 교차 검수 묶음으로')
    ap.add_argument('--엔진', default='codex', choices=['codex', 'claude'], help='실행: codex(ChatGPT 로그인) 또는 claude(Claude Code 로그인)')
    ap.add_argument('--검토', default='', help='교차준비: 최종 값을 읽을 검토 파일(기본 메타_수정기록_1128.xlsx)')
    ap.add_argument('--심사', default='gpt-6.1-sol,claude-opus-5-5|claude-sonnet-5-5|gpt-6.2-sol', help='교차정리: 비교할 모델들(a|b = 한 자리)')
    ap.add_argument('--단원만', action='store_true', help='실행(교차): 단원·성취기준이 바뀐 문항이 든 묶음만')
    ap.add_argument('--이미', default='', help='실행: 이 모델들 결과가 있는 문항은 건너뜀(쉼표)')
    ap.add_argument('--전부', action='store_true', help='2차준비: 1차에서 안 바꾼 문항도 모두 2차로')
    ap.add_argument('--그림만', action='store_true', help='3차준비: 그림 없이 본 문항 중 이제 캡처가 있는 것만 다시')
    ap.add_argument('시험지', nargs='*')
    ap.add_argument('--메타폴더', default=META_DIR)
    ap.add_argument('--크기', type=int, default=25, help='묶음당 문항 수')
    ap.add_argument('--B', default='', help='계정 B의 CODEX_HOME(예: D:\\codex_B)')
    ap.add_argument('--A안씀', action='store_true')
    ap.add_argument('--창', type=int, default=3, help='계정당 동시 실행 수')
    ap.add_argument('--묶음', default='')
    ap.add_argument('--모델', default='gpt-6.1-terra')
    ap.add_argument('--강도', default='high')
    ap.add_argument('--한도대기', type=int, default=60)
    ap.add_argument('--codex인자', default='')
    ap.add_argument('--기본반영', type=float, default=0.8, help='정리: 확신도 이 값 이상은 반영 칸을 O로')
    a = ap.parse_args(); META_DIR = a.메타폴더
    EXTRA.extend(x.strip() for x in a.이미.split(',') if x.strip())
    if a.단원만: ONLY.update(('단원', '성취기준'))
    global WORK, RES, LOG
    if a.차2 and a.명령 in ('실행', '상태'):
        WORK = W2; RES = os.path.join(W2, '결과'); LOG = os.path.join(W2, 'log')
    if a.차3 and a.명령 in ('실행', '상태'):
        WORK = W3; RES = os.path.join(W3, '결과'); LOG = os.path.join(W3, 'log')
    if a.차4 and a.명령 in ('실행', '상태'):
        WORK = W4; RES = os.path.join(W4, '결과'); LOG = os.path.join(W4, 'log')
    if a.재검수 and a.명령 in ('실행', '상태'):
        WORK = W6; RES = os.path.join(W6, '결과'); LOG = os.path.join(W6, 'log')
    if a.삼각비 and a.명령 in ('실행', '상태'):
        WORK = W8; RES = os.path.join(W8, '결과'); LOG = os.path.join(W8, 'log')
    if a.매쓰티어 and a.명령 in ('실행', '상태'):
        WORK = W9; RES = os.path.join(W9, '결과'); LOG = os.path.join(W9, 'log')
    if a.전수 and a.명령 in ('실행', '상태'):
        WORK = W7; RES = os.path.join(W7, '결과'); LOG = os.path.join(W7, 'log')
    if a.교차 and a.명령 in ('실행', '상태'):
        WORK = W5; RES = os.path.join(W5, '결과'); LOG = os.path.join(W5, 'log')
    globals()['cmd_' + a.명령](a)

if __name__ == '__main__':
    main()
