// 루프 자료 받기 (CMS 탭에서 실행, Claude가 브라우저로 돌림). 사람 클릭 없음.
// 브라우저에 저장된 HML_DOWNLOAD 폴더 권한(IndexedDB hmlAi3/kv/root)을 써서 HML_DOWNLOAD\루프\자료\{시험지ID}_{이름}\ 에 저장:
//   items.json(HTML, 문항마다 captureN), source.hml(시험지 원고), hml\{ID}_Q|A.hml(문항별 최신), captures\{ID}_Q|A.png(최신), OMR_정답.csv, 받기기록.json
// 최신 버전은 문항 상세 페이지의 이미지 주소에서 Q·A 따로 읽음(고친 쪽만 새 번호). 그래도 없으면(403) 처음 버전(1).
// 사용: await window.__loopGet([102535,104058], 4)  → 진행은 window.__loopGetState
window.__loopGet = async function (ids, conc, doneFlag, baseDir, only) {
  const ONLY = only ? new Set([].concat(only).map(String)) : null;
  conc = conc || 4;
  const L = window.__loopGetState = { log: [], state: 'start', exams: [] };
  const log = m => { L.log.push(m); L.last = m; };
  try {
    const db = await new Promise((res, rej) => { const r = indexedDB.open('hmlAi3'); r.onsuccess = () => res(r.result); r.onerror = rej; });
    const root = await new Promise(r => { const q = db.transaction('kv').objectStore('kv').get('root'); q.onsuccess = () => r(q.result); });
    if (!root || (await root.queryPermission({ mode: 'readwrite' })) !== 'granted') throw new Error('HML_DOWNLOAD 폴더 권한 없음(옆 칸에서 폴더를 한 번 골라야 함)');
    const loopDir = await (await root.getDirectoryHandle(baseDir || '루프', { create: true })).getDirectoryHandle('자료', { create: true });
    const safe = s => String(s || '').replace(/[\\/:*"<>|?]/g, '_').trim();
    const csvEsc = v => '"' + String(v ?? '').replace(/"/g, '""') + '"';
    async function wf(dir, name, data) { for (let t = 0; ; t++) { try { const fh = await dir.getFileHandle(name, { create: true }); const w = await fh.createWritable(); await w.write(data); await w.close(); return; } catch (e) { if (t >= 2) throw e; await new Promise(r => setTimeout(r, 1500)); } } }
    const base = (id, N) => 'https://items.dongahub.com/itembank/item/' + id.slice(0, 3) + '/' + id + '/' + N + '/';
    async function grab(id, N, sub, file) { // 최신 버전 N, 없으면 처음 버전 1
      for (const n of [...new Set([String(N), '1'])]) {
        try { const r = await fetch(base(id, n) + sub + '/' + file, { credentials: 'omit' }); if (r.ok) return { blob: await r.blob(), n }; } catch (e) { }
      }
      return null;
    }
    const have = {}; for await (const [n, h] of loopDir.entries()) if (h.kind === 'directory') { try { await h.getFileHandle('받기기록.json'); have[n.split('_')[0]] = 1; } catch (e) { } }
    for (const id of ids) { if (have[String(id)]) { log('이미 받음 ' + id); continue; } try {
      log('fetch ' + id);
      const html = await (await fetch('/item/hml/detail.donga?examDocumentId=' + id)).text();
      const d = new DOMParser().parseFromString(html, 'text/html');
      const name = ((d.body.textContent.match(/([^\s/\\]+)\.hml/) || [])[1] || '').trim();
      const folder = safe(id + '_' + name); const dir = await loopDir.getDirectoryHandle(folder, { create: true });
      const cap = await dir.getDirectoryHandle('captures', { create: true }); const hd = await dir.getDirectoryHandle('hml', { create: true });
      const btn = d.querySelector('[data-download-url]');
      if (btn && !ONLY) { const r = await fetch('/file/download.donga?' + new URLSearchParams({ url: btn.dataset.downloadUrl })); await wf(dir, 'source.hml', await r.blob()); }
      const cards = [...d.querySelectorAll('.card')].map(c => { const h = c.querySelector(':scope > .card-header'); const m = h && h.textContent.match(/#([\d-]+)\s*문항ID\s*(\d+)/); const q = c.querySelector(':scope > .card-body .qv-item script'); return m && q ? { no: m[1], itemId: m[2], data: JSON.parse(q.textContent) } : null; }).filter(Boolean).filter(c => !ONLY || ONLY.has(String(c.itemId)));
      const passages = [...d.querySelectorAll('.qv-passage script')].map((sc, i) => ({ no: '지문' + (i + 1), data: JSON.parse(sc.textContent) }));
      const ex = { id, name, folder, n: cards.length, done: 0, capOk: 0, hmlOk: 0, fail: [], older: [], newN: 0, noN: 0 }; L.exams.push(ex); log(folder + ' 문항 ' + cards.length);
      let i = 0;
      async function worker() {
        while (i < cards.length) {
          const c = cards[i++];
          // 문항 상세 페이지에 문제(Q)·해답(A) 캡처 주소가 따로 있고, 버전 번호도 따로다(고친 쪽만 새 번호)
          const NN = { Q: '', A: '' };
          try { const t = await (await fetch('/item/all/detail.donga?itemId=' + c.itemId)).text();
            for (const k of ['Q', 'A']) { const m = t.match(new RegExp('/' + c.itemId + '/(\\d+)/image/' + c.itemId + '_' + k + '\\.png')); if (m) NN[k] = m[1]; } } catch (e) { }
          if (!NN.Q) ex.noN++;
          c.captureN = NN.Q || '1'; c.captureNA = NN.A || NN.Q || '1'; if (c.captureN !== '1' || c.captureNA !== '1') ex.newN++;
          for (const k of ['Q', 'A']) {
            const N = k === 'Q' ? c.captureN : c.captureNA;
            const p = await grab(c.itemId, N, 'image', c.itemId + '_' + k + '.png');
            if (p) { await wf(cap, c.itemId + '_' + k + '.png', p.blob); ex.capOk++; if (String(p.n) !== N) ex.older.push(c.itemId + '_' + k + '.png@' + p.n); } else ex.fail.push(c.itemId + '_' + k + '.png');
            const h = await grab(c.itemId, N, 'hml', c.itemId + '_' + k + '.hml');
            if (h) { await wf(hd, c.itemId + '_' + k + '.hml', h.blob); ex.hmlOk++; if (String(h.n) !== N) ex.older.push(c.itemId + '_' + k + '.hml@' + h.n); } else ex.fail.push(c.itemId + '_' + k + '.hml');
          }
          ex.done++;
        }
      }
      await Promise.all(Array.from({ length: conc }, worker));
      const rows = [['번호', '문항ID', 'OMR 방식', 'OMR 값', '정답(answerText)', '캡처 버전(Q)', '캡처 버전(A)'].map(csvEsc).join(',')];
      for (const c of cards) { const g = c.data.grading || {}; rows.push([c.no, c.itemId, g.mode, (g.choices ? g.choices.join('|') : g.value), (c.data.content || {}).answerText, c.captureN, c.captureNA].map(csvEsc).join(',')); }
      await wf(dir, 'items.json', JSON.stringify({ examDocumentId: String(id), name, downloadedAt: new Date().toISOString(), items: cards, passages }, null, 1));
      await wf(dir, 'OMR_정답.csv', '﻿' + rows.join('\r\n'));
      await wf(dir, '받기기록.json', JSON.stringify({ at: new Date().toISOString(), n: ex.n, capOk: ex.capOk, hmlOk: ex.hmlOk, newN: ex.newN, noN: ex.noN, older: ex.older, fail: ex.fail }, null, 1));
      log(folder + ' 완료');
    } catch (e) { L.exams.push({ id, err: String(e) }); log('실패 ' + id + ' ' + e); } }
    if (doneFlag) await wf(loopDir, '받기완료.txt', new Date().toISOString() + ' ' + L.exams.length + '개');
    L.state = 'done';
  } catch (e) { L.state = 'error'; L.err = String(e && e.stack || e); }
};
