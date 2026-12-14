# -*- coding: utf-8 -*-
"""AI 검수 루프 (수정) — 시범판
HML_DOWNLOAD\\루프 폴더에서 실행. 받기는 브라우저(Claude)가 해서 루프\\자료\\{시험지}\\ 에 넣어 둔다.
  python 루프.py 돌리기 --B D:\\codex_B     ← 남은 단계를 끝까지(이어 하기 됨)
  python 루프.py 상태
단계: 규칙 검사 → Codex A(생성자)·Codex B(검증자)가 따로 판단 → 비교 →
      다르면 2라운드(서로 의견 보고 다시) → 그래도 다르면 사람고르기.html → 사람 결정 반영 → 수정본_루프.json
사람 결정 파일(사람결정_*.json)은 이 폴더나 내 PC '다운로드' 폴더에 있으면 알아서 읽는다.
CMS는 건드리지 않는다(반영은 사람 OK 뒤 옆 칸으로).
"""
import json, os, re, sys, csv, glob, html, time, shutil, argparse, datetime, subprocess
import xml.etree.ElementTree as ET
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, '자료') if '--자료' not in sys.argv else os.path.abspath(sys.argv[sys.argv.index('--자료') + 1]); WORK = os.path.join(HERE, '작업'); RES = os.path.join(WORK, '결과'); LOG = os.path.join(WORK, 'log')
STATE = os.path.join(HERE, '상태.json'); ANS = os.path.join(HERE, '정답셋.json')
safe = lambda s: re.sub(r'[\\/:*"<>|?]', '_', str(s or '')).strip()
LIMIT = re.compile(r'usage limit|rate limit|quota|limit reached|session limit|weekly limit|hit your limit|사용 한도|429', re.I)
NUM = '①②③④⑤⑥⑦⑧⑨⑩'
FIELDS = ['questionHtml', 'choices', 'answerText', 'correctHtml', 'explanationHtml', 'modelAnswerHtml', 'gradingCriteriaHtml']
ANSWER_FIELDS = ('answerText', 'correctHtml')

def load(p, d=None):
    try: return json.load(open(p, encoding='utf-8-sig'))
    except Exception: return d
def save(p, v):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'; json.dump(v, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); os.replace(tmp, p)
now = lambda: datetime.datetime.now().isoformat(timespec='seconds')

# ───────── 글자 꺼내기 ─────────
def h2t(h):
    if h is None: return ''
    if isinstance(h, list): return '\n'.join(h2t(x) for x in h)
    h = str(h)
    h = re.sub(r'<img[^>]*>', ' [그림] ', h)
    h = re.sub(r'</t[dh]>', ' | ', h, flags=re.I)
    h = re.sub(r'<br\s*/?>|</p>|</div>|</li>|</tr>|</d-question>|</table>', '\n', h, flags=re.I)
    h = html.unescape(re.sub(r'<[^>]+>', '', h))
    return re.sub(r'[ \t\u00a0]+', ' ', re.sub(r'\n\s*\n+', '\n', h)).strip()

def fields_of(it):
    c = ((it.get('data') or {}).get('content')) or {}
    out = {}
    for k in FIELDS:
        v = c.get(k)
        if k == 'choices':
            if isinstance(v, str): v = [v]
            for i, x in enumerate(v or []):
                if isinstance(x, str) and x: out[f'choices[{i}]'] = x
        elif isinstance(v, str) and v: out[k] = v
    for k, v in c.items():
        if k not in FIELDS and isinstance(v, str) and v and k.lower().endswith('html'): out[k] = v
    return out

def hml_text(path):
    """문항별 HML → 글자(수식은 [$한글 수식$], 그림 [그림], 표 칸은 |). 못 읽으면 None"""
    try: root = ET.parse(path).getroot()
    except Exception: return None
    body = root.find('BODY')
    if body is None: return None
    out = []
    def walk(e):
        t = e.tag
        if t in ('MASTERPAGE', 'HEADER', 'FOOTER', 'SECDEF', 'COLDEF', 'FOOTNOTE', 'ENDNOTE'): return
        if t == 'EQUATION':
            s = e.find('SCRIPT'); out.append('[$' + ((s.text or '') if s is not None else '').strip() + '$]'); return
        if t == 'CHAR' and e.text: out.append(e.text)
        if t == 'PICTURE': out.append('[그림]')
        if t == 'TABLE': out.append('[표 ')
        for c in e: walk(c)
        if t == 'CELL': out.append(' | ')
        if t == 'TABLE': out.append(']')
        if t == 'P': out.append('\n')
    walk(body)
    return re.sub(r'[ \t]+', ' ', re.sub(r'\n\s*\n+', '\n', ''.join(out))).strip()

OK = [(0x20, 0x7E), (0xA0, 0x24F), (0x300, 0x36F), (0x370, 0x3FF), (0x1100, 0x11FF), (0x2000, 0x2BFF), (0x3000, 0x303F),
      (0x3130, 0x318F), (0x3200, 0x33FF), (0x4E00, 0x9FFF), (0xAC00, 0xD7A3), (0xFF00, 0xFFEF), (0x1D400, 0x1D7FF), (0x09, 0x0D)]
def odd_chars(t):
    out = []
    for ch in t:
        if ch == '\u1736': continue   # 평행 기호 깨짐은 규칙으로 // 로 바꿈(따로 셈)
        if not any(a <= ord(ch) <= b for a, b in OK) and ch not in out: out.append(ch)
    return [f'{ch} (U+{ord(ch):04X})' for ch in out]

JUNK = re.compile(r'(?<![A-Za-z\\])(rm|it|over|TIMES|times|bar|angle|DEG|LEFT|RIGHT|SMALLSUM|cdots|left|right)(?![A-Za-z])')
def junk_in(text):
    """수식($…$) 밖에 남은 수식 명령어(변환 찌꺼기)"""
    t = re.sub(r'\$[^$]*\$', ' ', text)
    return sorted(set(JUNK.findall(t)))

DIG = re.compile(r'\d+(?:\.\d+)?')
def digits(t): return DIG.findall(t or '')

# ───────── 1. 규칙 검사 + 묶음 만들기 ─────────
RULE_PARALLEL = ('\u1736', '//')
def rule_edits(raw):
    """사람이 정한 표기 규칙으로 바로 고치는 것(판단 필요 없음)"""
    eds = []
    for k, v in raw.items():
        if RULE_PARALLEL[0] in v:
            eds.append({'field': k, 'find': RULE_PARALLEL[0], 'replace': RULE_PARALLEL[1], 'all': True, 'src': '규칙', 'why': '깨진 평행 기호 → //'})
    return eds

IMG_BASE = 'https://items.dongahub.com/itembank'
def img_srcs(htmls):
    out = []
    for h in htmls:
        for u in re.findall(r'<img[^>]+src="([^"]+)"', h or ''):
            u = html.unescape(u)
            if u.startswith('/item/'): u = IMG_BASE + u
            if u.startswith('http') and u not in out: out.append(u)
    return out[:8]

def img_local(fd, iid, u):
    base = re.sub(r'[^0-9A-Za-z._-]', '_', u.split('/item/')[-1])[-90:]
    return os.path.join(fd, 'img', f'{iid}__{base}')

def cmd_그림받기(a):
    """12/14: 대상 문항의 HTML 그림을 자료\\<시험지>\\img 로 받음(로그인 없이 열리는 그림 서버)"""
    import urllib.request
    recs = records(); n = ok = bad = 0
    for r in recs:
        fd = os.path.join(DATA, r['folder'])
        for u in r['imgs']:
            lp = img_local(fd, r['itemId'], u); n += 1
            if os.path.exists(lp): ok += 1; continue
            os.makedirs(os.path.dirname(lp), exist_ok=True)
            for t in range(3):
                try:
                    b = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=30).read()
                    open(lp, 'wb').write(b); ok += 1; break
                except Exception as e:
                    if t == 2: bad += 1; print('못 받음', r['itemId'], u, e)
                    time.sleep(2)
    print(f'그림 {n}개: 있음·받음 {ok}, 못 받음 {bad} (문항 {len(recs)}개)')

def records():
    recs = []
    for folder in sorted(os.listdir(DATA)) if os.path.isdir(DATA) else []:
        fd = os.path.join(DATA, folder); j = load(os.path.join(fd, 'items.json'))
        if not j: continue
        sid = folder.split('_', 1)[0]; sname = folder.split('_', 1)[-1]
        pas = {}
        for p in j.get('passages') or []:
            d = p.get('data') or {}; c = d.get('content') or {}
            k = str(d.get('passageKey') or '')
            if k: pas[k] = c.get('passageHtml') or ''
        for it in j.get('items') or []:
            iid = str(it.get('itemId')); no = str(it.get('no')); d = it.get('data') or {}
            raw = fields_of(it)
            txt = {k: h2t(v) for k, v in raw.items()}
            if d.get('passageKey') and pas.get(str(d['passageKey'])): txt['지문'] = h2t(pas[str(d['passageKey'])])
            hm = {}
            for s, lab in (('Q', '문제쪽'), ('A', '해답쪽')):
                p = os.path.join(fd, 'hml', f'{iid}_{s}.hml')
                hm[lab] = hml_text(p) if os.path.exists(p) else None
            caps = {s: os.path.join(fd, 'captures', f'{iid}_{s}.png') for s in ('Q', 'A') if os.path.exists(os.path.join(fd, 'captures', f'{iid}_{s}.png'))}
            # 12/12: 재검수 폴더에서 캡처를 못 받았으면 본 루프 자료(같은 시험지 폴더)의 캡처를 씀
            for s2 in ('Q', 'A'):
                alt = os.path.join(os.path.dirname(HERE), '루프', '자료', folder, 'captures', f'{iid}_{s2}.png')
                if s2 not in caps and os.path.abspath(alt) != os.path.abspath(os.path.join(fd, 'captures', f'{iid}_{s2}.png')) and os.path.exists(alt): caps[s2] = alt
            # 12/14: HTML 안 그림(문제·풀이·공통 지문) — 캡처가 없거나 지문 그림이 빠진 문항용. '그림받기'로 자료\<시험지>\img 에 받아 둠
            srcs = img_srcs(list(raw.values()) + ([pas.get(str(d.get('passageKey')), '')] if d.get('passageKey') else []))
            for i, u in enumerate(srcs, 1):
                lp = img_local(fd, iid, u)
                if os.path.exists(lp): caps[f'그림{i}'] = lp
            alltxt = '\n'.join(txt.values()); allhml = '\n'.join(v or '' for v in hm.values())
            hint, why_cap = [], []
            oc = odd_chars(alltxt)
            if oc: hint.append('HTML에 드문 글자: ' + ', '.join(oc))
            jk = junk_in(alltxt)
            if jk: hint.append('HTML 수식 밖 명령어 글자: ' + ', '.join(jk))
            if hm['문제쪽'] is None or hm['해답쪽'] is None: why_cap.append('HML 못 읽음')
            else:
                a, b = digits(allhml), digits(alltxt)
                miss = [x for x in set(a) if a.count(x) > b.count(x)]; extra = [x for x in set(b) if b.count(x) > a.count(x)]
                if miss or extra: hint.append(f'숫자 개수 다름(HML에만 {sorted(miss)[:8]}, HTML에만 {sorted(extra)[:8]})')
            if '[그림]' in allhml or '[그림]' in alltxt: why_cap.append('그림')
            if any(k.startswith('그림') for k in caps) and ('Q' not in caps or d.get('passageKey')): why_cap.append('HTML 그림(캡처 없음·지문)')
            if '[표 ' in allhml: hint.append('표 있음(HML 표 칸은 | 로 구분, 글자로 대조. 칸 배치가 애매할 때만 캡처)')
            recs.append({'key': f'{sid}#{no}', 'sid': sid, 'sname': sname, 'folder': folder, 'no': no, 'itemId': iid,
                         'html': txt, 'raw': raw, 'hml': hm, 'captures': caps, '캡처필요': why_cap, '규칙힌트': hint,
                         'rule_edits': rule_edits(raw), 'grading': d.get('grading') or {}, 'imgs': srcs})
    # 재검수(12/12): 대상문항.txt(문항ID 한 줄에 하나)가 있으면 그 문항만
    tf = os.path.join(HERE, '대상문항.txt')
    if os.path.exists(tf):
        want = set(open(tf, encoding='utf-8').read().split())
        recs = [r for r in recs if r['itemId'] in want]
    return recs

