# -*- coding: utf-8 -*-
"""개발팀 문항 원문(엑셀) 검수: 준비 → (그림) → 실행(Codex 묶음 병렬) → 정리.

  python dbcheck.py 준비 --xlsx "문항.xlsx" --비번 1234 [--크기 40]
  python dbcheck.py 그림                     # 문항 그림 받기(선택, 그림 보며 풀게)
  python dbcheck.py 실행 --창 4 --모델 gpt-6.3-astra --강도 medium
  python dbcheck.py 정리                     # 검수결과.xlsx
  python dbcheck.py 상태
작업 폴더는 이 파일 옆 '작업' (--작업 으로 바꿈). 실행은 언제 멈춰도 이어 함.
"""
import argparse, concurrent.futures as cf, datetime, hashlib, html, io, json, os, re, shutil
import subprocess, sys, threading, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
NOWIN = {'creationflags': 0x08000000} if os.name == 'nt' else {}   # Windows: 새 콘솔 창 안 띄움
CMS = 'https://itemcms.dongahub.com/item/all/detail.donga?itemId='
IMGBASE = 'https://items.dongahub.com/itembank'
CIRC = '①②③④⑤⑥⑦⑧⑨⑩'


def need(mod, pkg):
    try:
        return __import__(mod)
    except ImportError:
        subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', pkg])
        return __import__(mod)


def J(p, d=None):
    try:
        with open(p, encoding='utf-8') as f: return json.load(f)
    except Exception: return d


