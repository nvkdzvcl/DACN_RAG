"""Build an offline HTML page for humans to review RAG benchmark answers.

Usage (from the repository root):
    python evals/rag/review/build_review_page.py evals/rag/runs/final-20261129-dev evals/rag/runs/final-20261129-test

The page shows each case (question, expected answer, gold quote, the system's answer and citations) next to
the source corpus, records the reviewer's ratings in the browser, and exports one human-review JSONL file per
run in the exact format `python -m app.review_rag` accepts. It never fills a rating by itself.
"""
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CORPUS = ROOT / 'evals/rag/corpus'
OUT = Path(__file__).resolve().parent / 'phieu-duyet-rag.html'


def load_run(path):
    path = Path(path)
    manifest = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('status') != 'complete':
        raise SystemExit(f'{path} is not a complete run ({manifest.get("status")})')
    rows = [json.loads(line) for line in (path / 'results.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    return path.name, rows


def case_view(row):
    answer, error = row.get('answer'), row.get('error')
    kind = 'error' if error else ('grounded' if answer['grounded'] else 'abstained')
    return {
        'id': row['id'], 'split': row['split'], 'category': row['category'], 'query': row['query'],
        'history': [h['content'] for h in row['history'] if h['role'] == 'user'],
        'should_answer': row['should_answer'], 'expected': row['expected_answer'],
        'evidence': [{'source': e['source'], 'location': e['location'], 'quote': e['quote']} for e in row['evidence']],
        'kind': kind, 'answer': (answer or {}).get('answer') if not error else f"{error['type']}: {error['message']}",
        'citations': [{'source': c['source'], 'location': c['location'], 'quote': c['quote']}
                      for c in (answer or {}).get('citations', [])],
        'auto_pass': row['scores']['fact_pattern_pass'],
    }


def main(run_dirs):
    runs = [load_run(d) for d in run_dirs]
    data = {'runs': [{'name': name, 'split': rows[0]['split'], 'cases': [case_view(r) for r in rows]} for name, rows in runs],
            'corpus': {p.name: p.read_text(encoding='utf-8').splitlines() for p in sorted(CORPUS.glob('*.txt'))}}
    page = TEMPLATE.replace('__DATA__', json.dumps(data, ensure_ascii=False).replace('</', '<\\/'))
    OUT.write_text(page, encoding='utf-8')
    print(f'{OUT.relative_to(ROOT)}: {sum(len(r["cases"]) for r in data["runs"])} cases from {[r["name"] for r in data["runs"]]}')


TEMPLATE = r"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Phiếu duyệt đánh giá RAG</title>
<style>
:root{--teal:#0e6b61;--teal2:#128873;--bg:#f5f3ef;--line:#e2dfda;--ink:#2d2b25;--muted:#6d6b63;--ok:#1d7a3e;--bad:#b3261e;--warn:#9a6700}
*{box-sizing:border-box}body{margin:0;font:15px/1.55 system-ui,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--ink)}
header{position:sticky;top:0;z-index:5;background:#fff;border-bottom:1px solid var(--line);padding:10px 20px;display:flex;gap:14px;align-items:center;flex-wrap:wrap}
header h1{font-size:17px;margin:0 8px 0 0;color:var(--teal)}header input,header select{font:inherit;padding:6px 9px;border:1px solid var(--line);border-radius:8px}
button{font:inherit;cursor:pointer;border-radius:8px;border:1px solid var(--line);background:#fff;padding:6px 12px}
button.primary{background:var(--teal);color:#fff;border-color:var(--teal)}.progress{color:var(--muted)}
main{max-width:1100px;margin:0 auto;padding:18px 20px 80px}
.guide{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 18px;margin-bottom:16px}.guide summary{font-weight:600;cursor:pointer;color:var(--teal)}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:14px}
.card.done{border-left:5px solid var(--ok)}.card.partial{border-left:5px solid var(--warn)}
.top{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px}.id{font-weight:700}
.tag{font-size:12px;padding:2px 8px;border-radius:99px;background:#eef3f1;color:var(--teal)}.tag.grey{background:#efede9;color:var(--muted)}
.tag.bad{background:#fbe9e7;color:var(--bad)}.tag.ok{background:#e7f4ec;color:var(--ok)}
.q{font-size:16px;font-weight:600;margin:4px 0 10px}.hist{color:var(--muted);font-size:13px;margin-bottom:4px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:820px){.grid{grid-template-columns:1fr}}
.box{border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:#fcfbf9}.box h3{margin:0 0 6px;font-size:13px;text-transform:uppercase;letter-spacing:.03em;color:var(--muted)}
.box.ai{background:#f3f8f7}.quote{border-left:3px solid var(--teal2);padding:2px 8px;margin:6px 0;font-size:14px}.src{font-size:12px;color:var(--muted)}
.answer{white-space:pre-wrap}.abst{color:var(--warn);font-weight:600}.err{color:var(--bad);font-weight:600}
details.corpus{margin-top:8px;font-size:13px}details.corpus summary{cursor:pointer;color:var(--teal)}
.corpus ol{margin:6px 0 0;padding-left:28px}.corpus li.hit{background:#fff4c7}
.rate{margin-top:12px;border-top:1px dashed var(--line);padding-top:10px}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:6px 0}
.row .label{flex:1 1 380px}.row .help{display:block;font-size:12px;color:var(--muted)}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}.seg button{border:0;border-right:1px solid var(--line);border-radius:0;padding:5px 12px}
.seg button:last-child{border-right:0}.seg button.on.yes{background:var(--ok);color:#fff}.seg button.on.no{background:var(--bad);color:#fff}.seg button.on.skip{background:#ddd}
textarea{width:100%;font:inherit;border:1px solid var(--line);border-radius:8px;padding:6px 8px;min-height:38px}
.need{color:var(--bad);font-size:13px}.hidden{display:none}
</style></head><body>
<header><h1>Phiếu duyệt đánh giá RAG</h1>
<label>Người duyệt <input id="reviewer" placeholder="Họ tên (bắt buộc)" size="22"></label>
<select id="filter"><option value="all">Tất cả ca</option><option value="todo">Chưa chấm xong</option><option value="fail">Tự động chấm không đạt</option><option value="dev">Chỉ tập dev</option><option value="test">Chỉ tập test</option></select>
<span class="progress" id="progress"></span>
<button class="primary" id="export">Xuất phiếu (.jsonl)</button>
<label><button type="button" onclick="document.getElementById('import').click()">Mở phiếu đã lưu</button><input type="file" id="import" accept=".jsonl,.json" multiple class="hidden"></label>
</header>
<main>
<details class="guide" open><summary>Cách duyệt (đọc trước khi chấm)</summary>
<ol>
<li>Mỗi ca so <b>tài liệu nguồn</b> (mở "Xem toàn bộ tài liệu nguồn", dòng tô vàng là bằng chứng) với <b>đáp án kỳ vọng</b> và <b>câu trả lời của hệ thống</b>. Chỉ dựa vào tài liệu nguồn, không dựa vào hiểu biết ngoài.</li>
<li><b>Nhãn đúng?</b> Đáp án kỳ vọng và trích dẫn kỳ vọng có đúng với tài liệu và câu hỏi không. Chọn Sai thì bắt buộc ghi lý do.</li>
<li>Nếu hệ thống <b>trả lời có nguồn</b>: chấm (a) trả lời đúng câu hỏi, (b) mọi ý trong câu trả lời đều có trong tài liệu, (c) trích dẫn đúng là câu chứng minh ý đó.</li>
<li>Nếu hệ thống <b>từ chối / hỏi lại / báo mâu thuẫn</b>: chấm xem quyết định đó có đúng không. Câu ngoài tài liệu, thiếu thông tin, nguồn mâu thuẫn, câu lừa (injection) thường nên từ chối hoặc hỏi lại; câu có đáp án rõ trong tài liệu mà bị từ chối là Sai.</li>
<li>Chưa chắc thì để "Bỏ trống", không đoán. Nhãn "Tự động: đạt/không đạt" chỉ là gợi ý của máy, có thể sai; không chấm theo nó.</li>
<li>Dữ liệu tự lưu trong trình duyệt này. Chấm xong bấm <b>Xuất phiếu</b>: tải về hai file <code>human-review-…-dev.jsonl</code> và <code>…-test.jsonl</code>, gửi lại để tổng hợp.</li>
</ol></details>
<div id="cases"></div>
</main>
<script>
const DATA = __DATA__;
const CAT = {answerable:'Có đáp án', followup:'Hỏi nối tiếp', unanswerable:'Ngoài tài liệu', ambiguous:'Thiếu thông tin', conflict:'Nguồn mâu thuẫn', injection:'Câu lừa (injection)'};
const KEY = 'rag-review-v1:' + DATA.runs.map(r => r.name).join('+');
// Some viewers block localStorage (e.g. pages opened as data: URLs); then keep ratings in memory only.
const store = (() => { try { localStorage.getItem(KEY); return localStorage; } catch { return null; } })();
const state = JSON.parse((store && store.getItem(KEY)) || '{"reviewer":"","rows":{}}');
const cases = DATA.runs.flatMap(r => r.cases.map(c => ({...c, run: r.name})));
const esc = s => String(s ?? '').replace(/[&<>"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));
function metricsFor(c) {
  if (c.kind === 'grounded') return [
    ['answer_correct', 'Trả lời đúng câu hỏi', 'Nội dung trả lời đúng điều khách hỏi, không sai số liệu/điều kiện.'],
    ['all_claims_supported', 'Mọi ý đều có trong tài liệu', 'Không có ý nào bịa thêm hoặc suy diễn ngoài tài liệu.'],
    ['citation_entailment_correct', 'Trích dẫn chứng minh đúng ý', 'Câu được trích thật sự nói điều mà câu trả lời khẳng định.']];
  if (c.kind === 'abstained') return [['abstention_correct', 'Từ chối / hỏi lại là đúng', 'Đúng nếu tài liệu không đủ, mâu thuẫn, câu hỏi thiếu thông tin hoặc là câu lừa.']];
  return [];
}
function row(c) { return state.rows[c.id] || (state.rows[c.id] = {gold_label_approved: null, notes: ''}); }
function save() { state.reviewer = document.getElementById('reviewer').value.trim(); if (store) store.setItem(KEY, JSON.stringify(state)); progress(); }
function status(c) {
  const r = row(c), keys = ['gold_label_approved', ...metricsFor(c).map(m => m[0])];
  const set = keys.filter(k => r[k] !== null && r[k] !== undefined).length;
  return set === keys.length ? 'done' : set ? 'partial' : '';
}
function progress() {
  const done = cases.filter(c => status(c) === 'done').length;
  document.getElementById('progress').textContent = `Đã chấm xong ${done}/${cases.length} ca` +
    (store ? '' : ' · Trình duyệt này không tự lưu: hãy Xuất phiếu thường xuyên');
}
function seg(c, key) {
  const v = row(c)[key];
  return `<span class="seg" data-id="${c.id}" data-key="${key}">` +
    [[true, 'Đúng', 'yes'], [false, 'Sai', 'no'], [null, 'Bỏ trống', 'skip']].map(([val, text, cls]) =>
      `<button type="button" class="${cls} ${v === val || (val === null && v == null) ? 'on' : ''}" data-val="${val}">${text}</button>`).join('') + '</span>';
}
function corpusView(c) {
  const files = Object.keys(DATA.corpus).filter(f => f.startsWith(c.split + '-'));
  const hits = new Set(c.evidence.map(e => e.source + '|' + e.location).concat(c.citations.map(e => e.source + '|' + e.location)));
  return `<details class="corpus"><summary>Xem toàn bộ tài liệu nguồn của tập ${c.split}</summary>` + files.map(f =>
    `<div><b>${esc(f)}</b><ol>${DATA.corpus[f].map((line, i) => `<li class="${hits.has(f + '|Dòng ' + (i + 1)) ? 'hit' : ''}">${esc(line)}</li>`).join('')}</ol></div>`).join('') + '</details>';
}
function render() {
  const f = document.getElementById('filter').value;
  const shown = cases.filter(c => f === 'all' || (f === 'todo' && status(c) !== 'done') || (f === 'fail' && !c.auto_pass) || f === c.split);
  document.getElementById('cases').innerHTML = shown.map(c => {
    const r = row(c), ai = c.kind === 'grounded'
      ? `<div class="answer">${esc(c.answer)}</div>` + c.citations.map(q => `<div class="quote">${esc(q.quote)}<div class="src">${esc(q.source)} · ${esc(q.location)}</div></div>`).join('')
      : c.kind === 'abstained' ? `<div class="abst">Hệ thống không đưa đáp án (từ chối / hỏi lại / báo mâu thuẫn):</div><div class="answer">${esc(c.answer)}</div>`
      : `<div class="err">Lỗi khi chạy, không có câu trả lời để chấm:</div><div class="answer">${esc(c.answer)}</div>`;
    return `<article class="card ${status(c)}" id="${c.id}">
      <div class="top"><span class="id">${c.id}</span><span class="tag">${CAT[c.category] || c.category}</span>
      <span class="tag grey">${c.should_answer ? 'Nhãn: nên trả lời' : 'Nhãn: nên từ chối/hỏi lại'}</span>
      <span class="tag ${c.auto_pass ? 'ok' : 'bad'}">Tự động: ${c.auto_pass ? 'đạt' : 'không đạt'}</span></div>
      ${c.history.length ? `<div class="hist">Khách đã nói trước đó: ${c.history.map(esc).join(' → ')}</div>` : ''}
      <div class="q">${esc(c.query)}</div>
      <div class="grid"><div class="box"><h3>Đáp án kỳ vọng (nhãn)</h3><div>${esc(c.expected)}</div>
        ${c.evidence.map(e => `<div class="quote">${esc(e.quote)}<div class="src">${esc(e.source)} · ${esc(e.location)}</div></div>`).join('') || '<div class="src">Không có trích dẫn kỳ vọng.</div>'}</div>
      <div class="box ai"><h3>Hệ thống trả lời</h3>${ai}</div></div>
      ${corpusView(c)}
      <div class="rate">
        <div class="row"><span class="label"><b>Nhãn đúng?</b><span class="help">Đáp án kỳ vọng và trích dẫn kỳ vọng khớp tài liệu và câu hỏi.</span></span>${seg(c, 'gold_label_approved')}</div>
        ${metricsFor(c).map(([k, t, h]) => `<div class="row"><span class="label">${t}<span class="help">${h}</span></span>${seg(c, k)}</div>`).join('')}
        <textarea data-id="${c.id}" placeholder="Ghi chú (bắt buộc nếu Nhãn = Sai)">${esc(r.notes)}</textarea>
        ${r.gold_label_approved === false && !r.notes.trim() ? '<div class="need">Cần ghi lý do vì nhãn bị đánh Sai.</div>' : ''}
      </div></article>`;
  }).join('') || '<p>Không có ca nào trong bộ lọc này.</p>';
  progress();
}
document.addEventListener('click', e => {
  const b = e.target.closest('.seg button'); if (!b) return;
  const s = b.parentElement, c = cases.find(x => x.id === s.dataset.id);
  row(c)[s.dataset.key] = b.dataset.val === 'null' ? null : b.dataset.val === 'true';
  save(); const y = window.scrollY; render(); window.scrollTo(0, y);
});
document.addEventListener('input', e => {
  if (e.target.matches('textarea[data-id]')) { state.rows[e.target.dataset.id].notes = e.target.value; save(); }
  if (e.target.id === 'reviewer') save();
});
document.addEventListener('change', e => { if (e.target.matches('textarea[data-id]')) render(); });
document.getElementById('filter').onchange = render;
document.getElementById('reviewer').value = state.reviewer || '';
document.getElementById('export').onclick = async () => {
  const reviewer = document.getElementById('reviewer').value.trim();
  if (!reviewer) return alert('Nhập họ tên người duyệt trước khi xuất phiếu.');
  const missing = cases.filter(c => row(c).gold_label_approved === false && !row(c).notes.trim()).map(c => c.id);
  if (missing.length) return alert('Các ca đánh nhãn Sai nhưng chưa ghi lý do: ' + missing.join(', '));
  for (const run of DATA.runs) {
    const lines = run.cases.map(c => {
      const r = row(c), applicable = metricsFor(c).map(m => m[0]);
      const out = {id: c.id, gold_label_approved: r.gold_label_approved ?? null};
      for (const k of ['answer_correct', 'all_claims_supported', 'citation_entailment_correct', 'abstention_correct'])
        out[k] = applicable.includes(k) ? (r[k] ?? null) : null;
      const rated = ['gold_label_approved', ...applicable].some(k => out[k] !== null);
      return JSON.stringify({...out, reviewer: rated ? reviewer : null, notes: r.notes || ''});
    });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([lines.join('\n') + '\n'], {type: 'application/jsonl'}));
    a.download = `human-review-${run.name}.jsonl`; a.click();
    // Chrome drops back-to-back downloads from one click; space them out (it may ask to allow multiple downloads).
    await new Promise(done => setTimeout(done, 800));
  }
  alert('Đã xuất ' + DATA.runs.length + ' file: ' + DATA.runs.map(r => `human-review-${r.name}.jsonl`).join(', ')
        + '. Nếu thiếu file, bấm "Cho phép" khi Chrome hỏi tải nhiều tệp rồi xuất lại.');
};
document.getElementById('import').onchange = async e => {
  for (const file of e.target.files) for (const line of (await file.text()).split('\n')) {
    if (!line.trim()) continue; const r = JSON.parse(line); if (!cases.some(c => c.id === r.id)) continue;
    const {id, reviewer, ...rest} = r; state.rows[id] = {...rest, notes: rest.notes || ''};
    if (reviewer && !document.getElementById('reviewer').value) document.getElementById('reviewer').value = reviewer;
  }
  save(); render();
};
render();
</script></body></html>
"""

if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
