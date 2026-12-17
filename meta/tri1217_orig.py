# -*- coding: utf-8 -*-
"""12/17 형순 님: 삼각비 부분만 개발팀 원본(11/24) 6개 파일에 반영. HML_DOWNLOAD에서 실행.
python tri1217_orig.py tri1217.json
대상 = 삼각비 검사 묶음(메타검사_작업\\삼각비) 문항 전체. 최종 = tri1217.json 결정, 없으면 그때 '지금' 값.
성취기준 = 단원 규칙(3005-01~03 → 9수03-16, 3005-04 → 9수03-17). 원본과 다른 칸만 반영."""
import os, sys, json, glob, datetime, collections
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
import openpyxl
import 메타검사 as MK
dec = json.load(open(sys.argv[1], encoding='utf-8'))
now = {}
for f in sorted(glob.glob(os.path.join(MK.W8, '묶음_*.json'))):
    for it in (MK.load(f) or {}).get('items') or []: now[str(it['문항ID'])] = it['지금']
print('삼각비 문항', len(now), '· 결정', len(dec), '· 결정 중 묶음에 없는 문항', [i for i in dec if i not in now])
M = MK.META()
tmp = os.path.join(MK.ROOT, '_삼각비반영_임시.xlsx')
wb = openpyxl.Workbook(); ws = wb.active
ws.append(['반영', '시험지', '번호', '문항ID', '항목', '원래', '새 값'])
cnt = collections.Counter(); rows = []
for i in sorted(set(now) | set(dec)):
    v = dec.get(i) or {'단원': now[i]['단원'], '유형': now[i]['유형']}
    v = {'단원': v['단원'], '유형': v['유형'], '성취기준': '9수03-17' if v['단원'].endswith('3005040000') else '9수03-16'}
    o = MK.cur_from(M, i)
    for k in ('단원', '유형', '성취기준'):
        if v[k] and v[k] != o[k]:
            ws.append(['O', '', '', int(i), k, o[k], v[k]]); cnt[k] += 1; rows.append([i, k, o[k], v[k], '결정' if i in dec else '지금'])
wb.save(tmp)
print('원본과 다른 칸:', dict(cnt))
MK.REVIEW = tmp
MK.cmd_반영(None)
outs = sorted(glob.glob(os.path.join(MK.ROOT, '메타정보_수정본_*')), key=os.path.getmtime)
new = outs[-1]; dst = new.replace('메타정보_수정본_', '메타정보_삼각비반영_')
os.rename(new, dst); os.remove(tmp)
with open(os.path.join(dst, '_삼각비_바꾼칸목록.csv'), 'w', encoding='utf-8-sig') as fh:
    fh.write('문항ID,항목,원본,새 값,근거\n'); fh.writelines(','.join(r) + '\n' for r in rows)
print('→', dst)