def W(p, o):
    t = p + '.tmp'
    with open(t, 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(t, p)


# ---------- HTML → 글 ----------
def h2t(s):
    if not s: return ''
    s = re.sub(r'<img[^>]*data-asset-id="([^"]+)"[^>]*>', r' [그림 \1] ', s)
    s = re.sub(r'<img[^>]*>', ' [그림] ', s)
    s = re.sub(r'<br\s*/?>', '\n', s)
    s = re.sub(r'</(p|div|tr|li|h\d)>', '\n', s)
    s = re.sub(r'</t[dh]>', ' | ', s)
    s = re.sub(r'<[^>]+>', '', s)
    s = html.unescape(s).replace('\xa0', ' ')
    s = re.sub(r'[ \t]+', ' ', s)
    s = re.sub(r' *\| *\n', '\n', s)
    return re.sub(r'\n\s*\n+', '\n', s).strip()


def leaves(a):
    if not isinstance(a, dict): return []
    if a.get('rule_type') == 'VALUE': return [[x.get('value', '') for x in a.get('allowed_answer', [])]]
    out = []
    for n in a.get('nodes') or []: out += leaves(n)
    return out


def omr_short(o):
    """OMR 칸을 읽기 쉬운 한 줄로."""
    out = []
    for i, f in enumerate(o or []):
        t = f.get('type') or ('객관식' if f.get('options') else '?')
        s = t
        if f.get('title'): s += ' ' + str(f['title'])
        if f.get('pre_text'): s = f"{s} 앞[{f['pre_text'].get('value', '')}]"
        if f.get('post_text'): s = f"{s} 뒤[{f['post_text'].get('value', '')}]"
        if f.get('options') and t not in ('객관식', 'BUTTON'): s += ' 보기[' + ' / '.join(x.get('value', '') for x in f['options']) + ']'
        if f.get('delimiter'): s += f" 구분[{f['delimiter']}]"
        if f.get('left_fields'): s += ' 왼쪽[' + ' / '.join(x.get('value', '') for x in f['left_fields']) + ']'
        if f.get('right_fields'): s += ' 오른쪽[' + ' / '.join(x.get('value', '') for x in f['right_fields']) + ']'
        out.append(f'{i + 1}) {s}')
    return '; '.join(out)


# ---------- 규칙 검사(AI 없이) ----------
def norm(s):
    s = html.unescape(s or '')
    s = s.replace('\\dfrac', '\\frac').replace('\\tfrac', '\\frac').replace('\\leq', '\\le').replace('\\geq', '\\ge')
    for x, y in (('\\not=', '\\ne'), ('\\neq', '\\ne'), ('\\bar', '\\overline'), ('∠', '\\angle'), ('△', '\\triangle'),
                 ('⫽', '//'), ('\\sslash', '//'), ('\\mathrel{/\\!\\!/}', '//'), ('\\mid', '|'), ('\\vert', '|'), ('\\lvert', '|'), ('\\rvert', '|'),
                 ('\\operatorname', ''), ('\\times', '×'), ('\\div', '÷'), ('_{}', '')):
        s = s.replace(x, y)
    s = re.sub(r'\[그림[^\]]*\]', '', s).replace('\\lt', '<').replace('\\gt', '>').replace('➜', '').replace('→', '')
    s = s.replace('\\leqq', '\\le').replace('\\geqq', '\\ge').replace('≤', '\\le').replace('≥', '\\ge').replace('∶', ':')
    s = re.sub(r'\\(hspace|vspace)\{[^{}]*\}', '', s)
    s = re.sub(r'\\(mathrm|text|rm|it|mathit|bf)\s*\{([^{}]*)\}', r'\2', s)
    s = re.sub(r'\\(rm|it|mathrm|left|right|displaystyle|,|;|!|quad|qquad|cdot\b)', lambda m: '·' if m.group(1) == 'cdot' else '', s)
    s = re.sub(r'\\frac\s*(\d)(\d)', r'\\frac{\1}{\2}', s)
    s = re.sub(r'\\sqrt\s*(\d)', r'\\sqrt{\1}', s)
    for ch in '~${}\\':
        s = s.replace(ch, '')
    return re.sub(r'\s+', '', s)


def rule_check(it):
    """돌려줌: [(구분, 설명)]"""
    P = []
    a, o, t, at = it['_ans'], it['_omr'], it['유형코드'], it['정답칸']
    if a is None: return [('정답 JSON 없음', '채점 정답(answer)이 비어 있음')]
    if a.get('rule_type') == 'MANUAL': return []
    L = leaves(a)
    if not L: P.append(('정답 JSON 비어 있음', 'allowed_answer 없음'))
    if any(v.strip() == '정답' for g in L for v in g): P.append(('정답 값이 "정답"', '채점 정답 값이 실제 답이 아니라 "정답"이라는 글자'))
    if any(v != v.strip() for g in L for v in g): P.append(('정답 값 앞뒤 공백', ' / '.join(repr(v) for g in L for v in g if v != v.strip())))
    if not at.strip() and t != 'SBMALD': P.append(('정답칸 비어 있음', '정답(answerText)이 비어 있음'))
    if t.endswith('CN'):  # 객관식
        nch = len(it['보기'])
        av = [v.strip() for g in L for v in g]
        atv = re.findall('[' + CIRC + ']', at)
        if sorted(set(av)) != sorted(set(atv)): P.append(('객관식 정답 불일치', f'정답칸 {",".join(atv) or "-"} / 채점 {",".join(av)}'))
        if nch and any(v in CIRC and CIRC.index(v) + 1 > nch for v in av): P.append(('정답 번호가 보기 수보다 큼', f'보기 {nch}개, 채점 {",".join(av)}'))
        if t.startswith('OBS') and len(set(av)) > 1 and a.get('rule_type') != 'VALUE': P.append(('단일선택인데 정답 여러 개', ','.join(av)))
        if t.startswith('OBS') and len(atv) > 1: P.append(('단일선택인데 정답칸 번호 여러 개', at[:60]))
        if t.startswith('OBM') and len(set(av)) < 2: P.append(('복수선택인데 정답 1개', ','.join(av)))
        if nch == 0: P.append(('객관식인데 보기 없음', '선택지(choices) 0개'))
    sh = it.get('화면보기') or []
    if sh and it['보기']:
        if len(sh) != len(it['보기']): P.append(('보기 두 벌 수 다름', f"choices {len(it['보기'])}개 / 문제 HTML 안 보기 {len(sh)}개"))
        for k, (x, y) in enumerate(zip(it['보기'], sh)):
            if norm(x) != norm(y): P.append(('보기 두 벌 다름', f"{CIRC[k] if k < 10 else k + 1} choices「{x[:80]}」 / 문제 HTML「{y[:80]}」"))
    else:
        # 칸 수
        if o and len(o) != len(L) and not any(f.get('delimiter') or f.get('multi_flag') for f in o) and not (len(L) == 1 and L[0] == ['정답']):
            P.append(('OMR 칸 수와 정답 수 다름', f'OMR {len(o)}칸 / 정답 {len(L)}개'))
        # 보기가 있는 칸: 정답이 보기 안에 있나
        for i, f in enumerate(o or []):
            opts = [x.get('value', '') for x in f.get('options') or []]
            if opts and i < len(L) and not any(norm(v) in [norm(x) for x in opts] for v in L[i]):
                P.append(('정답이 OMR 보기에 없음', f'{i + 1}번 칸 정답 {L[i][:2]} / 보기 {opts}'))
        # 주관식 단답: 정답칸 글과 채점 값
        if t.startswith('SBSA') and len(L) == 1 and L[0] != ['정답']:
            if any(norm(v) in ('풀이참조', '풀이참고', '해설참조') for v in L[0]):
                P.append(('채점 값이 "풀이 참조"', f'정답칸 {at[:60]}'))
            elif '[그림' in at:
                pass  # 정답이 그림
            elif not any(norm(v) and norm(v) in norm(at) for v in L[0]):
                P.append(('정답칸과 채점 값 다름', f'정답칸 {at[:60]} / 채점 {L[0][:3]}'))
    s = it['문제'] + ' '.join(it.get('화면보기') or []) + it['정답칸'] + it['해설'] + ' '.join(it['보기'])
    bad = re.findall('[\u1735\u1736\ufffd\ue000-\uf8ff]', s)
    if bad: P.append(('깨진 글자', ' '.join(sorted(set('U+%04X' % ord(c) for c in bad)))))
    for nm in ('문제', '해설', '정답칸'):
        if it[nm].count('$') % 2: P.append(('$ 짝 안 맞음', nm))
    return P


# ---------- 준비 ----------
def cmd_prep(a):
    os.makedirs(a.작업, exist_ok=True)
    raw = open(a.xlsx, 'rb').read()
    if raw[:4] != b'PK\x03\x04':
        msc = need('msoffcrypto', 'msoffcrypto-tool')
        of = msc.OfficeFile(io.BytesIO(raw)); of.load_key(password=a.비번)
        buf = io.BytesIO(); of.decrypt(buf); raw = buf.getvalue()
    opx = need('openpyxl', 'openpyxl')
    ws = opx.load_workbook(io.BytesIO(raw), read_only=True).worksheets[0]
    hdr, items, SET = None, [], {}
    for r in ws.iter_rows(values_only=True):
        if hdr is None:
            if r and 'item_id' in [str(x).strip() for x in r]: hdr = [str(x).strip() for x in r]
            continue
        if not r or not r[hdr.index('item_id')]: continue
        R = dict(zip(hdr, r))
        def pj(s, d):
            try: return json.loads(s) if s and str(s).strip()[:1] in '{[' else d
            except Exception: return d
        q = pj(R.get('question_data'), {}) or {}
        if q.get('passageKey'): SET[str(R['item_id'])] = q['passageKey']
        if a.세트만: continue
        c = q.get('content', {}) or {}
        assets = q.get('assets') or []
        qh = c.get('questionHtml') or ''
        m = re.search(r'<d-choicewrapper.*?</d-choicewrapper>', qh, re.S)
        shown = [h2t(x) for x in re.findall(r'<d-choicecount[^>]*>(.*?)</d-choicecount>', m.group(0), re.S)] if m else []
        if m: qh = qh.replace(m.group(0), '')
        it = {
            'id': str(R['item_id']), '버전': str(R.get('item_detail_id') or ''), '유형코드': str(R.get('question_type') or ''),
            '난이도': str(R.get('difficulty') or ''),
            '문제': h2t(qh) or c.get('promptText', ''),
            '화면보기': shown,
            '보기': [h2t(x) if '<' in x else x for x in (c.get('choices') or [])],
            '정답칸': h2t(c.get('correctHtml')) or c.get('answerText', ''),
            '해설': h2t(c.get('explanationHtml')) or c.get('explanationText', ''),
            '채점기준': h2t(c.get('gradingCriteriaHtml')),
            '모범답안': h2t(c.get('modelAnswerHtml')),
            '_ans': pj(R.get('answer'), None), '_omr': pj(R.get('omr'), []),
            '그림': [{'k': x.get('assetId', ''), 'role': x.get('role', ''),
                      'url': x['path'] if x.get('path', '').startswith('http') else IMGBASE + x.get('path', '')} for x in assets if x.get('path')],
        }
        it['규칙'] = rule_check(it)
        items.append(it)
    W(os.path.join(a.작업, '세트.json'), SET)
    print(f'세트 문항(공통 발문 따로) {len(SET)}개 → 세트.json')
    if a.세트만: return
    print(f'문항 {len(items)}개 읽음')
    W(os.path.join(a.작업, '문항.json'), items)
    # 묶음
    bd = os.path.join(a.작업, '묶음'); os.makedirs(bd, exist_ok=True)
    os.makedirs(os.path.join(a.작업, '결과'), exist_ok=True)
    for f in os.listdir(bd): os.remove(os.path.join(bd, f))
    TN = {'SBSANM': '주관식 단답', 'SBMANM': '주관식 여러 답', 'OBSACN': '객관식 하나', 'OBMACN': '객관식 여럿', 'OBSAOX': 'OX', 'OBMAOX': 'OX 여럿', 'ESBA00': '서술형'}
    n = 0
    for i in range(0, len(items), a.크기):
        n += 1
        out = []
        for it in items[i:i + a.크기]:
            L = leaves(it['_ans'])
            e = {'id': it['id'], '형식': TN.get(it['유형코드'], it['유형코드']), '문제': it['문제']}
            if it['보기']: e['보기'] = [f'{CIRC[k] if k < 10 else k + 1} {x}' for k, x in enumerate(it['보기'])]
            sh = it['화면보기']
            if sh and [norm(x) for x in sh] != [norm(x) for x in it['보기']]:
                e['문제HTML안보기'] = [f'{CIRC[k] if k < 10 else k + 1} {x}' for k, x in enumerate(sh)]
            e['정답칸'] = it['정답칸']
            e['채점정답'] = ('사람 채점(MANUAL)' if (it['_ans'] or {}).get('rule_type') == 'MANUAL' else
                         ' ; '.join(f'{k + 1}) ' + ' 또는 '.join(g) for k, g in enumerate(L)))
            e['OMR'] = omr_short(it['_omr'])
            if it['id'] in SET: e['세트문항'] = '예 — 공통 발문(지문)은 이 자료에 없음. 발문이 없거나 "위 문제"를 가리켜도 지적하지 말 것'
            e['해설'] = it['해설']
            if it['채점기준']: e['채점기준'] = it['채점기준']
            if it['모범답안']: e['모범답안'] = it['모범답안']
            if it['그림']: e['그림파일'] = [f"img/{it['id']}_{g['k']}.png ({g['role']})" for g in it['그림']]
            if it['규칙']: e['기계검사'] = [f'{x}: {y}' for x, y in it['규칙']]
            out.append(e)
        W(os.path.join(bd, f'묶음_{n:04d}.json'), out)
    with open(os.path.join(a.작업, 'AGENTS.md'), 'w', encoding='utf-8') as f: f.write(AGENTS + rules_text())
    nr = sum(1 for it in items if it['규칙'])
    print(f'묶음 {n}개(묶음당 {a.크기}) → {bd}\n기계 검사 걸린 문항 {nr}개')


def rules_text():
    for p in (os.path.join(HERE, '규칙집.md'), os.path.join(HERE, '..', '루프', '규칙집.md')):
        if os.path.exists(p): return '\n\n---\n# 공통 규칙집\n' + open(p, encoding='utf-8').read()
    return ''


AGENTS = r'''# 문항 원문 검수 (개발팀 DB 원문)

이 폴더의 `묶음/묶음_NNNN.json`은 중학 수학 문제은행 문항들이다(개발팀 DB에서 뽑은 글. HTML 태그는 글로 바꿈, 표 칸은 ` | `).
"묶음 NNNN 해 줘"라고 하면 그 묶음의 **모든 문항**을 검수해서 `결과/묶음_NNNN.json` 한 파일만 쓴다. 중간 보고·질문 없이 끝까지 하고, 다른 파일은 고치지 않는다.

## 각 문항에서 볼 것
1. **직접 풀기**: 해설을 보기 전에 문제를 직접 풀어 답을 낸다. 그림이 필요하면 `그림파일`(있으면 `img/` 아래 PNG)을 열어 본다. 그림 파일이 없고 그림 없이는 못 풀면 '판단불가'.
2. **정답 확인**: 내 답과 `정답칸`, `채점정답`(자동 채점에 쓰는 값), `OMR`(학생 입력 칸)이 서로 맞는지.
   - 채점정답은 학생 입력과 비교하는 값이다. 값이 정답과 다르거나, 빠졌거나, 다른 칸 순서로 들어가 있으면 '채점 오류'.
   - OMR 칸 수·앞뒤 글(단위 등)·보기가 정답과 안 맞으면 '채점 오류'. 단위가 OMR 뒤 글에 있으면 정답 값에는 단위가 없어도 된다.
   - 채점정답이 "정답"이라는 글자뿐이면 '채점 오류'로 적되 설명에 "정답 값 없음"이라 쓴다.
3. **문제·해설 오류**: 조건 모순, 답이 여러 개/없음, 해설 계산 실수, 해설 결론과 정답칸 불일치, 보기 번호 잘못, 깨진 글자·명령어(예: `ITa`, `᜶`), 수식 오타.
4. `문제HTML안보기`가 있으면 DB에 보기가 두 벌(`보기`=choices, `문제HTML안보기`=문제 HTML 안에 들어 있는 보기)인데 서로 다른 것이다. 어느 쪽이 맞는지(정답·해설과 맞는 쪽) 판단해 `구분: 보기 불일치`, `곳: 보기`로 적고 `지금`에 두 글, `고칠안`에 맞는 글을 쓴다. 공백·글꼴만 다르면 무시.
5. `기계검사` 줄이 있으면 사람이 아닌 프로그램이 의심한 것이다. 진짜 문제인지 판단해서 맞으면 지적에 넣고, 아니면 무시한다.

## 지적하지 않는 것
`세트문항` 표시가 있는 문항의 발문 없음·"위 문제/위 그림" 참조(공통 발문은 따로 있음). 수식 안 `{\it x}`·`{{\it a}}` 같은 기울임 명령(화면에 똑같이 보임).
띄어쓰기·공백, 글꼴(정체/기울임), `\left`·`\right`, 표기 관습(22.7××× 등), 문장 다듬기 제안, 문제 난이도, ` | ` 표 칸 구분, `[그림 img-1]` 자리 표시, 채점기준의 배점 비율.
같은 답을 다른 꼴로 쓴 것(1/2와 \frac{1}{2}, x\ge3과 3\le x)은 맞다.

## 결과 파일 형식 (`결과/묶음_NNNN.json`)
묶음의 모든 문항을 같은 순서로 넣은 JSON 배열:
```json
[
 {"id": "2217731", "내답": "(1) 2 (2) 7 ...", "판정": "깨끗"},
 {"id": "2224669", "내답": "③", "판정": "고칠것",
  "지적": [{"구분": "정답 오류", "곳": "정답칸·채점정답", "지금": "②", "고칠안": "③", "근거": "x=3일 때 ...", "확신": "높음"}]},
 {"id": "2233428", "내답": "", "판정": "판단불가", "이유": "그림 없이 길이를 알 수 없음"}
]
```
- 판정: `깨끗` / `고칠것` / `판단불가` 중 하나.
- 구분: `정답 오류`(정답 자체가 틀림) / `채점 오류`(정답은 맞는데 채점정답·OMR이 틀림) / `문제 오류` / `해설 오류` / `오타·깨짐` / `보기 불일치`.
- 곳: 문제·보기·정답칸·채점정답·OMR·해설·채점기준 중.
- 지금: 지금 글을 짧게 그대로 옮김. 고칠안: 바꿀 글(수식은 원래 글처럼 `$..$`). 확신: 높음/중간/낮음.
- 10문항마다 결과 파일을 덮어써 저장해서 중간에 끊겨도 이어 할 수 있게 한다(이미 있는 결과 파일의 문항은 다시 하지 않는다).
'''


# ---------- 그림 ----------
def cmd_img(a):
    items = J(os.path.join(a.작업, '문항.json'))
    d = os.path.join(a.작업, 'img'); os.makedirs(d, exist_ok=True)
    jobs = [(g['url'], os.path.join(d, f"{it['id']}_{g['k']}.png")) for it in items for g in it['그림']]
    jobs = [j for j in jobs if not os.path.exists(j[1])]
    print(f'받을 그림 {len(jobs)}개')
    ok = bad = 0; lock = threading.Lock()
    def get(j):
        nonlocal ok, bad
        for t in range(3):
            try:
                req = urllib.request.Request(j[0], headers={'User-Agent': 'Mozilla/5.0'})
                b = urllib.request.urlopen(req, timeout=30).read()
                open(j[1], 'wb').write(b)
                with lock: ok += 1
                return
            except Exception:
                time.sleep(2 * (t + 1))
        with lock: bad += 1
    with cf.ThreadPoolExecutor(8) as ex:
        for i, _ in enumerate(ex.map(get, jobs)):
            if i % 500 == 0: print(f'  {i}/{len(jobs)} (실패 {bad})', flush=True)
    print(f'그림 받음 {ok}, 실패 {bad}')


# ---------- 실행 ----------
def as_list(r):
    if isinstance(r, dict):   # Codex가 가끔 {"value":[...]} 모양으로 씀
        for v in r.values():
            if isinstance(v, list): return v
        return []
    return r if isinstance(r, list) else []


def done_ids(p):
    r = as_list(J(p, []))
    return {str(x.get('id')) for x in r if isinstance(x, dict) and x.get('판정')} if isinstance(r, list) else set()


def cmd_run(a):
    bd, rd = os.path.join(a.작업, '묶음'), os.path.join(a.작업, '결과')
    os.makedirs(rd, exist_ok=True); os.makedirs(os.path.join(a.작업, '로그'), exist_ok=True)
    codex = a.codex or shutil.which('codex') or shutil.which('codex.cmd')
    if not codex: sys.exit('codex 명령을 찾지 못했습니다(PATH 확인).')
    names = sorted(f[:-5] for f in os.listdir(bd) if f.endswith('.json'))
    if a.범위:
        lo, hi = (int(x) for x in a.범위.split('-'))
        names = [n for n in names if lo <= int(n.split('_')[1]) <= hi]

    def left(n):
        want = {str(x['id']) for x in J(os.path.join(bd, n + '.json'), [])}
        return want - done_ids(os.path.join(rd, n + '.json'))
    todo = [n for n in names if left(n)]
    if a.최대: todo = todo[:a.최대]
    print(f'남은 묶음 {len(todo)}개 / 전체 {len(names)}개, 창 {a.창}, 모델 {a.모델 or "기본"} {a.강도}', flush=True)
    try: HELP = subprocess.run([codex, 'exec', '--help'], capture_output=True, timeout=60, **NOWIN).stdout.decode('utf-8', 'replace')
    except Exception: HELP = ''
    has = lambda flag: re.search(r'(^|[\s,])' + re.escape(flag) + r'(?=[\s,=<\[]|$)', HELP, re.M) is not None
    X = ['--sandbox', 'workspace-write'] if has('--sandbox') else (['--full-auto'] if has('--full-auto') else [])
    if has('--skip-git-repo-check'): X += ['--skip-git-repo-check']
    CFG = has('-c') or has('--config')
    print('codex 옵션:', ' '.join(X), '| 설정(-c)', 'O' if CFG else 'X', flush=True)
    homes = [''] + ([a.B] if a.B else [])
    bad_arg = [0]
    stop = threading.Event(); lock = threading.Lock(); cnt = {'끝': 0, '실패': 0}
    t0 = time.time()

    dl = None
    if a.까지:
        hh, mm = (int(x) for x in a.까지.split(':'))
        now = datetime.datetime.now(); dl = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if dl <= now: dl += datetime.timedelta(days=1)
        print(f'{dl:%m/%d %H:%M} 이후에는 새 묶음을 시작하지 않음', flush=True)

    def one(k_n):
        k, n = k_n
        if dl and datetime.datetime.now() >= dl: return
        home = homes[k % len(homes)]
        rp = os.path.join(rd, n + '.json')
        if os.path.exists(rp) and not done_ids(rp):   # 깨졌거나 모양이 다른 결과 → 치워야 Codex가 다시 함
            os.replace(rp, rp + f'.bad{int(time.time())}')
        for tr in range(3):
            if stop.is_set(): return
            env = dict(os.environ)
            if home: env['CODEX_HOME'] = home
            cmd = [codex, 'exec'] + X
            if a.모델: cmd += ['-m', a.모델]
            if a.강도 and CFG: cmd += ['-c', f'model_reasoning_effort={a.강도}']
            cmd += ['-']
            prompt = f'AGENTS.md를 따라 묶음 {n.split("_")[1]} 끝까지 해 줘. 결과는 결과/{n}.json 하나만 쓴다.'
            lg = os.path.join(a.작업, '로그', f'{n}.log')
            try:
                p = subprocess.run(cmd, input=prompt.encode('utf-8'), cwd=a.작업, env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=a.시간 * 60, **NOWIN)
                out = p.stdout.decode('utf-8', 'replace'); p_rc = p.returncode
            except subprocess.TimeoutExpired as e:
                p_rc = -1
                out = (e.stdout or b'').decode('utf-8', 'replace') + '\n[시간 초과]'
            with open(lg, 'a', encoding='utf-8') as f: f.write(f'\n===== {datetime.datetime.now()} 시도 {tr + 1}\n' + out[-20000:])
            if not left(n):
                with lock:
                    cnt['끝'] += 1
                    el = (time.time() - t0) / 60
                    print(f'  {n} 끝 ({cnt["끝"]}/{len(todo)}, {el:.0f}분)', flush=True)
                return
            tl = out[-3000:].lower()
            if re.search(r'usage limit|rate limit|quota|limit reached|try again (in|at)', tl):
                print(f'  {n}: 한도에 걸린 것 같음 → {a.한도대기}분 쉼', flush=True)
                time.sleep(a.한도대기 * 60)
            elif p_rc != 0 and len(out) < 4000 and re.search(r'unexpected argument|unrecognized|invalid value|model[^\n]{0,80}(not found|does not exist|not supported|unknown|invalid)', tl):
                with lock:
                    bad_arg[0] += 1
                    print(f'  {n}: codex 인자/모델 오류 같음({bad_arg[0]}번째). 로그 끝:\n' + out[-500:], flush=True)
                    if bad_arg[0] >= 3: print('같은 오류 3번 → 멈춤', flush=True); stop.set()
                return
        with lock: cnt['실패'] += 1
        print(f'  {n} 3번 해도 덜 끝남(남은 {len(left(n))}문항) — 다음 실행 때 다시', flush=True)

    with cf.ThreadPoolExecutor(a.창) as ex:
        list(ex.map(one, enumerate(todo)))
    print(f'실행 끝: 끝 {cnt["끝"]}, 덜 끝남 {cnt["실패"]}, {(time.time() - t0) / 60:.0f}분')
    if not a.정리안함: cmd_sum(a)


# ---------- 정리 ----------
def cmd_sum(a):
    items = J(os.path.join(a.작업, '문항.json'))
    rd = os.path.join(a.작업, '결과')
    R = {}
    for f in sorted(os.listdir(rd)) if os.path.isdir(rd) else []:
        if f.endswith('.json'):
            for x in as_list(J(os.path.join(rd, f), [])):
                if isinstance(x, dict) and x.get('id'): R[str(x['id'])] = x
    opx = need('openpyxl', 'openpyxl')
    wb = opx.Workbook(); ws0 = wb.active; ws0.title = '요약'
    wsA = wb.create_sheet('AI 지적'); wsR = wb.create_sheet('기계 검사'); wsU = wb.create_sheet('판단불가')
    hA = ['문항ID', '형식', '구분', '곳', '지금', '고칠안', '근거', '확신', 'AI 답', '정답칸', '채점정답', '기계 검사', 'CMS', '확인(사람)']
    wsA.append(hA); wsR.append(['문항ID', '형식', '구분', '설명', 'AI 판정', '정답칸', 'CMS']); wsU.append(['문항ID', '형식', '이유', 'CMS'])
    C = {}
    for it in items:
        x = R.get(it['id'])
        L = leaves(it['_ans']); cj = ' ; '.join(' 또는 '.join(g) for g in L)
        rule = ' / '.join(f'{p}: {q}' for p, q in it['규칙'])
        pj = (x or {}).get('판정', '안 함'); C[pj] = C.get(pj, 0) + 1
        for p, q in it['규칙']:
            wsR.append([int(it['id']), it['유형코드'], p, q, pj, it['정답칸'][:200], CMS + it['id']])
        if not x: continue
        if pj == '판단불가': wsU.append([int(it['id']), it['유형코드'], str(x.get('이유', ''))[:300], CMS + it['id']])
        for z in x.get('지적') or []:
            if not isinstance(z, dict): continue
            wsA.append([int(it['id']), it['유형코드'], z.get('구분', ''), z.get('곳', ''), str(z.get('지금', ''))[:500],
                        str(z.get('고칠안', ''))[:500], str(z.get('근거', ''))[:800], z.get('확신', ''), str(x.get('내답', ''))[:200],
                        it['정답칸'][:200], cj[:200], rule[:300], CMS + it['id'], ''])
    from collections import Counter
    kc = Counter(r[2].value for r in wsA.iter_rows(min_row=2)); rc = Counter(r[2].value for r in wsR.iter_rows(min_row=2))
    ws0.append(['전체 문항', len(items)])
    for k in ('깨끗', '고칠것', '판단불가', '안 함'): ws0.append([f'AI 판정 {k}', C.get(k, 0)])
    ws0.append([]); ws0.append(['AI 지적 구분', '수'])
    for k, v in kc.most_common(): ws0.append([k, v])
    ws0.append([]); ws0.append(['기계 검사 구분', '수'])
    for k, v in rc.most_common(): ws0.append([k, v])
    for w in (wsA, wsR, wsU):
        w.freeze_panes = 'A2'; w.auto_filter.ref = w.dimensions
        for col, wd in zip('ABCDEFGHIJKLMN', (10, 9, 12, 10, 40, 40, 50, 6, 20, 20, 20, 30, 12, 12)): w.column_dimensions[col].width = wd
    out = os.path.join(a.작업, f'검수결과_{datetime.datetime.now():%m%d_%H%M}.xlsx')
    wb.save(out)
    print('저장:', out); [print(f'  {r[0].value}: {r[1].value}') for r in ws0.iter_rows() if r[0].value]

# ---------- 교차(Gemini, agy -p) ----------
GEM = """너는 중학 수학 문항 검수자다. 아래 파일의 문항들(JSON 배열)을 하나씩 검수한다.
각 문항: 해설 보기 전에 직접 풀고, 내 답과 정답칸·채점정답(자동 채점 값)·OMR(학생 입력 칸)이 맞는지, 문제·보기·해설에 수학 오류·깨진 글자·명령어 찌꺼기(ITa 등)가 있는지 본다.
'문제HTML안보기'가 있으면 DB에 보기가 두 벌인데 서로 다른 것이다(어느 쪽이 맞는지 판단).
지적하지 않는 것: 띄어쓰기·공백, 글꼴, \\left·\\right, 표기 관습, 문장 다듬기, ' | ' 표 칸 구분, [그림 ..] 자리 표시, 채점기준 배점. 같은 답의 다른 꼴(1/2와 \\frac{1}{2}, x\\ge3과 3\\le x)은 맞다.
'세트문항'이 있는 문항은 공통 발문이 따로 있어 이 자료에 없다: 발문이 없거나 '위 문제'를 가리켜도 지적하지 말 것.
수식 안 {\\it x}, {{\\it a}} 같은 기울임 명령은 화면에 똑같이 보이므로 지적하지 말 것.
그림이 없어 풀 수 없으면 판정 '판단불가'. 그림 파일을 인터넷에서 받으려 하지 말 것.
설명 없이 JSON 배열 하나만 출력(문항 순서 그대로, 빠짐없이). JSON 문자열 안의 LaTeX 역슬래시는 반드시 \\\\ 두 개로 쓴다:
[{"id":"...","내답":"...","판정":"깨끗|고칠것|판단불가","지적":[{"구분":"정답 오류|채점 오류|문제 오류|해설 오류|오타·깨짐|보기 불일치","곳":"문제|보기|정답칸|채점정답|OMR|해설|채점기준","지금":"...","고칠안":"...","근거":"짧게"}]}]
"""


def place(z):
    q = str(z.get('곳', ''))
    if any(k in q for k in ('정답', '채점', 'OMR')): return '정답·채점'
    if '해설' in q: return '해설'
    return '문제·보기'


def astra_results(a):
    rd = os.path.join(a.작업, '결과'); R = {}
    for f in sorted(os.listdir(rd)) if os.path.isdir(rd) else []:
        if f.endswith('.json'):
            for x in as_list(J(os.path.join(rd, f), [])):
                if isinstance(x, dict) and x.get('id') and x.get('판정'): R[str(x['id'])] = x
    return R


def cmd_cross_sum(a):
    R = astra_results(a); byid = {}
    for f in sorted(os.listdir(os.path.join(a.작업, '묶음'))):
        for e in J(os.path.join(a.작업, '묶음', f), []) or []: byid[str(e['id'])] = e
    cross_sum(a, R, J(os.path.join(a.작업, '교차', '제미나이_결과.json'), {}) or {}, byid)


def cmd_cross(a):
    cd = os.path.join(a.작업, '교차'); os.makedirs(os.path.join(cd, '묶음'), exist_ok=True)
    OUT = os.path.join(cd, '제미나이_결과.json'); G = J(OUT, {}) or {}
    R = astra_results(a)
    byid = {}
    for f in sorted(os.listdir(os.path.join(a.작업, '묶음'))):
        for e in J(os.path.join(a.작업, '묶음', f), []) or []: byid[str(e['id'])] = e
    def pick(i, x):
        if x['판정'] == '고칠것': return True
        if x['판정'] == '깨끗' and a.표본 > 0:
            return int(hashlib.md5(i.encode()).hexdigest(), 16) % 100 < a.표본
        return False
    todo = [i for i, x in R.items() if i in byid and i not in G and pick(i, x)]
    todo.sort(key=lambda i: (R[i]['판정'] != '고칠것', i))
    if a.최대: todo = todo[:a.최대 * a.크기]
    agy = a.agy or shutil.which('agy') or shutil.which('agy.cmd') or shutil.which('agy.exe')
    if not agy: sys.exit('agy 명령을 찾지 못했습니다.')
    print(f'Astra 결과 {len(R)}문항 · 교차 대상 남은 {len(todo)}문항(고칠것 전부 + 깨끗 {a.표본}%) · 묶음 {a.크기} · 창 {a.창} · {a.제미나이}', flush=True)
    jobs = [todo[k:k + a.크기] for k in range(0, len(todo), a.크기)]
    lock = threading.Lock(); t0 = time.time(); fail = [0]
    def one(k_ids):
        k, ids = k_ids
        fp = os.path.join(cd, '묶음', f'g_{ids[0]}.json')
        W(fp, [{kk: v for kk, v in byid[i].items() if kk != '기계검사'} for i in ids])
        gp = os.path.join(cd, '지시.md')
        if not os.path.exists(gp) or open(gp, encoding='utf-8').read() != GEM: open(gp, 'w', encoding='utf-8').write(GEM)
        arg = f'파일 {gp} 의 지시대로 파일 {fp} 를 읽고 검수하세요. 설명 없이 JSON 배열 하나만 출력하세요.'
        cmd = [agy] + (['--model', a.제미나이] if a.제미나이 else []) + a.agy인자.split() + ['-p', arg]
        try:
            r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=a.시간 * 60, shell=agy.lower().endswith('.cmd'), **NOWIN)
            out = r.stdout.decode('utf-8', 'replace') + '\n' + r.stderr.decode('utf-8', 'replace')
        except subprocess.TimeoutExpired: out = 'TIMEOUT'
        got = None
        for m in re.finditer(r'\[\s*\{.*\}\s*\]', out, re.S):
            t = m.group(0)
            for tt in (t, re.sub(r'\\(?!["\\/bfnrtu])', r'\\\\', t)):   # 잘못된 역슬래시(\o, \i 등) 고쳐 다시
                try: got = json.loads(tt); break
                except Exception: pass
        with lock:
            if not isinstance(got, list):
                fail[0] += 1
                open(os.path.join(cd, '오류.log'), 'a', encoding='utf-8').write(f'\n== {ids[0]}\n{out[-3000:]}\n')
                print(f'  묶음 {k + 1}: JSON 못 찾음(오류.log)', flush=True)
                if fail[0] >= 3 and not G: print('처음부터 3번 실패 → 멈춤(모델 이름·로그인 확인)'); os._exit(1)
                return
            n = 0
            for x in got:
                if isinstance(x, dict) and str(x.get('id')) in ids: G[str(x['id'])] = x; n += 1
            W(OUT, G)
            print(f'  묶음 {k + 1}/{len(jobs)} {n}/{len(ids)}문항 ({(time.time() - t0) / 60:.0f}분)', flush=True)
    with cf.ThreadPoolExecutor(a.창) as ex: list(ex.map(one, enumerate(jobs)))
    cross_sum(a, R, G, byid)