# ───────── Codex 지시 ─────────
COMMON = r"""
## 기준
- 원본은 **HML**이다(`hml.문제쪽` = 문제·선지, `hml.해답쪽` = 정답·풀이). HML 수식은 한글 수식 문법으로 `[$ … $]` 안에 있다
  (over=분수, rm=정체, TIMES=×, `` = 띄어쓰기, LEFT/RIGHT, bar=윗줄, it 등). HTML 수식은 LaTeX(`$ … $`)이다. 뜻이 같으면 같은 것이다.
- `html`은 웹에 나오는 글자(검수 대상), `raw`는 그 HTML 칸의 원문이다. 고칠 때는 raw에서 글자를 그대로 복사해 find로 쓴다.
- captures의 `그림1`·`그림2`…는 HTML(웹)에 들어 있는 그림이다(공통 지문 그림 포함). Q/A 캡처가 없거나 지문 그림이 필요하면 이것을 연다.
- 캡처(captures.Q/A)는 HML을 그림으로 만든 것이다. **`캡처필요`가 비어 있지 않을 때만** 연다(그림·표·HML 못 읽음). 그 밖에는 글자만으로 판단한다.
- `규칙힌트`는 기계가 미리 찾은 의심 자리다. 맞는지 꼭 확인하되, 힌트가 없는 곳도 본다.

## 문항마다 할 일
1. **HML ↔ HTML 대조**: 숫자·문자·기호·단어 차이, 빠짐/더 있음, 깨진 수식(명령어가 글자로 남음), 소문항·선지 누락, 표·그림 자리 빠짐 → `변환 오류`.
   적지 않는 것: 띄어쓰기, \left/\right, 글꼴·크기, 같은 기호의 다른 코드, 빈칸 □ 모양, 채점기준이 HTML에서 배점 비율(%)인 것,
   평행 기호를 // 로 쓴 것, 모바일 화면 넘침, 점·선분 이름이 수식 밖 일반 글자인 것, html의 ` | `(표 칸 구분 흔적).
2. **직접 풀기**(풀이를 보기 전에): `풀이답`을 적고 표기 정답과 비교. 정답 오류, 풀이 계산·논리 오류, 풀이 결론≠정답, 수치·기호 불일치 → `원본 오류`(HML도 같은 경우).
   문제·선지·지문은 **오타만** 본다(글자·단어 빠짐, 잘못된 글자, 숫자·기호 오타, 답이 존재할 수 없는 모순). 조건 부족·모호·표현 제안은 적지 않는다.
   교재 표기 관습(22.7××× 등)은 오류가 아니다. 애매하면 한 번 더 검산하고, 그래도 애매하면 `확인 필요`.
3. **고칠안(edits)**: `변환 오류`는 HTML을 HML대로 고치는 edits를 꼭 준다. `원본 오류`도 고칠 수 있으면 edits를 준다(HTML 쪽). `확인 필요`는 edits 없음.
   - edit = {"field": raw의 칸 이름, "find": raw 원문 그대로(그 칸에 **정확히 한 번** 나오게 충분히 길게), "replace": 고친 글}
   - 공백만 바꾸는 수정, 표·그림 태그·크기를 바꾸는 수정은 하지 않는다. 평행은 //. 수식은 기존 HTML 수식 표기 방식을 따른다.
   - 문제·정답의 **뜻을 바꾸는** 수정(정답 값 변경 등)은 `원본 오류`로만 적는다.

## 결과 파일 형식
{"묶음":N,"items":{
 "104058#12":{"풀이답":"④","정답판정":"맞음","문제점":[
   {"구분":"변환 오류","위치":"선지","내용":"② x+7 → x-7 아님, HTML이 원본과 다름","크기":"내용","근거":"HML: 2x+5=x+7","edits":[{"field":"choices[1]","find":"…","replace":"…"}]}]},
 "104058#13":{"풀이답":"3","정답판정":"맞음","문제점":[]}}}
- `정답판정`: 맞음 / 틀림 / 판단불가. `구분`: 변환 오류 / 원본 오류 / 확인 필요. `위치`: 문제 / 선지 / 정답 / 풀이 / 모범답안 / 채점기준 / 지문.
- `크기`: 오타(글자·기호·조사 실수, 고쳐도 뜻 같음) / 내용(수·식·조건·정답·풀이 논리가 틀려 뜻이 바뀜, 문제 자체가 틀림).
- 글은 한국어로 짧게. JSON은 UTF-8. 역슬래시는 JSON 규칙대로(\\).
"""
AGENTS_1 = r"""# 검수 루프 1라운드 (Codex 작업 지시)
이 폴더(루프\작업)의 일만 한다. 상위 폴더의 다른 AGENTS.md는 적용하지 않는다.
한 번에 `묶음_NN.json` **하나만** 맡고, 결과는 사용자가 말한 결과 파일 **하나만** 쓴다. 인터넷·CMS 접속 금지.
묶음의 모든 문항을 끝낼 때까지: 결과 파일에 없는 key를 센다 → 앞에서부터 5문항 → 저장(기존 내용 유지) → 반복. 중간 보고·질문 금지.
""" + COMMON
AGENTS_2 = r"""# 검수 루프 2라운드 (Codex 작업 지시)
1라운드에서 두 검수자(A, B)의 판단이 달랐던 문항이다. 각 문항에 `의견A`, `의견B`가 있다.
두 의견을 모두 보고, HML·HTML(필요하면 캡처)을 다시 확인해 **맞는 최종 판단**을 같은 형식으로 적는다.
- 한쪽 의견이 맞으면 그 내용을 그대로 써도 된다. 둘 다 틀렸으면 직접 바로잡는다.
- 상대가 찾은 문제점이 진짜인지 꼭 확인한다(놓친 것일 수 있음). 오탐이면 빼고 `메모`에 이유를 한 줄 적는다.
이 폴더(루프\작업)의 일만 한다. 한 번에 묶음 하나, 결과 파일 하나. 인터넷·CMS 접속 금지. 끝까지 멈추지 않는다(5문항마다 저장).
""" + COMMON
AGENTS_H = r"""# 검수 루프 HML 단계 (Codex 작업 지시)
이 폴더(루프\작업)의 일만 한다. 상위 폴더의 다른 AGENTS.md는 적용하지 않는다. 인터넷·CMS 접속 금지.
각 문항은 두 검수자가 '원본 오류'(HML 원본 자체가 틀림)라고 같게 판단해 HTML을 이미 고친 문항이다.
이제 한글(HML) 원본도 고친 HTML과 같아지도록 고치는 수정안(hml_edits)을 만든다.

[입력] 묶음 파일 items 의 각 문항:
- 원본오류: 고칠 점(위치, 내용, 근거, HTML edits)
- HML: question(문제 파일)·explain(해답 파일)마다 '수식목록'(한글 수식 문법)과 '글'(수식 자리는 [수식n])
- HTML고친뒤: 고친 HTML 글자(참고). 캡처: 원본 HML 그림(_Q 문제, _A 해답, 필요할 때만)

[규칙]
1. 원본오류에 적힌 점만 고친다. 다른 곳은 손대지 않는다. 고친 HTML과 뜻이 같아지게 한다.
2. 수식이면 kind='eq': find = 그 칸 '수식목록'의 수식 하나를 글자 그대로 복사, to = 고친 전체 수식(한글 수식 문법: rm, it, bar, over, sqrt, TIMES, CDOT, `, ~ 등. LaTeX 쓰지 않음. 원래 표기 방식 그대로).
   같은 수식이 목록에 여러 개면 nth = 앞에서 몇 번째인지(1부터). 하나뿐이면 nth=0.
3. 수식 밖 글자면 kind='text': find = 그 칸 '글'의 수식 밖 부분 문자열, to = 바꿀 글. [수식n] 표시와 줄바꿈은 find·to에 넣지 않는다.
   가능하면 앞뒤 글자를 조금 붙여 그 칸에서 1번만 나오게 한다. 그래도 여러 번이면 nth(1부터, [수식n] 안은 세지 않음).
4. slot: 문제·선지는 question, 정답·풀이는 explain. 실제로 그 글/수식이 있는 칸을 고른다. to는 비우지 않는다(지우기는 못 함).
5. verdict: '수정'(hml_edits 있음) / '수정 불필요'(HML이 이미 맞음) / '판단불가'(못 찾음, 그림·표 안 글자, 확실하지 않음). 추측으로 고치지 않는다.
6. 평행 기호는 // 로 쓴다.

[결과] 결과 파일 "items"에 key로: {"verdict":"수정"|"수정 불필요"|"판단불가","hml_edits":[{"slot":"question"|"explain","kind":"eq"|"text","find":"...","to":"...","nth":0,"why":"..."}],"note":"60자 이내"}
- 결과 파일이 있으면 이어 한다. 5문항마다 저장. 끝까지 멈추지 않고 묻지 않는다.
"""
AGENTS_HJ = AGENTS_H + r"""

## 이번 일: HML 수정안 고르기(세 번째 검수자)
이 문항들은 두 검수자(의견A·의견B)가 HML을 고쳐야 한다는 데는 같았지만 수정안(hml_edits)이 달랐다.
두 의견을 참고하되 HML '수식목록'·'글'을 직접 보고 맞는 수정안을 위 규칙대로 새로 적는다.
둘 중 하나가 맞으면 그 수정안과 find·to·slot·nth를 똑같이 적는다(글자 하나도 바꾸지 않음). 둘 다 틀리면 맞는 수정안을 적는다.
"""
PROMPT = ('이 폴더의 {agents}를 따른다(상위 폴더의 다른 AGENTS.md는 무시). {b} 끝까지 해 줘. 묶음 파일은 {b}.json, '
          '결과 파일은 결과/{b}.{t}.json. 남은 문항이 0이 될 때까지 멈추지 말고 5문항마다 저장하면서 계속한다. 사용자에게 묻지 않는다.')

RULES_FILE = os.path.join(HERE, '규칙집.md')
def rules_text():
    try: return '\n\n' + open(RULES_FILE, encoding='utf-8').read()
    except Exception: return ''

# ───────── 반영 전 검사(AI와 별개로 무조건) ─────────
def _unesc(s, ch): return len(re.findall(r'(?<!\\)' + re.escape(ch), s or ''))
def gate(r, after, edits, hml):
    """형순 님(12/12): CMS 반영 직전 프로그램 검사. 걸리면 반영하지 않음(이유 목록)"""
    why = []
    for f in {e['field'] for e in edits}:
        b, a = r['raw'].get(f, ''), after.get(f, '')
        if _unesc(b, '$') % 2 == 0 and _unesc(a, '$') % 2: why.append(f'{f}: $ 짝 안 맞음')
        if _unesc(b, '{') - _unesc(b, '}') != _unesc(a, '{') - _unesc(a, '}'): why.append(f'{f}: {{ }} 짝 바뀜')
        if b.count('\\left') - b.count('\\right') != a.count('\\left') - a.count('\\right'): why.append(f'{f}: left/right 짝 바뀜')
        if b.strip() and not re.sub(r'<[^>]+>|\s', '', a): why.append(f'{f}: 칸이 비게 됨')
        if a.count('\u1736') + a.count('∥') > b.count('\u1736') + b.count('∥'): why.append(f'{f}: 평행 기호 규칙(//) 어김')
        if len(bare_tokens(a)) > len(bare_tokens(b)): why.append(f'{f}: 수식($..$) 밖 숫자·문자 생김(' + ' '.join(bare_tokens(a)[:6]) + ')')
    g = r.get('grading') or {}
    if g and str(g.get('mode', '')).lower() not in ('choice', 'choices', 'multiple') and not g.get('choices') and not str(g.get('value') or '').strip():
        why.append('주관식 OMR 정답 비어 있음')
    for e in hml or []:
        if not (e.get('eq') or e.get('text')) or not str(e.get('to', '')).strip(): why.append('HML 수정안 find/to 비어 있음')
    return why

