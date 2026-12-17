# -*- coding: utf-8 -*-
"""12/17 삼각비 최종(형순 님 규칙) → 메타_사람정답.json에 넣기. HML_DOWNLOAD에서 실행.
python tri1217_apply.py tri1217.json"""
import json, sys, shutil, datetime, os
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
src = sys.argv[1]
dec = json.load(open(src, encoding='utf-8'))
P = '메타_사람정답.json'
stamp = datetime.datetime.now().strftime('%m%d_%H%M')
shutil.copy(P, P.replace('.json', f'_백업_{stamp}.json'))
ppl = json.load(open(P, encoding='utf-8'))
n0 = len(ppl); ch = 0
for i, v in dec.items():
    if ppl.get(i) != v: ch += 1
    ppl[i] = v
json.dump(ppl, open(P, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(f'사람정답 {n0} → {len(ppl)}건 (삼각비 {len(dec)}건, 바뀐 것 {ch}) 백업 _백업_{stamp}')
# 성취기준맞추기.py: 삼각비_134건_표본.xlsx X 문항을 사람정답에서 빼는 규칙이 새 삼각비 결정을 지우지 않게
S = '성취기준맞추기.py'
t = open(S, encoding='utf-8').read()
a = "and str(r[4]) in people:"
b = "and str(r[4]) in people and not (people[str(r[4])] or {}).get('출처'):"
if a in t and b not in t:
    shutil.copy(S, S.replace('.py', f'_백업_{stamp}.py'))
    open(S, 'w', encoding='utf-8').write(t.replace(a, b)); print('성취기준맞추기.py: 출처 있는 사람정답은 표본 X로 안 지움')