def is_noise(z, i, SET):
    t = ' '.join(str(z.get(k, '')) for k in ('지금', '고칠안', '근거'))
    if z.get('구분') == '오타·깨짐' and re.search(r'\\it\b|기울임|이탤릭', t) and not re.search(r'ITa|깨진|᜶', t): return True
    if i in SET and z.get('구분') == '문제 오류' and re.search(r'발문|묻는|위 문제|앞 문제|위 그림|질문', t): return True
    return False


# ---------- 재검(고칠것만 더 센 강도로) ----------
def cmd_recheck(a):
    base = a.작업; rw = os.path.join(base, '재검'); bd = os.path.join(rw, '묶음')
    os.makedirs(bd, exist_ok=True)
    SET = J(os.path.join(base, '세트.json'), {}) or {}
    R = astra_results(a); byid = {}
    for f in sorted(os.listdir(os.path.join(base, '묶음'))):
        for e in J(os.path.join(base, '묶음', f), []) or []: byid[str(e['id'])] = e
    have = set()
    for f in os.listdir(bd):
        for e in J(os.path.join(bd, f), []) or []: have.add(str(e['id']))
    ids, clean = [], []
    for i, x in R.items():
        if a.깨끗도 and x.get('판정') == '깨끗' and i not in have and i in byid: clean.append(i); continue
        if x.get('판정') != '고칠것' or i in have or i not in byid: continue
        zs = [z for z in x.get('지적') or [] if isinstance(z, dict)]
        if zs and all(is_noise(z, i, SET) for z in zs) and not a.잡음포함: continue
        ids.append(i)
    ids.sort(); ids += sorted(clean)
    n0 = len([f for f in os.listdir(bd) if f.endswith('.json')])
    for k in range(0, len(ids), a.크기):
        out = []
        for i in ids[k:k + a.크기]:
            e = dict(byid[i])
            if i in SET: e['세트문항'] = '예 — 공통 발문(지문)은 이 자료에 없음. 발문이 없거나 "위 문제"를 가리켜도 지적하지 말 것'
            out.append(e)
        n0 += 1; W(os.path.join(bd, f'묶음_{n0:04d}.json'), out)
    with open(os.path.join(rw, 'AGENTS.md'), 'w', encoding='utf-8') as f: f.write(AGENTS + rules_text())
    print(f'재검 새 대상 {len(ids)}문항(깨끗 {len(clean)} 포함, 고칠것 중 \\it·세트 발문만인 것 {"포함" if a.잡음포함 else "뺌"}) → 재검 묶음 {n0}개', flush=True)
    a2 = argparse.Namespace(**vars(a)); a2.작업 = rw; a2.정리안함 = True
    cmd_run(a2)
    recheck_sum(a, R, byid, SET)