# ───────── 12/14 형순 님: 고친 글에 수식($..$) 밖 숫자·영문자가 생기면 안 됨 ─────────
_MSEG = re.compile(r'<[^>]*>|&[a-zA-Z#0-9]+;|\$\$.*?\$\$|(?<!\\)\$.*?(?<!\\)\$', re.S)
_BARE = re.compile(r'(?<![A-Za-z0-9.\\{])([0-9]+(?:\.[0-9]+)?|[A-Za-z])(?![A-Za-z0-9])')
_RUN = re.compile(r'(?<![A-Za-z0-9.\\{])([0-9A-Za-z](?:[0-9A-Za-z.]|\s?[:+\-=×÷]\s?)*)(°?)(?![A-Za-z0-9])')
def _outside(s):
    out = []; pos = 0
    for m in _MSEG.finditer(s or ''):
        if m.start() > pos: out.append((pos, m.start()))
        pos = m.end()
    if pos < len(s or ''): out.append((pos, len(s)))
    return out
def bare_tokens(s):
    """수식·태그 밖 숫자·영문자 한 글자((1)·(i) 같은 번호는 뺌)"""
    out = []
    for a, b in _outside(s or ''):
        seg = s[a:b]
        for m in _BARE.finditer(seg):
            if re.search(r'\(\s*$', seg[:m.start()]) and re.match(r'\s*\)', seg[m.end():]): continue
            if re.fullmatch(r'[a-z]', m.group(1)) and re.search(r'[0-9$]\s?$', s[:a + m.start()]): continue   # 160 m 같은 단위
            out.append(m.group(1))
    return out
def _wrap_run(m):
    t, deg = m.group(1), m.group(2)
    if re.fullmatch(r'[a-z]{2,}', t): return m.group(0)               # cm 같은 단위·영어 낱말
    if re.fullmatch(r'\(?[ivx]+\)?', t) and False: return m.group(0)
    body = t.replace('×', '\\times ').replace('÷', '\\div ')
    if re.fullmatch(r'[A-Z]+', t): body = '\\rm ' + t                  # 점·선분 이름
    return '$' + body + ('^{\\circ}' if deg else '') + '$'
def fix_math_edit(before_field, e):
    """원래 칸에 없던 수식 밖 숫자·영문자가 고친 글에 생기면 $..$로 감쌈(수식 밖 위치의 수정만)"""
    i = (before_field or '').find(e.get('find') or '\0')
    if i < 0: return e
    t = re.sub(r'<[^>]*>', lambda m: ' ' * len(m.group(0)), before_field[:i])
    if len(re.findall(r'(?<!\\)\$', t)) % 2: return e                  # 수식 안에서 시작하는 수정은 건드리지 않음
    rep = e['replace']
    if len(bare_tokens(rep)) <= len(bare_tokens(e['find'])): return e
    out = []; pos = 0
    for a, b in _outside(rep):
        seg = rep[a:b]
        def w(m, seg=seg, a=a):
            if re.search(r'\(\s*$', seg[:m.start()]) and re.match(r'\s*\)', seg[m.end():]): return m.group(0)
            if re.fullmatch(r'[a-z]', m.group(1)) and re.search(r'[0-9$]\s?$', rep[:a + m.start()]): return m.group(0)
            return _wrap_run(m)
        out.append(rep[pos:a]); out.append(_RUN.sub(w, seg)); pos = b
    out.append(rep[pos:])
    return dict(e, replace=''.join(out), mathfix=True)

# 12/14 형순 님: 예전(11월)에 사람이 승인해 넣은 HTML 수정을 되돌리지 않음 → 되돌리는 수정은 반영 안 함(HML을 HTML에 맞출 것)
_OLD = None
def old_edits():
    global _OLD
    if _OLD is not None: return _OLD
    _OLD = {}; N = lambda t: re.sub(r'\s+', '', t or '')
    base = os.path.dirname(HERE)
    for f in glob.glob(os.path.join(base, '수정본*.json')) + glob.glob(os.path.join(base, '다시일괄*.json')):
        if '루프' in os.path.basename(f): continue
        d = load(f) or {}
        if isinstance(d, dict) and str(d.get('made', '')).startswith('loop'): continue
        for it in (d if isinstance(d, list) else d.get('items') or []):
            if not isinstance(it, dict): continue
            iid = str(it.get('itemId') or '')
            for e in it.get('edits') or []:
                if iid and isinstance(e, dict) and e.get('find') and e.get('replace') is not None and N(e['find']) != N(e['replace']):
                    _OLD.setdefault(iid, set()).add((N(e['find']), N(e['replace'])))
    return _OLD
def reverts(iid, edits):
    N = lambda t: re.sub(r'\s+', '', t or ''); out = []
    for e in edits or []:
        f, r = N(e.get('find')), N(e.get('replace'))
        for of, orr in old_edits().get(str(iid), ()):
            if len(orr) >= 2 and orr in f and of in r and of not in f: out.append(e.get('field', '')); break
    return out

# ───────── 상태 ─────────
def st_load(): return load(STATE, {'items': {}, 'log': []})
def st_save(S): save(STATE, S)
def logline(S, m):
    print(m); S.setdefault('log', []).append(f'{now()} {m}')

# ───────── 묶음 ─────────
def make_bundles(S, recs, rnd, size):
    """rnd=1: 아직 1라운드 안 한 문항, rnd=2: 2라운드 대상"""
    pre = f'r{rnd}_묶음_'
    have = set()
    for f in glob.glob(os.path.join(WORK, pre + '*.json')):
        for x in (load(f) or {}).get('items') or []: have.add(x['key'])
    R = {r['key']: r for r in recs}
    if rnd == 1: todo = [k for k, v in S['items'].items() if v['단계'] == '대기' and k not in have]
    elif rnd == 'h': todo = [k for k, v in S['items'].items() if hml_target(v) and k not in have and k in R]
    elif rnd == 'hj': todo = [k for k, v in S['items'].items() if hj_target(v) and k not in have and k in R]
    elif rnd == 'v': todo = [k for k, v in S['items'].items() if v['단계'] == '검증' and k not in have and k in R]
    elif rnd == 'c': todo = [k for k, v in S['items'].items() if c_target(v) and k not in have and k in R]
    elif rnd == 'd': todo = [k for k, v in S['items'].items() if d_target(v) and k not in have and k in R]
    else: todo = [k for k, v in S['items'].items() if v['단계'] == '2라운드' and k not in have]
    if not todo: return 0
    gen = {}
    if rnd == 'v':
        m = load(os.path.join(WORK, '엔진.json'), {}); kb = {key: b for b, keys in bundles(1).items() for key in keys}
        def g1(b):
            if not b: return ''
            if m.get(f'{b}.A1'): return m[f'{b}.A1']
            try: t = open(os.path.join(LOG, f'{b}.A1.log'), encoding='utf-8', errors='replace').read()
            except Exception: return ''
            return '클로드' if '클로드 시작' in t else ('계정B' if a_B_first() else '계정A')
        gen = {k: g1(kb.get(k)) for k in todo}
        todo = sorted(todo, key=lambda k: gen[k])
    used = [int(m.group(1)) for f in glob.glob(os.path.join(WORK, pre + '*.json')) for m in [re.search(r'_(\d+)\.json$', f)] if m]
    n = max(used or [0]) + 1; made = 0
    chunks = []
    for g in sorted(set(gen.values())) if gen else ['']:
        part = [k for k in todo if gen.get(k, '') == g] if gen else todo
        chunks += [(g, part[i:i + size]) for i in range(0, len(part), size)]
    for g, chunk in chunks:
        items = []
        for k in chunk:
            r = R[k]
            if rnd == 'h': items.append(hml_item(S['items'][k], r)); continue
            if rnd == 'hj':
                x = hml_item(S['items'][k], r); x['의견A'] = S['items'][k]['HML'].get('A'); x['의견B'] = S['items'][k]['HML'].get('B'); items.append(x); continue
            x = {key: r[key] for key in ('key', 'no', 'itemId', 'html', 'raw', 'hml', '캡처필요', '규칙힌트')}
            x['captures'] = r['captures'] if r['캡처필요'] else {}
            x['캡처있음(필요하면)'] = r['captures']
            if rnd in (2, 'c', 'd'):
                x['의견A'] = S['items'][k].get('A'); x['의견B'] = S['items'][k].get('B')
            if rnd == 'd' and S['items'][k].get('심판'): x['의견C'] = S['items'][k].get('심판')
            items.append(x)
        save(os.path.join(WORK, f'{pre}{n:02d}.json'), {'묶음': n, '라운드': rnd, '생성엔진': g, 'items': items}); n += 1; made += 1
    return made

def a_B_first(): return True   # 기본 --먼저 B(1라운드 Codex는 B 계정)

def eng_note(b, t, who):
    """묶음·태그별로 어느 모델/계정이 봤는지 기록(작업\\엔진.json)"""
    f = os.path.join(WORK, '엔진.json'); m = load(f, {}); m[f'{b}.{t}'] = who; save(f, m)

def eng_of(k):
    """문항 k의 1라운드 생성 엔진"""
    m = load(os.path.join(WORK, '엔진.json'), {})
    for b, keys in bundles(1).items():
        if k in keys: return m.get(f'{b}.A1', '')
    return ''

def bundles(rnd):
    out = {}
    for f in glob.glob(os.path.join(WORK, f'r{rnd}_묶음_*.json')):
        m = re.search(r'(r\w+_묶음_\d+)\.json$', f)
        if m: out[m.group(1)] = [t['key'] for t in (load(f) or {}).get('items') or []]
    return out
def rpath(b, t): return os.path.join(RES, f'{b}.{t}.json')
def got(b, t): return ((load(rpath(b, t)) or {}).get('items')) or {}
def remaining(b, keys, t): g = got(b, t); return sum(1 for k in keys if k not in g)