def recheck_sum(a, R, byid, SET):
    rw = os.path.join(a.작업, '재검'); a2 = argparse.Namespace(**vars(a)); a2.작업 = rw
    X = astra_results(a2)
    opx = need('openpyxl', 'openpyxl')
    wb = opx.Workbook(); ws = wb.active; ws.title = '재검'
    ws.append(['결론', '세트', '문항ID', '1차 지적(medium)', f'재검 지적({a.강도})', '재검 답', '정답칸', '채점정답', 'CMS', '확인(사람)'])
    from collections import Counter
    C = Counter()
    fmt = lambda x: '\n'.join(f"[{z.get('구분', '')}·{z.get('곳', '')}] {str(z.get('지금', ''))[:150]} → {str(z.get('고칠안', ''))[:150]} ({str(z.get('근거', ''))[:200]})" for z in (x.get('지적') or []) if isinstance(z, dict))
    for i, y in sorted(X.items()):
        x = R.get(i) or {}
        p1 = {place(z) for z in x.get('지적') or [] if isinstance(z, dict) and not is_noise(z, i, SET)}
        real2 = [z for z in y.get('지적') or [] if isinstance(z, dict) and not is_noise(z, i, SET)]
        p2 = {place(z) for z in real2}
        was = x.get('판정') == '고칠것' and bool(p1)
        if y.get('판정') == '고칠것' and real2:
            c = ('확정(재검도 지적)' if p1 & p2 else '고칠것(지적 곳 바뀜)') if was else '새로 잡음(1차 깨끗)'
        elif y.get('판정') == '판단불가': c = '재검 판단불가'
        else: c = '뒤집힘(재검은 깨끗)' if was else '깨끗 확인'
        C[c] += 1
        e = byid.get(i, {})
        ws.append([c, '세트' if i in SET else '', int(i), fmt(x), fmt(y), str(y.get('내답', ''))[:150], str(e.get('정답칸', ''))[:150], str(e.get('채점정답', ''))[:150], CMS + i, ''])
    ws.freeze_panes = 'D2'; ws.auto_filter.ref = ws.dimensions
    for col, wd in zip('ABCDEFGHIJ', (20, 6, 10, 60, 60, 18, 18, 18, 12, 12)): ws.column_dimensions[col].width = wd
    s2 = wb.create_sheet('요약')
    for k, v in C.most_common(): s2.append([k, v])
    out = os.path.join(rw, f'재검결과_{datetime.datetime.now():%m%d_%H%M}.xlsx'); wb.save(out)
    print('저장:', out); [print(f'  {k}: {v}') for k, v in C.most_common()]


def cross_sum(a, R, G, byid):
    opx = need('openpyxl', 'openpyxl')
    wb = opx.Workbook(); ws = wb.active; ws.title = '교차'
    ws.append(['결론', '세트', '문항ID', 'Astra 판정', 'Gemini 판정', '같은 곳', 'Astra 지적', 'Gemini 지적', 'Astra 답', 'Gemini 답', '정답칸', 'CMS', '확인(사람)'])
    from collections import Counter
    SET = J(os.path.join(a.작업, '세트.json'), {}) or {}
    noise = lambda z, i: is_noise(z, i, SET)
    C = Counter()
    fmt = lambda x: '\n'.join(f"[{z.get('구분', '')}·{z.get('곳', '')}] {str(z.get('지금', ''))[:150]} → {str(z.get('고칠안', ''))[:150]} ({str(z.get('근거', ''))[:200]})" for z in (x.get('지적') or []) if isinstance(z, dict))
    for i, g in G.items():
        x = R.get(i)
        if not x: continue
        za = [z for z in x.get('지적') or [] if isinstance(z, dict)]
        reala = [z for z in za if not noise(z, i)]
        pa = {place(z) for z in reala}
        zs = [z for z in g.get('지적') or [] if isinstance(z, dict)]
        real = [z for z in zs if not noise(z, i)]
        pg = {place(z) for z in real}
        if x['판정'] == '고칠것' and za and not reala:
            c = '넘김(Astra도 \\it·세트 발문만)'
        elif x['판정'] == '고칠것':
            if g.get('판정') == '고칠것' and pa & pg: c = '확정(둘 다 지적)'
            elif g.get('판정') == '고칠것' and not real: c = '사람 확인(Gemini는 \\it·세트 발문만)'
            elif g.get('판정') == '깨끗': c = '사람 확인(Gemini는 깨끗)'
            elif g.get('판정') == '판단불가': c = '사람 확인(Gemini 판단불가)'
            else: c = '사람 확인(지적 곳 다름)'
        else:
            if g.get('판정') != '고칠것': c = '깨끗 확인'
            elif not real: c = '깨끗 확인(Gemini는 \\it·세트 발문만)'
            else: c = '사람 확인(Astra 놓침?)'
        C[c] += 1
        ws.append([c, '세트' if i in SET else '', int(i), x['판정'], g.get('판정', ''), ', '.join(sorted(pa & pg)), fmt(x), fmt(g), str(x.get('내답', ''))[:150],
                   str(g.get('내답', ''))[:150], str(byid.get(i, {}).get('정답칸', ''))[:150], CMS + i, ''])
    ws.freeze_panes = 'D2'; ws.auto_filter.ref = ws.dimensions
    for col, wd in zip('ABCDEFGHIJKLM', (28, 6, 10, 9, 9, 10, 60, 60, 18, 18, 18, 12, 12)): ws.column_dimensions[col].width = wd
    s = wb.create_sheet('요약')
    for k, v in C.most_common(): s.append([k, v])
    out = os.path.join(a.작업, '교차', f'교차결과_{datetime.datetime.now():%m%d_%H%M}.xlsx'); wb.save(out)
    print('저장:', out); [print(f'  {k}: {v}') for k, v in C.most_common()]