# ───────── Codex 실행 (A=생성자, B=검증자, 서로 결과 안 봄) ─────────
def run_codex(a, rnd, accs=('A', 'B')):
    codex = a.codex or shutil.which('codex') or shutil.which('codex.cmd')
    if not codex: sys.exit('codex 명령을 찾지 못했습니다(PATH 확인).')
    agents_name = 'AGENTS_HML.md' if rnd == 'h' else 'AGENTS_HML심판.md' if rnd == 'hj' else ('AGENTS_1라운드.md' if rnd == 'v' else f'AGENTS_{rnd}라운드.md')
    AG = AGENTS_H if rnd == 'h' else AGENTS_HJ if rnd == 'hj' else (AGENTS_1 if rnd in (1, 'v') else AGENTS_2)
    AG = AG + rules_text()   # 형순 님(12/12): 규칙집 하나를 Codex·Claude가 같이 읽음
    open(os.path.join(WORK, agents_name), 'w', encoding='utf-8').write(AG)
    open(os.path.join(WORK, 'AGENTS.md'), 'w', encoding='utf-8').write(AG)
    open(os.path.join(WORK, 'CLAUDE.md'), 'w', encoding='utf-8').write(AG)
    os.makedirs(RES, exist_ok=True); os.makedirs(LOG, exist_ok=True)
    try: HELP = subprocess.run([codex, 'exec', '--help'], capture_output=True, timeout=60).stdout.decode('utf-8', 'replace')
    except Exception: HELP = ''
    has = lambda flag: re.search(r'(^|[\s,])' + re.escape(flag) + r'(?=[\s,=<\[]|$)', HELP, re.M) is not None
    X = ['--sandbox', 'workspace-write'] if has('--sandbox') else (['--full-auto'] if has('--full-auto') else [])
    if has('--skip-git-repo-check'): X += ['--skip-git-repo-check']
    CFG = has('-c') or has('--config')
    B = bundles(rnd)
    # 형순 님(12/11): A 계정이 더 닳음 → 기본은 B 계정이 먼저(생성자 역할 'A' 태그), A 계정이 검증
    accounts = {'A': None, 'B': a.B or None} if a.먼저 == 'A' else {'A': a.B or None, 'B': None}
    # 형순 님(12/12): 한도 리셋 전 많이 쓰기 → --먼저 둘: 한 태그만 도는 라운드(1·v)는 두 계정이 나눠 돎
    # 형순 님(12/12): Claude 한도 13시 리셋 전 쓰기 → --claude N: 한 태그만 도는 라운드에 Claude(claude -p)도 N개 같이 돎
    pool = len(accs) == 1 and ((a.먼저 == '둘' and bool(a.B)) or a.claude > 0)
    if a.먼저 == '둘' and a.B: homes = {'계정A': None, '계정B': a.B}
    else: homes = {'계정' + ('B' if accounts[accs[0]] else 'A'): accounts[accs[0]]}
    hslots = {h: a.창 for h in homes}
    if rnd == 'c': homes = {}; hslots = {}   # 심판은 Claude만
    if a.claude > 0: homes['클로드'] = 'CLAUDE'; hslots['클로드'] = a.claude
    if rnd in ('d', 'hj'): homes.pop('클로드', None); hslots.pop('클로드', None)   # 센 모델 심판은 Codex만
    hstop = set(); jobhome = {}
    if a.claude > 0:
        claude = shutil.which('claude') or shutil.which('claude.cmd') or 'claude'
    if not a.B: print('계정 B 경로(--B)가 없어 B도 계정 A로 돌립니다(시험용).')
    # 일감 = (묶음, 태그) — 태그 A/B 는 각자 계정으로
    tagof = lambda acc: f'{acc}{rnd}'
    todo = [(b, acc) for b in sorted(B) for acc in accs if remaining(b, B[b], tagof(acc)) > 0]
    slots = {'A': a.창, 'B': a.창}; stopped = set(); running = {}; noprog = {}
    if pool: slots[accs[0]] = sum(hslots.values())
    total = len(todo)
    print(f'{"HML" if rnd == "h" else rnd}라운드: 묶음 {len(B)}개 × A·B = 일감 {total}개 · 모델 {a.심판모델 if rnd in ("d", "hj") else a.모델} · 강도 {a.심판강도 if rnd in ("d", "hj") else a.강도}')
    def start(b, acc):
        env = dict(os.environ); home = accounts[acc]
        if pool:
            # 12/12 검토 반영: 검증·심판은 생성한 쪽과 다른 모델(그다음 다른 계정)을 먼저 고름
            gen = (load(os.path.join(WORK, b + '.json')) or {}).get('생성엔진') or ''
            fam = lambda x: 'claude' if x == '클로드' else 'codex'
            cand = [x for x in homes if x not in hstop and hslots[x] > 0] or [x for x in homes if x not in hstop]
            h = max(cand, key=lambda x: (bool(gen) and fam(x) != fam(gen), x != gen, hslots[x]))
            hslots[h] -= 1; jobhome[(b, acc)] = h; home = homes[h]
        eng_note(b, tagof(acc), '클로드' if home == 'CLAUDE' else ('계정B' if home and home == a.B else '계정A'))
        if pool:
            if home == 'CLAUDE':
                t = tagof(acc)
                # 파일 읽기·쓰기만 허용(작업 폴더 안 편집 자동 승인)
                cmd = [claude, '-p', '--model', a.claude모델, '--permission-mode', 'acceptEdits', '--allowedTools', 'Read,Write,Edit,Glob,Grep', '--add-dir', DATA]
                lf = open(os.path.join(LOG, f'{b}.{t}.log'), 'a', encoding='utf-8', errors='replace')
                lf.write(f'\n===== {now()} 클로드 시작(캡처)\n'); lf.flush()
                p = subprocess.Popen(cmd, cwd=WORK, env=env, stdin=subprocess.PIPE, stdout=lf, stderr=subprocess.STDOUT)
                p.stdin.write(PROMPT.format(agents=agents_name, b=b, t=t).encode('utf-8')); p.stdin.close()
                running[(b, acc)] = (p, remaining(b, B[b], t), lf, time.time()); return
        if home: env['CODEX_HOME'] = home
        t = tagof(acc)
        mdl, eff = (a.심판모델, a.심판강도) if rnd in ('d', 'hj') else (a.모델, a.강도)
        cmd = [codex, 'exec'] + X + (['-m', mdl] if mdl else []) + (['-c', f'model_reasoning_effort={eff}'] if eff and CFG else []) + ['-']
        lf = open(os.path.join(LOG, f'{b}.{t}.log'), 'a', encoding='utf-8', errors='replace')
        lf.write(f'\n===== {now()} 계정 {acc} 시작\n'); lf.flush()
        p = subprocess.Popen(cmd, cwd=WORK, env=env, stdin=subprocess.PIPE, stdout=lf, stderr=subprocess.STDOUT)
        p.stdin.write(PROMPT.format(agents=agents_name, b=b, t=t).encode('utf-8')); p.stdin.close()
        running[(b, acc)] = (p, remaining(b, B[b], t), lf, time.time())
    def tail(b, t):
        try: return open(os.path.join(LOG, f'{b}.{t}.log'), encoding='utf-8', errors='replace').read()[-3000:]
        except Exception: return ''
    last = 0; t0 = time.time()
    try:
        while todo or running:
            for job in list(running):
                p, before, lf, st = running[job]
                if p.poll() is None: continue
                lf.write(f'\n===== {now()} 끝 ({time.time() - st:.0f}초)\n'); lf.close()
                del running[job]; b, acc = job; slots[acc] += 1; t = tagof(acc)
                jh = jobhome.pop(job, None)
                if jh: hslots[jh] += 1
                left = remaining(b, B[b], t)
                if left == 0: continue
                tl = tail(b, t)
                if re.search(r'unexpected argument|unrecognized|invalid value|Usage: codex|model[^\n]{0,80}(not found|does not exist|not supported|unknown|invalid)', tl) and left >= before:
                    print('\ncodex 실행 인자/모델 이름 오류로 멈춥니다. 로그 끝:\n' + tl[-600:])
                    for p2, *_ in running.values(): p2.terminate()
                    sys.exit(1)
                if LIMIT.search(tl) and left >= before:
                    if jh and jh not in hstop:
                        hstop.add(jh); slots[acc] -= (a.claude if jh == '클로드' else a.창); print(f'\n{jh} 한도 → 그 계정 멈춤')
                        if len(hstop) < len(homes): todo.insert(0, job); continue
                    stopped.add(acc); print(f'\n계정 {acc} 한도 → 이 계정 멈춤'); todo.insert(0, job); continue
                noprog[job] = 0 if left < before else noprog.get(job, 0) + 1
                if noprog[job] >= 3: print(f'\n{b} {t}: 3번 연속 진전 없음 → 건너뜀'); continue
                todo.insert(0, job)
            for acc in ('A', 'B'):
                while slots[acc] > 0 and acc not in stopped:
                    job = next((j for j in todo if j[1] == acc), None)
                    if not job: break
                    todo.remove(job)
                    if remaining(job[0], B[job[0]], tagof(acc)) == 0: continue
                    slots[acc] -= 1; start(*job)
            if not running and todo and all(j[1] in stopped for j in todo):
                if not a.한도대기: print('\n한도로 멈춤. 나중에 다시 돌리면 이어서 함.'); break
                print(f'\n한도 → {a.한도대기}분 뒤 다시 ({datetime.datetime.now():%H:%M})'); time.sleep(a.한도대기 * 60); stopped.clear()
                if pool and hstop: slots[accs[0]] += sum(a.claude if h == '클로드' else a.창 for h in hstop); hstop.clear()
                continue
            if time.time() - last > 30:
                last = time.time()
                print(f'\r[{datetime.datetime.now():%H:%M}] 남은 일감 {len(todo)} · 도는 중 {len(running)} · {(time.time() - t0) / 60:.0f}분   ', end='', flush=True)
            time.sleep(3)
    except KeyboardInterrupt:
        print('\n멈춤(저장된 결과는 남음).')
        for p, *_ in running.values(): p.terminate()
        raise
    print()

def collect(rnd):
    """결과 파일 → {key: {'A':…, 'B':…}}"""
    out = {}
    for b in bundles(rnd):
        for acc in ('A', 'B'):
            for k, v in got(b, f'{acc}{rnd}').items():
                if isinstance(v, dict): out.setdefault(k, {})[acc] = v
    return out

# ───────── 비교 ─────────
def norm_issue(x):
    if not isinstance(x, dict): return None
    eds = []
    for e in x.get('edits') or []:
        if isinstance(e, dict) and e.get('field') and isinstance(e.get('find'), str) and isinstance(e.get('replace'), str):
            eds.append({'field': e['field'], 'find': e['find'], 'replace': e['replace']})
    return {'구분': str(x.get('구분') or '확인 필요'), '위치': str(x.get('위치') or ''), '내용': str(x.get('내용') or ''),
            '근거': str(x.get('근거') or ''), '크기': str(x.get('크기') or ''), 'edits': eds}

def apply(raw, edits):
    """edits 적용. (결과, 문제점 목록)"""
    cur = dict(raw); bad = []
    for e in edits:
        v = cur.get(e['field'])
        if v is None: bad.append(f'{e["field"]}: 그런 칸 없음'); continue
        if e.get('all'):
            cur[e['field']] = v.replace(e['find'], e['replace']); continue
        if re.sub(r'\s', '', e['find']) == re.sub(r'\s', '', e['replace']): bad.append(f'{e["field"]}: 공백만 바꿈'); continue
        tags = lambda s: re.findall(r'<(?:img|table|t[rdh])\b[^>]*>', s)
        if tags(e['find']) != tags(e['replace']): bad.append(f'{e["field"]}: 표·그림 태그를 바꿈'); continue
        n = v.count(e['find']) if e['find'] else 0
        if n != 1: bad.append(f'{e["field"]}: find {n}번 나옴 ({e["find"][:30]})'); continue
        cur[e['field']] = v.replace(e['find'], e['replace'], 1)
    return cur, bad

def judge(r, v):
    """한 검수자 판단 → 비교용 요약"""
    if not isinstance(v, dict): return None
    iss = [y for y in (norm_issue(x) for x in v.get('문제점') or []) if y]
    eds = [e for x in iss if x['구분'] in ('변환 오류', '원본 오류') for e in x['edits']]
    after, bad = apply(dict(apply(r['raw'], r['rule_edits'])[0]), eds)
    flat = {k: re.sub(r'\s+', '', h2t(s)) for k, s in after.items()}
    return {'iss': iss, 'edits': eds, 'after': after, 'flat': flat, 'bad': bad,
            '원본': sorted({x['위치'] for x in iss if x['구분'] == '원본 오류'}),
            '확인': any(x['구분'] == '확인 필요' for x in iss),
            '정답판정': v.get('정답판정'), '풀이답': v.get('풀이답'), '메모': v.get('메모', '')}

def decide(r, ja, jb):
    """같으면 확정, 다르면 None + 이유"""
    if not ja or not jb: return None, '결과 없음'
    if ja['bad'] or jb['bad']: return None, '고칠안이 원문과 안 맞음: ' + '; '.join((ja['bad'] + jb['bad'])[:3])
    if ja['flat'] != jb['flat']: return None, '고친 결과가 다름'
    if ja['원본'] != jb['원본']: return None, '원본 오류 판단이 다름'
    if ja['확인'] or jb['확인']: return None, '확인 필요라고 함'
    if ja['정답판정'] != jb['정답판정']: return None, '정답판정 다름'
    if ja['정답판정'] != '맞음' and not ja['edits']: return None, f'정답판정 {ja["정답판정"]}인데 고칠안 없음'
    # 같음
    # 형순 님(12/11): 두 검수자가 같으면 원본 오류·정답 칸도 그냥 고침
    return ('수정' if ja['edits'] or r['rule_edits'] else '깨끗'), '두 검수자 같음'

def 칸위치(f):
    if f in ANSWER_FIELDS: return '정답'
    if f in ('explanationHtml', 'modelAnswerHtml', 'gradingCriteriaHtml'): return '풀이'
    return '문제'

def 수식뼈대(s):
    t = h2t(s)
    return re.sub(r'[가-힣ㄱ-ㅎㅏ-ㅣ\s.,·:;!?\'"~…「」『』]', '', t)  # 한글·문장부호 뺀 나머지(수·식·기호)

def 큰수정(it):
    """형순 님(12/11): 정답 바뀜·문제 자체가 틀린 것 따로 표시. 반환: '정답 바뀜' / '문제 내용' / '풀이 내용' / ''"""
    js = [judge_cache for judge_cache in (it.get('_jA'), it.get('_jB')) if judge_cache]
    iss = [x for j in js for x in j['iss'] if x['구분'] in ('변환 오류', '원본 오류') and x['edits']]
    eds = [e for e in it.get('edits') or [] if e.get('src') != '규칙']
    if any(e['field'] in ANSWER_FIELDS for e in eds) or any(j['정답판정'] == '틀림' for j in js): return '정답 바뀜'
    big = set()
    for x in iss:  # 변환 오류(HTML을 원본대로)는 뺌, 원본 자체가 틀린 것만
        if x['구분'] != '원본 오류' or x['크기'] == '오타': continue
        for e in x['edits']:
            if x['크기'] == '내용' or 수식뼈대(e['find']) != 수식뼈대(e['replace']): big.add(칸위치(e['field']))
    return '문제 내용' if '문제' in big else ('풀이 내용' if '풀이' in big else '')