# ---------- 최종(1차·재검·교차·기계 검사 한 장으로) ----------
def cmd_final(a):
    items = J(os.path.join(a.작업, '문항.json')); SET = J(os.path.join(a.작업, '세트.json'), {}) or {}
    R1 = astra_results(a)
    a2 = argparse.Namespace(**vars(a)); a2.작업 = os.path.join(a.작업, '재검'); R2 = astra_results(a2)
    G = J(os.path.join(a.작업, '교차', '제미나이_결과.json'), {}) or {}
    real = lambda x, i: [z for z in (x or {}).get('지적') or [] if isinstance(z, dict) and not is_noise(z, i, SET)]
    fmt = lambda zs: '\n'.join(f"[{z.get('구분', '')}·{z.get('곳', '')}] {str(z.get('지금', ''))[:150]} → {str(z.get('고칠안', ''))[:150]} ({str(z.get('근거', ''))[:200]})" for zs_ in [zs] for z in zs_)
    opx = need('openpyxl', 'openpyxl')
    wb = opx.Workbook(); ws = wb.active; ws.title = '사람 볼 것'
    H = ['결론', '우선', '문항ID', '세트', '유형코드', '구분(대표)', '1차(medium)', '재검(xhigh)', 'Gemini', '기계 검사', '정답칸', '채점정답', 'CMS', '확인(사람)', '메모']
    ws.append(H); wu = wb.create_sheet('판단불가(그림)'); wu.append(['문항ID', '이유', 'CMS'])
    from collections import Counter
    C = Counter(); K = Counter(); rows = []; unk = []
    for it in items:
        i = it['id']; x1, x2, g = R1.get(i), R2.get(i), G.get(i)
        r1, r2, rg = real(x1, i), real(x2, i), real(g, i)
        p1, p2, pg = ({place(z) for z in r} for r in (r1, r2, rg))
        rule = [f'{p}: {q}' for p, q in it['규칙']]
        j1, j2 = (x1 or {}).get('판정'), (x2 or {}).get('판정')
        if x2:
            if j2 == '고칠것' and r2 and (p2 & (p1 | pg)): c, pr = '확정', 1
            elif j2 == '고칠것' and r2 and j1 != '고칠것': c, pr = '새로 잡음(재검)', 2
            elif j2 == '고칠것' and r2: c, pr = '확인(지적 곳 다름)', 2
            elif j1 == '고칠것' and r1: c, pr = '뒤집힘(재검은 깨끗)', 3
            else: c, pr = '', 0
        elif j1 == '고칠것' and r1:
            c, pr = ('확정', 1) if (p1 & pg) else ('확인(1차만)', 2)
        else: c, pr = '', 0
        if not c and (g or {}).get('판정') == '고칠것' and rg: c, pr = '확인(Gemini만)', 3
        if not c and rule: c, pr = '기계 검사만', 2
        if not c and j1 == '판단불가' and j2 != '고칠것' and j2 != '깨끗':
            unk.append(i); wu.append([int(i), str((x1 or {}).get('이유', ''))[:200], CMS + i])
        if not c: continue
        C[c] += 1
        zs = r2 or r1 or rg
        rep_k = zs[0].get('구분', '') if zs else ('기계 검사' if rule else '')
        K[rep_k] += 1
        rows.append([c, pr, int(i), '세트' if i in SET else '', it['유형코드'], rep_k, fmt(r1), fmt(r2), fmt(rg), '\n'.join(rule),
                     it['정답칸'][:200], ' ; '.join(' 또는 '.join(gg) for gg in leaves(it['_ans']))[:200], CMS + i, '', ''])
    rows.sort(key=lambda r: (r[1], r[5], r[2]))
    for r in rows: ws.append(r)
    for w in (ws, wu): w.freeze_panes = 'D2'; w.auto_filter.ref = w.dimensions
    for col, wd in zip('ABCDEFGHIJKLMNO', (16, 5, 10, 5, 9, 11, 50, 50, 50, 30, 18, 18, 12, 10, 20)): ws.column_dimensions[col].width = wd
    s2 = wb.create_sheet('요약', 0)
    s2.append(['전체 문항', len(items)]); s2.append(['1차 끝', len(R1)]); s2.append(['재검(xhigh) 끝', len(R2)]); s2.append(['Gemini 교차 끝', len(G)]); s2.append([])
    s2.append(['결론', '문항 수'])
    for k in ('확정', '새로 잡음(재검)', '확인(1차만)', '확인(지적 곳 다름)', '기계 검사만', '확인(Gemini만)', '뒤집힘(재검은 깨끗)'): s2.append([k, C.get(k, 0)])
    s2.append(['판단불가(그림, 회사 PC에서 다시)', len(unk)]); s2.append([]); s2.append(['대표 구분', '문항 수'])
    for k, v in K.most_common(): s2.append([k, v])
    s2.append([]); s2.append(['우선 1=두 AI 이상 같은 곳 지적, 2=하나만, 3=참고. \\it 기울임·세트 문항 발문 없음 지적은 뺐음.'])
    out = os.path.join(a.작업, f'최종_검수_{datetime.datetime.now():%m%d_%H%M}.xlsx'); wb.save(out)
    open(os.path.join(a.작업, '판단불가_그림.txt'), 'w', encoding='utf-8').write('\n'.join(unk))
    print('저장:', out); [print(f'  {r[0].value}: {r[1].value}') for r in s2.iter_rows(max_row=15) if r[0].value]


def cmd_state(a):
    bd, rd = os.path.join(a.작업, '묶음'), os.path.join(a.작업, '결과')
    names = sorted(f[:-5] for f in os.listdir(bd) if f.endswith('.json'))
    tot = dn = full = 0
    for n in names:
        w = len(J(os.path.join(bd, n + '.json'), [])); d = len(done_ids(os.path.join(rd, n + '.json')))
        tot += w; dn += min(d, w); full += d >= w
    print(f'묶음 {full}/{len(names)} 끝, 문항 {dn}/{tot}')


def main():
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser()
    ap.add_argument('명령', choices=['준비', '그림', '실행', '정리', '상태', '교차', '교차정리', '재검', '최종'])
    ap.add_argument('--작업', default=os.path.join(HERE, '작업'))
    ap.add_argument('--xlsx'); ap.add_argument('--비번', default='')
    ap.add_argument('--크기', type=int, default=40, help='묶음당 문항 수')
    ap.add_argument('--창', type=int, default=4); ap.add_argument('--모델', default='gpt-6.3-astra')
    ap.add_argument('--강도', default='medium'); ap.add_argument('--B', default='', help='두 번째 계정 CODEX_HOME')
    ap.add_argument('--범위', default='', help='묶음 번호 범위 예 1-50'); ap.add_argument('--최대', type=int, default=0)
    ap.add_argument('--시간', type=int, default=40, help='묶음 하나 제한(분)'); ap.add_argument('--한도대기', type=int, default=60)
    ap.add_argument('--깨끗도', action='store_true', help='재검: 1차 깨끗 문항도(고칠것 다음 순서로)')
    ap.add_argument('--까지', default='', help='이 시각(HH:MM) 뒤엔 새 묶음 시작 안 함')
    ap.add_argument('--잡음포함', action='store_true', help='재검: \\it·세트 발문만 지적한 것도 넣기')
    ap.add_argument('--세트만', action='store_true', help='준비: 세트.json만 만들고 묶음은 안 건드림')
    ap.add_argument('--표본', type=int, default=10, help='교차: 깨끗 중 다시 볼 비율(%%)')
    ap.add_argument('--제미나이', default='gemini-helium-high', help='교차: agy 모델'); ap.add_argument('--agy', default=''); ap.add_argument('--agy인자', default='')
    ap.add_argument('--codex', default=''); ap.add_argument('--정리안함', action='store_true')
    a = ap.parse_args()
    {'준비': cmd_prep, '그림': cmd_img, '실행': cmd_run, '정리': cmd_sum, '상태': cmd_state, '교차': cmd_cross, '교차정리': cmd_cross_sum, '재검': cmd_recheck, '최종': cmd_final}[a.명령](a)


if __name__ == '__main__':
    main()