def settle(it, r, ja, who, jb=None):
    it['단계'] = '확정'; it['edits'] = r['rule_edits'] + ja['edits']; it['누가'] = who
    it['결과'] = '수정' if it['edits'] else ('HML 확인' if ja['원본'] else '깨끗')
    if ja['원본']: it['원본오류'] = ja['원본']
    it['채택원본'] = [{k2: x[k2] for k2 in ('구분', '위치', '내용', '근거', '크기', 'edits') if k2 in x} for x in ja['iss'] if x['구분'] == '원본 오류']
    it['_jA'], it['_jB'] = ja, jb
    it['큰수정'] = 큰수정(it)
    it.pop('_jA', None); it.pop('_jB', None)

def step_old_same(S, recs):
    """예전 규칙으로 사람에게 간 '두 검수자 같음' 문항 → 자동 확정"""
    R = {r['key']: r for r in recs}; n = 0
    for k, it in S['items'].items():
        if it['단계'] == '사람' and k in R and ('같음' in str(it.get('이유')) or '정답 칸 수정' in str(it.get('이유'))):
            ja = judge(R[k], it.get('A'))
            if ja: settle(it, R[k], ja, 'AI 같음', judge(R[k], it.get('B'))); n += 1
    if n: logline(S, f'두 검수자 같은 문항 {n}개 자동 확정(사람 확인 안 함)')

def step_big(S, recs):
    """이미 확정된 문항도 큰 수정 표시 다시 계산"""
    R = {r['key']: r for r in recs}
    for k, it in S['items'].items():
        if it['단계'] != '확정' or k not in R or it.get('누가') == '사람': continue
        it['_jA'], it['_jB'] = judge(R[k], it.get('A')), judge(R[k], it.get('B'))
        it['큰수정'] = 큰수정(it); it.pop('_jA', None); it.pop('_jB', None)

def sampled(k, r=None):
    """깨끗한 문항 중 B가 다시 볼 표본(문항마다 고정). 12/12 검토 반영: 그림·HML 못 읽음·규칙힌트 문항은 30%, 나머지 10%"""
    import hashlib
    h = int(hashlib.md5(k.encode('utf-8')).hexdigest(), 16) % 10
    risky = bool(r and (r.get('캡처필요') or r.get('규칙힌트')))
    return h < 3 if risky else h == 0

def step_a_only(S, recs):
    """형순 님(12/11 토큰 절약): A가 먼저 전부 봄. A가 깨끗하다고 본 문항은 표본 10%만 B 검증, 나머지는 A만으로 확정.
    A가 고칠 것·확인 필요를 낸 문항은 B가 따로(A 답 안 보고) 봄."""
    R = {r['key']: r for r in recs}; res = collect(1); n = {}
    for k, it in S['items'].items():
        if it['단계'] != '대기' or k not in R or 'A' not in res.get(k, {}): continue
        if 'B' in res[k]: continue   # 예전 방식(둘 다 돈 문항)은 step_compare가 처리
        ja = judge(R[k], res[k]['A']); it['A'] = res[k]['A']
        # 12/12 검토 반영: '맞음'이고 풀이답이 있을 때만 깨끗(판단불가·빈 결과는 검증으로)
        clean = ja and not ja['iss'] and ja['정답판정'] == '맞음' and str(ja.get('풀이답') or '').strip() and not ja['bad']
        if clean and not sampled(k, R[k]):
            settle(it, R[k], ja, 'A만(깨끗)'); it['이유'] = 'A 깨끗'
        else:
            it['단계'] = '검증'; it['표본'] = bool(clean)
        n[it['단계']] = n.get(it['단계'], 0) + 1
    if n: logline(S, 'A 먼저: ' + ', '.join(f'{k} {v}' for k, v in n.items()))

def step_claude_capfix(S, recs):
    """12/12: 캡처 폴더를 못 읽던 Claude 판(로그에 '클로드 시작'만, '(캡처)' 없음)이 A만(깨끗)으로 확정한
    캡처필요 문항 → 검증으로 되돌려 다른 AI가 캡처 보고 다시 봄."""
    R = {r['key']: r for r in recs}; old = set()
    for f in glob.glob(os.path.join(LOG, 'r1_묶음_*.A1.log')):
        try: t = open(f, encoding='utf-8', errors='replace').read()
        except Exception: continue
        if '클로드 시작' in t and '클로드 시작(캡처)' not in t: old.add(os.path.basename(f).split('.')[0])
    if not old: return
    keys = set()
    for b in old:
        for x in (load(os.path.join(WORK, b + '.json')) or {}).get('items') or []: keys.add(x['key'])
    n = 0
    for k in keys:
        it = S['items'].get(k)
        if not it or k not in R or not R[k]['캡처필요'] or it.get('캡처재검'): continue
        if it.get('단계') == '확정' and it.get('누가') == 'A만(깨끗)':
            it['단계'] = '검증'; it['표본'] = False; it['캡처재검'] = True; n += 1
    if n: logline(S, f'Claude 캡처 못 본 문항 검증으로 되돌림: {n}')

def c_target(it):
    """형순 님(12/12) '사람 확인도 루프 돌리자': 2라운드 뒤에도 달라 사람에게 간 문항 → Claude가 세 번째로 봄"""
    return it.get('단계') == '사람' and not it.get('같음') and not it.get('심판') and it.get('누가') != '사람' and it.get('A') and it.get('B')

def d_target(it):
    """12/12 형순 님(월요일까지 계속): Claude 심판 뒤에도 사람에 남은 문항 → 더 센 Codex 모델(--심판모델)이 네 번째로 봄"""
    return it.get('단계') == '사람' and not it.get('같음') and not it.get('심판2') and it.get('누가') != '사람' and it.get('A') and it.get('B')

def step_judge3(S, recs, rnd='c'):
    key, tgt, label = ('심판', c_target, 'Claude') if rnd == 'c' else ('심판2', d_target, '센 모델')
    R = {r['key']: r for r in recs}; res = collect(rnd); n = {}
    for k, it in S['items'].items():
        if not tgt(it) or k not in R or 'A' not in res.get(k, {}): continue
        r = R[k]; jc = judge(r, res[k]['A']); it[key] = res[k]['A']
        sides = ('A', 'B') + (('심판',) if rnd == 'd' and it.get('심판') else ())
        for side in sides:
            jo = judge(r, it.get(side)); d, why = decide(r, jc, jo)
            if d in ('깨끗', '수정'):
                settle(it, r, jc, f'AI 심판({label}=의견{side})', jo); it['이유'] = f'{label} 심판이 의견{side}와 같음'; break
        else:
            it['이유'] = str(it.get('이유', '')) + f' / {label} 심판도 다름'
        n[it['단계']] = n.get(it['단계'], 0) + 1
    if n: logline(S, f'심판({label}): ' + ', '.join(f'{k} {v}' for k, v in n.items()))

def step_rule_fix(S, recs):
    """12/12 검토 반영: 예전 규칙으로 'A만(깨끗)' 확정된 문항 중 판단불가·풀이답 없음 → 검증으로 되돌림(한 번만)"""
    R = {r['key']: r for r in recs}; n = 0
    for k, it in S['items'].items():
        if it.get('단계') != '확정' or it.get('누가') != 'A만(깨끗)' or it.get('규칙재검') or k not in R: continue
        a = it.get('A') or {}
        if a.get('정답판정') != '맞음' or not str(a.get('풀이답') or '').strip():
            it['단계'] = '검증'; it['표본'] = False; it['규칙재검'] = True; n += 1
    if n: logline(S, f'판단불가·풀이답 없음으로 깨끗 확정됐던 문항 검증으로 되돌림: {n}')

def step_verify(S, recs):
    R = {r['key']: r for r in recs}; resv = collect('v'); n = {}; smp = S.setdefault('표본', {})
    for k, it in S['items'].items():
        if it['단계'] != '검증' or k not in R or 'B' not in resv.get(k, {}): continue
        r = R[k]; ja, jb = judge(r, it.get('A')), judge(r, resv[k]['B'])
        it['B'] = resv[k]['B']; it['r1'] = {'A': it.get('A'), 'B': it['B']}
        d, why = decide(r, ja, jb)
        if it.get('표본'): smp[k] = d in ('깨끗', '수정')
        if d in ('깨끗', '수정'): settle(it, r, ja, 'AI 1라운드', jb)
        else: it['단계'] = '2라운드'
        it['이유'] = why; n[it['단계']] = n.get(it['단계'], 0) + 1
    if n: logline(S, 'B 검증: ' + ', '.join(f'{k} {v}' for k, v in n.items()))
    if smp:
        ok = sum(1 for v in smp.values() if v); rate = ok / len(smp)
        logline(S, f'표본 정확도(A 깨끗 → B도 같음): {ok}/{len(smp)} = {rate:.1%}' + (' ⚠ 95% 미만' if rate < 0.95 and len(smp) >= 20 else ''))

def step_compare(S, recs, rnd):
    R = {r['key']: r for r in recs}; res = collect(rnd); n = {}
    want = '대기' if rnd == 1 else '2라운드'
    for k, it in S['items'].items():
        if it['단계'] != want or k not in res or set(res[k]) != {'A', 'B'}: continue
        r = R.get(k)
        if not r: continue
        ja, jb = judge(r, res[k]['A']), judge(r, res[k]['B'])
        it['A'] = res[k]['A']; it['B'] = res[k]['B']; it[f'r{rnd}'] = {'A': res[k]['A'], 'B': res[k]['B']}
        d, why = decide(r, ja, jb)
        if d in ('깨끗', '수정'):
            settle(it, r, ja, f'AI {rnd}라운드', jb)
        elif d == '사람':
            it['단계'] = '사람'; it['이유'] = why; it['같음'] = True
        else:
            it['단계'] = '2라운드' if rnd == 1 else '사람'; it['이유'] = why
        it['이유'] = why; n[it['단계']] = n.get(it['단계'], 0) + 1
    logline(S, f'{rnd}라운드 비교: ' + ', '.join(f'{k} {v}' for k, v in n.items()))

# ───────── 사람 ─────────
def human_files():
    fs = glob.glob(os.path.join(HERE, '사람결정*.json'))
    dl = os.path.join(os.path.expanduser('~'), 'Downloads')
    fs += glob.glob(os.path.join(dl, '사람결정*.json'))
    return sorted(set(fs), key=os.path.getmtime)

def step_human_in(S, recs):
    R = {r['key']: r for r in recs}; ans = load(ANS, {}); n = 0
    for f in human_files():
        j = load(f) or {}
        if j.get('kind') != 'loopDecision': continue
        for k, v in (j.get('items') or {}).items():
            it = S['items'].get(k); r = R.get(k)
            if not it or not r or it['단계'] != '사람' or not v.get('pick'): continue
            pick = v['pick']
            if pick in ('A', 'B'):
                jj = judge(r, it.get(pick)); eds = (jj or {}).get('edits') or []
                it['단계'] = '확정'; it['결과'] = '수정' if eds or r['rule_edits'] else '깨끗'; it['edits'] = r['rule_edits'] + eds
                if jj and jj['원본']: it['원본오류'] = jj['원본']
                it['_jA'] = jj; it['큰수정'] = 큰수정(it); it.pop('_jA', None)
            elif pick == '그대로':
                it['단계'] = '확정'; it['결과'] = '수정' if r['rule_edits'] else '깨끗'; it['edits'] = list(r['rule_edits'])
            elif pick == '직접':
                it['단계'] = '확정'; it['결과'] = '직접 수정'; it['edits'] = list(r['rule_edits'])
            else: continue
            it['누가'] = '사람'; it['메모'] = v.get('memo', '')
            ans[k] = {'pick': pick, 'memo': v.get('memo', ''), 'edits': it['edits'], 'at': j.get('at') or now(), 'A': it.get('A'), 'B': it.get('B')}
            n += 1
    if n: save(ANS, ans); logline(S, f'사람 결정 반영 {n}문항 → 정답셋 {len(ans)}문항')

def esc(s): return html.escape(str(s or ''))
def opinion_html(r, v):
    j = judge(r, v)
    if not j: return '<i>결과 없음</i>'
    out = [f'<div class="pd">풀이답 {esc(j["풀이답"])} · 정답 {esc(j["정답판정"])}</div>']
    if not j['iss']: out.append('<div class="ok">문제 없음</div>')
    for x in j['iss']:
        out.append(f'<div class="is"><b>{esc(x["구분"])}</b> · {esc(x["위치"])} · {esc(x["내용"])}<br><small>{esc(x["근거"])}</small>')
        for e in x['edits']:
            out.append(f'<div class="ed"><span class="del">{esc(e["find"])}</span> → <span class="ins">{esc(e["replace"])}</span> <small>({esc(e["field"])})</small></div>')
        out.append('</div>')
    if j['bad']: out.append('<div class="bad">고칠안 문제: ' + esc('; '.join(j['bad'])) + '</div>')
    if j['메모']: out.append(f'<div class="memo">메모: {esc(j["메모"])}</div>')
    return ''.join(out)

PAGE = r"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>사람 고르기</title><style>
body{font-family:sans-serif;margin:0;background:#f4f5f7}header{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;padding:10px 16px;z-index:9;display:flex;gap:12px;align-items:center}
.card{background:#fff;margin:14px;padding:12px 14px;border:1px solid #ddd;border-radius:8px}.card.done{opacity:.55}
.cols{display:flex;gap:12px}.cols>div{flex:1;min-width:0}.txt{white-space:pre-wrap;font-size:13px;background:#fafafa;border:1px solid #eee;padding:8px;max-height:260px;overflow:auto}
img{max-width:100%;border:1px solid #eee}.op{border:2px solid #ddd;border-radius:8px;padding:8px;font-size:13px}.op.sel{border-color:#1a73e8;background:#eef4ff}
.is{margin:6px 0}.ed{font-family:monospace;font-size:12px;margin:3px 0}.del{background:#fde2e2}.ins{background:#e2f6e2}.ok{color:#188038}.bad{color:#c5221f}
button{padding:6px 12px;border:1px solid #bbb;border-radius:6px;background:#fff;cursor:pointer}button.on{background:#1a73e8;color:#fff;border-color:#1a73e8}
.why{color:#a50;font-size:13px}textarea{width:100%;height:36px}</style></head><body>
<header><b>사람 고르기</b><span id="cnt"></span><button onclick="saveIt()">결정 저장(파일)</button><small>저장하면 '다운로드'에 사람결정_….json 이 생기고, 루프가 알아서 읽습니다.</small></header>
<div id="list"></div><script>
const D=__DATA__;const KEY='loopDecision';let S={};try{S=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
function put(){localStorage.setItem(KEY,JSON.stringify(S));draw()}
function draw(){const L=document.getElementById('list');L.innerHTML='';let n=0;
for(const it of D.items){const s=S[it.key]||{};if(s.pick)n++;const c=document.createElement('div');c.className='card'+(s.pick?' done':'');
c.innerHTML=`<div><b>${it.sname} ${it.no}번</b> · 문항ID ${it.itemId} <span class="why">· ${it.why}</span></div>
<div class="cols"><div><b>HTML(웹)</b><div class="txt">${it.html}</div></div><div><b>HML(원본)</b><div class="txt">${it.hml}</div></div></div>
${it.caps.length?'<details><summary>캡처 보기</summary>'+it.caps.map(u=>'<img loading="lazy" src="'+u+'">').join('')+'</details>':''}
${it.same?`<div style="margin-top:8px" class="op ${s.pick=='A'?'sel':''}"><b>AI 의견(두 검수자 같음)</b>${it.A}</div>`:`<div class="cols" style="margin-top:8px"><div class="op ${s.pick=='A'?'sel':''}"><b>A 의견</b>${it.A}</div><div class="op ${s.pick=='B'?'sel':''}"><b>B 의견</b>${it.B}</div></div>`}
<div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">${(it.same?[['A','맞음(이대로 고침)'],['그대로','아님(고칠 것 없음)'],['직접','직접 고침']]:[['A','A가 맞음'],['B','B가 맞음'],['그대로','둘 다 아님(고칠 것 없음)'],['직접','둘 다 아님(직접 고침)']]).map(([k,t])=>`<button class="${s.pick==k?'on':''}" data-k="${k}">${t}</button>`).join('')}</div>
<textarea placeholder="메모(선택)">${s.memo||''}</textarea>`;
c.querySelectorAll('button').forEach(b=>b.onclick=()=>{S[it.key]=Object.assign(S[it.key]||{},{pick:b.dataset.k});put()});
c.querySelector('textarea').onchange=e=>{S[it.key]=Object.assign(S[it.key]||{},{memo:e.target.value});localStorage.setItem(KEY,JSON.stringify(S))};L.appendChild(c)}
document.getElementById('cnt').textContent=n+' / '+D.items.length+' 고름'}
function saveIt(){const t=new Date();const p=x=>String(x).padStart(2,'0');const name='사람결정_'+p(t.getMonth()+1)+p(t.getDate())+'_'+p(t.getHours())+p(t.getMinutes())+'.json';
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({kind:'loopDecision',made:D.made,at:t.toISOString(),items:S},null,1)],{type:'application/json'}));a.download=name;a.click()}
draw();</script></body></html>"""

def step_human_page(S, recs):
    R = {r['key']: r for r in recs}; items = []
    for k, it in S['items'].items():
        if it['단계'] != '사람': continue
        r = R.get(k)
        if not r: continue
        caps = ['file:///' + os.path.abspath(p).replace('\\', '/') for p in r['captures'].values()]  # 12/14: 다른 폴더로 옮겨도 캡처 보이게
        if '같음' in str(it.get('이유')) or '정답 칸 수정' in str(it.get('이유')): it['같음'] = True
        items.append({'key': k, 'sname': r['sname'], 'no': r['no'], 'itemId': r['itemId'], 'why': esc(it.get('이유')),
                      'html': esc('\n\n'.join(f'[{a}] {b}' for a, b in r['html'].items())),
                      'hml': esc('\n\n'.join(f'[{a}] {b if b is not None else "(못 읽음)"}' for a, b in r['hml'].items())),
                      'caps': caps, 'A': opinion_html(r, it.get('A')), 'B': opinion_html(r, it.get('B')), 'same': bool(it.get('같음'))})
    p = os.path.join(HERE, '사람고르기.html')
    if not items:
        if os.path.exists(p): os.remove(p)
        return 0
    data = json.dumps({'made': datetime.datetime.now().strftime('%m%d%H%M'), 'items': items}, ensure_ascii=False).replace('</', '<\\/')
    open(p, 'w', encoding='utf-8').write(PAGE.replace('__DATA__', data))
    return len(items)

# ───────── HML 수정 단계 (형순 님 12/11: 원본 오류는 한글 편집기도 고침) ─────────
def parse_hml(path):
    """HML → {'eqs': 수식 목록, 'text': 글(수식 자리는 [수식n])}"""
    try: b = open(path, 'rb').read()
    except Exception: return None
    t = b.decode('utf-16') if b[:2] in (b'\xff\xfe', b'\xfe\xff') else b.decode('utf-8', 'replace')
    body = t[t.find('<BODY'):] if '<BODY' in t else t
    eqs, out = [], []
    for m in re.finditer(r'<CHAR\b[^>]*/>|<CHAR\b[^>]*>(.*?)</CHAR>|<EQUATION\b.*?<SCRIPT[^>]*>(.*?)</SCRIPT>.*?</EQUATION>|</P>', body, re.S):
        if m.group(2) is not None: eqs.append(html.unescape(m.group(2))); out.append(f'[수식{len(eqs)}]')
        elif m.group(1) is not None: out.append(html.unescape(re.sub(r'<[^>]+>', '', m.group(1))))
        elif m.group(0).startswith('</P'): out.append('\n')
    return {'eqs': eqs, 'text': re.sub(r'\n\s*\n+', '\n', ''.join(out)).strip()}

def hml_parsed(r):
    fd = os.path.join(DATA, r['folder'], 'hml')
    return {'question': parse_hml(os.path.join(fd, f"{r['itemId']}_Q.hml")), 'explain': parse_hml(os.path.join(fd, f"{r['itemId']}_A.hml"))}

def hml_target(it):
    return it.get('단계') == '확정' and it.get('원본오류') and it.get('결과') in ('수정', 'HML 확인') and not it.get('HML') and it.get('누가') != '사람'

def hml_item(it, r):
    iss = it.get('채택원본') or [x for x in (norm_issue(y) for y in ((it.get('A') or {}).get('문제점') or [])) if x and x['구분'] == '원본 오류']
    after, _ = apply(r['raw'], it.get('edits') or [])
    return {'key': r['key'], 'no': r['no'], 'itemId': r['itemId'], '원본오류': iss, 'HML': hml_parsed(r),
            'HTML고친뒤': {k: h2t(v) for k, v in after.items()}, 'captures': r['captures']}

_nz = lambda x: re.sub(r'\s+', '', str(x or ''))
def check_hml(H, hed):
    bad = []
    for e in hed:
        h = H.get(e.get('slot'))
        if not h: bad.append(f'{e.get("slot")}: HML 못 읽음'); continue
        f, nth = e.get('find') or '', int(e.get('nth') or 0)
        if e.get('kind') == 'eq': n = sum(1 for q in h['eqs'] if _nz(q) == _nz(f))
        else:
            if '\n' in f or '\n' in str(e.get('to') or ''): bad.append('글자에 줄바꿈'); continue
            n = re.sub(r'\[수식\d+\]', '\u0000', h['text']).count(f) if f else 0
        if n == 0: bad.append(f'{e.get("slot")} "{f[:30]}": 없음')
        elif n > 1 and not (1 <= nth <= n): bad.append(f'{e.get("slot")} "{f[:30]}": {n}곳(nth 필요)')
        if _nz(f) == _nz(e.get('to')): bad.append('바뀌는 것 없음')
        if not str(e.get('to') or '').strip(): bad.append('지우기 수정은 못 함')
    return bad

def hml_norm(v):
    if not isinstance(v, dict): return None
    eds = [{'slot': str(e.get('slot')), 'kind': 'eq' if e.get('kind') == 'eq' else 'text', 'find': str(e.get('find') or ''), 'to': str(e.get('to') or ''),
            'nth': int(e.get('nth') or 0), 'why': str(e.get('why') or '')} for e in v.get('hml_edits') or [] if isinstance(e, dict)]
    return {'verdict': str(v.get('verdict') or ''), 'edits': eds, 'sig': sorted((e['slot'], e['kind'], _nz(e['find']), _nz(e['to']), e['nth']) for e in eds)}

def step_hml_compare(S, recs):
    R = {r['key']: r for r in recs}; res = collect('h'); n = {}
    for k, it in S['items'].items():
        if not hml_target(it) or k not in res or set(res[k]) != {'A', 'B'} or k not in R: continue
        a, b = hml_norm(res[k]['A']), hml_norm(res[k]['B'])
        if a and b and a['verdict'] == b['verdict'] == '수정' and a['sig'] == b['sig']:
            bad = check_hml(hml_parsed(R[k]), a['edits'])
            it['HML'] = {'st': '확정', 'edits': a['edits']} if not bad else {'st': '직접', 'why': '; '.join(bad)}
        elif a and b and a['verdict'] == b['verdict'] == '수정 불필요': it['HML'] = {'st': '불필요'}
        else: it['HML'] = {'st': '직접', 'why': f'A {a and a["verdict"]} / B {b and b["verdict"]}' + (' · 수정안 다름' if a and b and a['verdict'] == b['verdict'] else '')}
        it['HML']['A'] = res[k]['A']; it['HML']['B'] = res[k]['B']
        n[it['HML']['st']] = n.get(it['HML']['st'], 0) + 1
    if n: logline(S, 'HML 단계: ' + ', '.join(f'{k} {v}' for k, v in n.items()))

def hj_target(it):
    """12/14: HML 수정안이 A·B 둘 다 '수정'인데 서로 다른 문항 → 세 번째 검수자"""
    h = it.get('HML') or {}
    if h.get('st') != '직접' or it.get('HML심판'): return False
    a, b = hml_norm(h.get('A')), hml_norm(h.get('B'))
    return bool(a and b and a['verdict'] == b['verdict'] == '수정' and a['sig'] != b['sig'])

def step_hml_judge(S, recs):
    """세 번째 검수자 수정안이 A나 B와 똑같고 HML 안 위치 확인되면 확정"""
    R = {r['key']: r for r in recs}; res = collect('hj'); n = {}
    for k, it in S['items'].items():
        if not hj_target(it) or k not in res or 'A' not in res[k] or k not in R: continue
        c = hml_norm(res[k]['A']); h = it['HML']
        a, b = hml_norm(h.get('A')), hml_norm(h.get('B'))
        it['HML심판'] = res[k]['A']
        if c and c['verdict'] == '수정' and c['sig'] in (a['sig'], b['sig']):
            bad = check_hml(hml_parsed(R[k]), c['edits'])
            if not bad:
                h['st'] = '확정'; h['edits'] = c['edits']; h['why'] = 'HML 심판이 ' + ('A' if c['sig'] == a['sig'] else 'B') + '와 같음'
                n['확정'] = n.get('확정', 0) + 1; continue
        n['그대로 직접'] = n.get('그대로 직접', 0) + 1
    if n: logline(S, 'HML 심판: ' + ', '.join(f'{k} {v}' for k, v in n.items()))

# ───────── 결과 ─────────
CMS_ITEM = 'https://itemcms.dongahub.com/item/all/detail.donga?itemId='
CMP_PAGE = r"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>수정 비교</title>
<script>window.MathJax={tex:{inlineMath:[['$','$']],macros:{overgroup:['\\overset{\\frown}{#1}',1],wideparen:['\\overset{\\frown}{#1}',1],bm:['\\boldsymbol{#1}',1]}},svg:{fontCache:'global'}};</script>
<script async src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-svg.js"></script>
<style>body{font-family:'Malgun Gothic',sans-serif;margin:0;background:#f4f4f4}
header{position:sticky;top:0;background:#fff;border-bottom:1px solid #ccc;padding:8px 14px;z-index:9}
header button{margin-right:6px}.it{background:#fff;margin:12px;padding:10px 14px;border:1px solid #ddd;border-radius:6px}
.hd{font-weight:bold;margin-bottom:6px}.hd a{color:#0645ad}.tag{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;margin-right:6px;color:#fff}
.t정답{background:#d33}.t문제{background:#e67e00}.t풀이{background:#2a7ae2}.t작은{background:#999}
.f{margin:8px 0}.fn{font-size:12px;color:#666}.row{display:flex;gap:10px}.col{flex:1;border:1px solid #ddd;padding:6px;overflow:auto;max-height:600px}
.col h4{margin:0 0 4px;font-size:12px;color:#888}mark.b{background:#fdd}mark.a{background:#cfc}.ed{font-size:12px;color:#444;background:#fafafa;padding:4px;margin-top:4px;white-space:pre-wrap}
.hide{display:none}.jd{margin-top:8px}.jd button{margin-right:6px}.jd .on{outline:3px solid #333}.why{font-size:12px;color:#a40;margin:4px 0}.jd button[data-v=ok].on{background:#2e9d4a;color:#fff}.jd button[data-v=bad].on{background:#e08a00;color:#fff}.jd button[data-v=drop].on{background:#c0392b;color:#fff}.jd button{font-size:14px;padding:3px 10px;margin-right:4px}</style></head><body>
<header><b>수정 비교</b> (왼쪽 수정 전 · 오른쪽 수정 후, 제목 누르면 CMS 문항) &nbsp;
<button onclick="f('big')">큰 수정만</button><button onclick="f('all')">전체</button><span id="n"></span>
&nbsp; <b id="cnt"></b> <button onclick="save()" style="background:#2a7ae2;color:#fff">판정 저장(다운로드)</button> <small>처음엔 모두 '맞음'. 틀린 것만 되돌림·폐기로 바꾸세요.</small></header>
<div id="L"></div>
<script>const D=__DATA__;
const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
function mk(h,list,cls){const dl=x=>{let c=0;for(let i=0;i<x.length;i++)if(x[i]=='$'&&x[i-1]!='\\')c++;return c};for(const t of list){if(!t||h.split(t).length!=2)continue;let s=h.indexOf(t),e=s+t.length;if(dl(h.slice(0,s))%2){const k=h.lastIndexOf('$',s-1);if(k>=0)s=k}if(dl(h.slice(0,e))%2){const k=h.indexOf('$',e);if(k>=0)e=k+1}const seg=h.slice(s,e);if(/<(?![^<>]*>)|^[^<]*>/.test(seg))continue;h=h.slice(0,s)+'<mark class="'+cls+'">'+seg+'</mark>'+h.slice(e)}return h}
function draw(mode){const L=document.getElementById('L');const out=[];let n=0;
for(const it of D){if(mode=='big'&&!it.big)continue;n++;
const tg=it.big?'<span class="tag t'+it.big.slice(0,2)+'">'+it.big+'</span>':'<span class="tag t작은">작은 수정</span>';
let h='<div class="it"><div class="hd">'+tg+'<a href="'+it.url+'" target="_blank">'+esc(it.sname)+' '+esc(it.no)+'번 ('+it.itemId+')</a> <small>'+esc(it.note||'')+'</small></div>'
+(it.why?'<div class="why">AI 이유: '+esc(it.why)+'</div>':'');
for(const f of it.fields){h+='<div class="f"><div class="fn">'+esc(f.name)+'</div><div class="row"><div class="col"><h4>수정 전</h4>'+mk(f.before,f.finds,'b')+'</div><div class="col"><h4>수정 후</h4>'+mk(f.after,f.reps,'a')+'</div></div>'
+'<div class="ed mathjax_ignore tex2jax_ignore">'+f.eds.map(e=>esc(e.find)+'  →  '+esc(e.replace)).join('\n')+'</div></div>'}
const v=vv(it.itemId);const B=(k,t)=>'<button data-v="'+k+'" class="'+(v==k?'on':'')+'" onclick="j(\''+it.itemId+'\',\''+k+'\')">'+t+'</button>';
h+='<div class="jd" data-id="'+it.itemId+'">'+B('ok','✓ 맞음')+B('bad','↩ 되돌림')+B('drop','🗑 폐기')
+'<input size="40" placeholder="메모" value="'+esc((J[it.itemId]||{}).memo||'')+'" onchange="m(\''+it.itemId+'\',this.value)"></div>';
out.push(h+'</div>')}L.innerHTML=out.join('');
document.getElementById('n').textContent=n+'문항';if(window.MathJax&&MathJax.typesetPromise)MathJax.typesetPromise()}
const KEY='bigCheck_'+location.pathname;let J=JSON.parse(localStorage.getItem(KEY)||'{}');let MODE='big';
const DEF=Object.fromEntries(D.map(x=>[x.itemId,x.def||'ok']));function vv(id){return (J[id]||{}).v||DEF[id]}
function cnt(){const a=D.map(x=>vv(x.itemId));document.getElementById('cnt').textContent='맞음 '+a.filter(x=>x=='ok').length+' · 되돌림 '+a.filter(x=>x=='bad').length+' · 폐기 '+a.filter(x=>x=='drop').length}
function j(id,v){J[id]=Object.assign(J[id]||{},{v});localStorage.setItem(KEY,JSON.stringify(J));document.querySelectorAll('.jd[data-id="'+id+'"] button').forEach(b=>b.classList.toggle('on',b.dataset.v==v));cnt()}
function m(id,t){J[id]=Object.assign(J[id]||{},{memo:t});localStorage.setItem(KEY,JSON.stringify(J))}
function save(){const b=new Blob([JSON.stringify({kind:'bigCheck',at:new Date().toISOString(),page:location.pathname.split('/').pop(),d:Object.fromEntries(D.map(x=>[x.itemId,Object.assign({v:DEF[x.itemId]},J[x.itemId]||{})]))},null,1)],{type:'application/json'});
const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='큰수정확인_'+new Date().toISOString().slice(0,16).replace(/[:T]/g,'')+'.json';a.click()}
function f(m){MODE=m;draw(m)}MODE=D.some(x=>x.big)?'big':'all';draw(MODE);cnt();</script></body></html>"""

def step_cmp_page(S, R, keys=None, fname='수정비교.html'):
    """형순 님(12/11): 큰 수정은 수정 전·후 HTML 양쪽 비교 + CMS 문항 연결. 12/12: 문항마다 맞음/틀림 판정 → 큰수정확인_*.json"""
    order = {'정답 바뀜': 0, '문제 내용': 1, '풀이 내용': 2, '': 3}; rows = []
    for k, it in S['items'].items():
        if keys is not None and k not in keys: continue
        if it['단계'] != '확정' or it.get('결과') != '수정' or k not in R: continue
        r = R[k]; after, _ = apply(r['raw'], it.get('edits') or []); fl = []
        for fld in r['raw']:
            if after.get(fld) == r['raw'][fld]: continue
            eds = [e for e in it.get('edits') or [] if e['field'] == fld]
            fl.append({'name': fld, 'before': r['raw'][fld], 'after': after[fld], 'eds': [{'find': e['find'], 'replace': e['replace']} for e in eds],
                       'finds': [e['find'] for e in eds], 'reps': [e['replace'] for e in eds]})
        why = ' / '.join(f"[{x.get('위치', '')}] {x.get('내용', '')} — {x.get('근거', '')}" for x in (it.get('채택원본') or []))[:400]
        if fl: rows.append({'itemId': r['itemId'], 'sname': r['sname'], 'no': r['no'], 'big': it.get('큰수정', ''), 'note': it.get('누가', ''), 'why': why,
                            'url': CMS_ITEM + str(r['itemId']), 'fields': fl, '_o': (order.get(it.get('큰수정', ''), 3), r['sname'], int(re.sub(r'\D', '', str(r['no'])) or 0))})
    rows.sort(key=lambda x: x.pop('_o'))
    data = json.dumps(rows, ensure_ascii=False).replace('</', '<\\/')
    data = re.sub(r'src=(\\?)"/item/', r'src=\1"https://items.dongahub.com/itembank/item/', data)  # 12/14: 파일로 열어도 그림 보이게
    open(os.path.join(HERE, fname), 'w', encoding='utf-8').write(CMP_PAGE.replace('__DATA__', data))
    return sum(1 for x in rows if x['big']), len(rows)

def step_big_in(S, recs):
    """형순 님 큰 수정 판정(큰수정확인_*.json, 루프 폴더나 다운로드) → it['큰확인'] = ok/bad"""
    byid = {r['itemId']: r['key'] for r in recs}; n = {}
    dl = os.path.join(os.path.expanduser('~'), 'Downloads')
    for f in sorted(set(glob.glob(os.path.join(HERE, '큰수정확인*.json')) + glob.glob(os.path.join(dl, '큰수정확인*.json'))), key=os.path.getmtime):
        j = load(f) or {}
        if j.get('kind') != 'bigCheck': continue
        for iid, v in (j.get('d') or {}).items():
            k = byid.get(str(iid)); it = S['items'].get(k) if k else None
            if not it or v.get('v') not in ('ok', 'bad', 'drop'): continue
            if it.get('큰확인') != v['v']: n[v['v']] = n.get(v['v'], 0) + 1
            it['큰확인'] = v['v']; it['큰확인메모'] = v.get('memo', '')
    if n: logline(S, '큰 수정 판정 읽음: ' + ', '.join(f'{k} {v}' for k, v in n.items()))

def cmd_표본(a):
    """12/12 형순 님: 이미 넣은 큰 수정 중 50개 표본 → 수정비교_표본50.html (반영됨.txt 있으면 그 문항 중에서)"""
    import random
    S = st_load(); recs = records(); R = {r['key']: r for r in recs}
    done = set(open(os.path.join(HERE, '반영됨.txt'), encoding='utf-8').read().split()) if os.path.exists(os.path.join(HERE, '반영됨.txt')) else None
    pool = [k for k, it in S['items'].items() if it.get('단계') == '확정' and it.get('결과') == '수정' and it.get('큰수정') and k in R and (done is None or R[k]['itemId'] in done)]
    rnd = random.Random(1212); by = {}
    for k in pool: by.setdefault(S['items'][k]['큰수정'], []).append(k)
    n = min(a.표본수, len(pool)); pick = []
    for t, ks in by.items():
        m = max(1, round(n * len(ks) / len(pool))); rnd.shuffle(ks); pick += ks[:m]
    pick = set(pick[:n] if len(pick) > n else pick)
    nb, na = step_cmp_page(S, R, keys=pick, fname=f'수정비교_표본{n}.html')
    print(f'수정비교_표본{n}.html: {na}문항 (' + ', '.join(f'{t} {sum(1 for k in pick if S["items"][k]["큰수정"] == t)}' for t in by) + ')')

def step_output(S, recs):
    R = {r['key']: r for r in recs}; out = []
    for k, it in S['items'].items():
        hst = (it.get('HML') or {}).get('st')
        if it['단계'] != '확정' or k not in R: continue
        if it.get('결과') != '수정' and not (it.get('결과') == 'HML 확인' and hst == '확정'): continue
        r = R[k]
        if it.get('edits'): it['edits'] = [fix_math_edit(r['raw'].get(e.get('field'), '') if isinstance(r['raw'].get(e.get('field')), str) else '', e) for e in it['edits']]
        after, bad = apply(r['raw'], it.get('edits') or [])
        hm = [dict({e['kind']: e['find']}, slot=e['slot'], to=e['to'], nth=e['nth'], why=e['why']) for e in ((it.get('HML') or {}).get('edits') or [])] if (it.get('HML') or {}).get('st') == '확정' else []
        gw = gate(r, after, it.get('edits') or [], hm)
        # 12/12 검토 반영: 원본 오류인데 HML 수정이 확정(또는 불필요)이 아니면 HTML만 먼저 넣지 않음
        if it.get('원본오류') and hst not in ('확정', '불필요'): gw = gw + [f'HML 수정 {hst or "대기"}(HTML만 반영 안 함)']
        # 12/12 형순 님: 큰 수정은 형순 님이 수정비교.html에서 ✓ 한 것만 반영
        wait_big = bool(it.get('큰수정')) and it.get('큰확인') != 'ok'
        if it.get('큰확인') == 'bad': gw = gw + ['형순 님 판정: 틀림']
        if it.get('큰확인') == 'drop': gw = gw + ['형순 님 판정: 폐기(문항 미사용 대상, 수정 안 넣음)']
        rv = reverts(r['itemId'], it.get('edits') or [])
        if rv: gw = gw + [f'예전(11월) 사람 승인 HTML 수정을 되돌림({", ".join(sorted(set(rv)))}) → HTML 그대로 두고 HML을 HTML에 맞출 것']
        out.append({'gate': gw,'itemId': r['itemId'], 'sid': r['sid'], 'sname': r['sname'], 'no': r['no'], 'state': ('AI 확인 필요' if bad else ('검사 걸림' if gw else ('승인 대기' if wait_big else '준비'))),
                    'edits': [dict(e, src=e.get('src', 'AI')) for e in it.get('edits') or []], 'before': r['raw'], 'after': after, 'bad': bad,
                    'issues': [], 'hml': [], 'orig': False, 'note': (it.get('큰수정') + ' · ' if it.get('큰수정') else '') + it.get('누가', ''),
                    'big': it.get('큰수정', ''), 'answer_changed': it.get('큰수정') == '정답 바뀜',
                    'hml': [dict({e['kind']: e['find']}, slot=e['slot'], to=e['to'], nth=e['nth'], why=e['why']) for e in ((it.get('HML') or {}).get('edits') or [])] if (it.get('HML') or {}).get('st') == '확정' else [],
                    'hml_state': (it.get('HML') or {}).get('st', '대기' if hml_target(it) else ''),
                    'capQ': os.path.relpath(r['captures'].get('Q', ''), os.path.dirname(HERE)) if r['captures'].get('Q') else '',
                    'capA': os.path.relpath(r['captures'].get('A', ''), os.path.dirname(HERE)) if r['captures'].get('A') else ''})
    save(os.path.join(HERE, '수정본_루프.json'), {'made': now(), 'from': 'loop', 'items': out})
    cnt = {}
    for it in S['items'].values():
        key = it['단계'] + ('·' + it['결과'] if it.get('결과') else '')
        cnt[key] = cnt.get(key, 0) + 1
    ans = load(ANS, {})
    lines = [f'루프 요약 ({now()})', f'문항 {len(S["items"])}', *[f'  {k}: {v}' for k, v in sorted(cnt.items())],
             f'CMS에 넣을 수정본(수정본_루프.json): {len(out)}문항 (준비 {sum(1 for o in out if o["state"] == "준비")} · 반영 전 검사 걸림 {sum(1 for o in out if o["state"] == "검사 걸림")})', f'정답셋(사람 결정 누적): {len(ans)}문항']
    for o in out:
        if o['state'] == '검사 걸림': lines.append(f'  [검사 걸림] {o["sname"]} {o["no"]}번 ({o["itemId"]}): ' + '; '.join(o['gate'][:3]))
    bigs = [(R[k], it['큰수정']) for k, it in S['items'].items() if it.get('큰수정') and k in R]
    if bigs:
        lines.append(f'큰 수정(정답 바뀜·문제/풀이 내용) {len(bigs)}문항 — 반영 전 보기 권함:')
        order = {'정답 바뀜': 0, '문제 내용': 1, '풀이 내용': 2}
        for r, b in sorted(bigs, key=lambda x: order[x[1]]): lines.append(f'  [{b}] {r["sname"]} {r["no"]}번 ({r["itemId"]})')
    hc = {}
    for it in S['items'].values():
        if it.get('HML'): hc[it['HML']['st']] = hc.get(it['HML']['st'], 0) + 1
    if hc: lines.append('HML(한글 편집기) 수정: ' + ', '.join(f'{k} {v}' for k, v in hc.items()) + ' (확정은 수정본_루프.json hml, 직접은 루프_결과.csv)')
    nb, na = step_cmp_page(S, R)
    if na: lines.append(f'수정 비교 화면: 수정비교.html (큰 수정 {nb} · 전체 {na}, 제목 누르면 CMS 문항)')
    hp = os.path.join(HERE, '사람고르기.html')
    if os.path.exists(hp): lines.append('사람이 볼 것: 사람고르기.html')
    open(os.path.join(HERE, '루프_요약.txt'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    with open(os.path.join(HERE, '루프_결과.csv'), 'w', encoding='utf-8-sig', newline='') as fp:
        w = csv.writer(fp); w.writerow(['시험지', '번호', '문항ID', '단계', '결과', '누가', '이유', '고칠 곳 수', '원본 오류(HML도 확인)', '큰 수정', 'HML 수정'])
        for k, it in S['items'].items():
            r = R.get(k) or {}
            w.writerow([r.get('sname'), r.get('no'), r.get('itemId'), it['단계'], it.get('결과', ''), it.get('누가', ''), it.get('이유', ''), len(it.get('edits') or []), ', '.join(it.get('원본오류') or []), it.get('큰수정', ''), ((it.get('HML') or {}).get('st', '') + ' ' + (it.get('HML') or {}).get('why', '')).strip()])
    print('\n'.join(lines))

# ───────── 명령 ─────────
def cmd_돌리기(a):
    os.makedirs(WORK, exist_ok=True)
    S = st_load(); recs = records()
    if not recs: sys.exit('자료 폴더(루프\\자료)에 받은 시험지가 없습니다.')
    for r in recs:
        if r['key'] not in S['items']: S['items'][r['key']] = {'단계': '대기'}
    logline(S, f'문항 {len(recs)}개 (규칙힌트 있는 문항 {sum(1 for r in recs if r["규칙힌트"])}, 캡처 볼 문항 {sum(1 for r in recs if r["캡처필요"])})')
    step_human_in(S, recs); step_old_same(S, recs); step_big(S, recs); step_big_in(S, recs); st_save(S)
    # 1라운드: A 먼저 전부 → 고칠 것 있는 문항·표본만 B
    made = make_bundles(S, recs, 1, a.크기)
    if made: logline(S, f'1라운드 묶음 {made}개 새로 만듦')
    if bundles(1) and any(v['단계'] == '대기' for v in S['items'].values()): run_codex(a, 1, ('A',))
    step_compare(S, recs, 1); step_a_only(S, recs); step_claude_capfix(S, recs); step_rule_fix(S, recs); st_save(S)
    made = make_bundles(S, recs, 'v', a.크기)
    if made: logline(S, f'B 검증 묶음 {made}개 새로 만듦')
    if bundles('v') and any(v['단계'] == '검증' for v in S['items'].values()): run_codex(a, 'v', ('B',))
    step_verify(S, recs); st_save(S)
    made = make_bundles(S, recs, 2, a.크기)
    if made: logline(S, f'2라운드 묶음 {made}개 새로 만듦')
    if bundles(2) and any(v['단계'] == '2라운드' for v in S['items'].values()): run_codex(a, 2)
    step_compare(S, recs, 2); st_save(S)
    if a.claude > 0:
        made = make_bundles(S, recs, 'c', a.크기)
        if made: logline(S, f'심판 묶음 {made}개 새로 만듦')
        if bundles('c') and any(c_target(v) for v in S['items'].values()): run_codex(a, 'c', ('A',))
        step_judge3(S, recs); st_save(S)
    if a.심판모델:
        made = make_bundles(S, recs, 'd', a.크기)
        if made: logline(S, f'센 모델 심판 묶음 {made}개 새로 만듦')
        if bundles('d') and any(d_target(v) for v in S['items'].values()): run_codex(a, 'd', ('A',))
        step_judge3(S, recs, 'd'); st_save(S)
    made = make_bundles(S, recs, 'h', a.크기)
    if made: logline(S, f'HML 묶음 {made}개 새로 만듦')
    if any(hml_target(v) for v in S['items'].values()) and bundles('h'): run_codex(a, 'h')
    step_hml_compare(S, recs); st_save(S)
    if a.심판모델:
        made = make_bundles(S, recs, 'hj', a.크기)
        if made: logline(S, f'HML 심판 묶음 {made}개 새로 만듦')
        if any(hj_target(v) for v in S['items'].values()) and bundles('hj'): run_codex(a, 'hj', ('A',))
        step_hml_judge(S, recs); st_save(S)
    n = step_human_page(S, recs)
    if n: logline(S, f'사람고르기.html: {n}문항')
    step_output(S, recs); st_save(S)

def cmd_상태(a):
    S = st_load(); cnt = {}
    for it in S['items'].values(): cnt[it['단계']] = cnt.get(it['단계'], 0) + 1
    print(cnt)
    for b, keys in {**bundles(1), **bundles('v'), **bundles(2), **bundles('c'), **bundles('d'), **bundles('h')}.items():
        rnd = b[1]
        print(b, 'A 남음', remaining(b, keys, f'A{rnd}'), 'B 남음', remaining(b, keys, f'B{rnd}'))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('명령', choices=['돌리기', '상태', '표본', '그림받기'])
    ap.add_argument('--자료', default='', help='자료 폴더를 다른 곳으로(예 ..\\루프\\자료)')
    ap.add_argument('--표본수', type=int, default=50)
    ap.add_argument('--B', default='', help='계정 B의 CODEX_HOME(예: D:\\codex_B)')
    ap.add_argument('--창', type=int, default=3, help='계정당 동시 실행 수')
    ap.add_argument('--크기', type=int, default=30, help='묶음당 문항 수')
    ap.add_argument('--모델', default='gpt-6.1-terra')
    ap.add_argument('--강도', default='high')
    ap.add_argument('--먼저', default='B', choices=['A', 'B', '둘'], help='먼저 전부 보는 계정(기본 B 계정, 둘=1라운드·검증을 두 계정이 나눠 돎)')
    ap.add_argument('--한도대기', type=int, default=60)
    ap.add_argument('--claude', type=int, default=0, help='1라운드·검증에 Claude(claude -p)도 이만큼 동시에 돌림')
    ap.add_argument('--claude모델', default='claude-opus-5-5')
    ap.add_argument('--심판모델', default='', help='사람에 남은 문항을 한 번 더 볼 Codex 모델(예 gpt-6.3-astra)')
    ap.add_argument('--심판강도', default='max')
    ap.add_argument('--codex', default='', help='codex 실행 파일(시험용)')
    a = ap.parse_args()
    {'돌리기': cmd_돌리기, '상태': cmd_상태, '표본': cmd_표본, '그림받기': cmd_그림받기}[a.명령](a)

if __name__ == '__main__': main()
