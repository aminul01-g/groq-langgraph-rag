"""Inline demo page served at GET / (no build step, no frontend framework)."""

from __future__ import annotations

# Kept as a single self-contained document so the Docker image stays one
# artifact. The page only talks to POST /ask on the same origin.
DEMO_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Grounded RAG — citation-verified answers</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 760px; padding: 0 1rem; line-height: 1.5; }
  h1 { font-size: 1.4rem; margin-bottom: .25rem; }
  .sub { opacity: .75; margin-top: 0; }
  form { display: flex; gap: .5rem; margin: 1rem 0; }
  input[type="text"] { flex: 1; padding: .6rem .8rem; font-size: 1rem; }
  button { padding: .6rem 1.1rem; font-size: 1rem; cursor: pointer; }
  .chips { display: flex; flex-wrap: wrap; gap: .4rem; margin-bottom: 1rem; }
  .chip { border: 1px solid currentColor; border-radius: 999px; padding: .15rem .7rem; font-size: .85rem; cursor: pointer; background: none; }
  .card { border: 1px solid #8884; border-radius: 10px; padding: 1rem; margin-top: 1rem; }
  .badge { font-size: .72rem; font-weight: 700; padding: .1rem .45rem; border-radius: 4px; }
  .ok { background: #1a7f3755; } .bad { background: #cf222e55; }
  .meta { font-size: .85rem; opacity: .75; }
  li { margin: .35rem 0; }
  .abstain { border-color: #cf222e88; }
</style>
</head>
<body>
<h1>Grounded RAG</h1>
<p class="sub">Citation-verified answers over a small document corpus. Every sentence is
checked against its cited passage mechanically; unsupported sentences are dropped,
and the system abstains rather than guessing. Generator: deterministic extractive
baseline. Corpus: a prose overview of the system and its measured results.</p>

<form id="ask-form">
  <input id="q" type="text" placeholder="Ask about the system…" autocomplete="off" required>
  <button type="submit">Ask</button>
</form>
<div class="chips">
  <button class="chip" data-q="What nDCG at 10 did dense retrieval achieve on BEIR SciFact?">SciFact nDCG?</button>
  <button class="chip" data-q="How are citations validated before an answer is shown?">Citation validation?</button>
  <button class="chip" data-q="What is the binding constraint on answer quality?">Binding constraint?</button>
  <button class="chip" data-q="What is the airspeed velocity of an unladen swallow?">Unanswerable test</button>
</div>
<div id="result"></div>

<script>
const form = document.getElementById('ask-form');
const input = document.getElementById('q');
const result = document.getElementById('result');
const API_BASE = window.API_BASE || '';
function esc(s){ return s.replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
async function ask(question){
  result.innerHTML = '<p class="meta">Asking…</p>';
  const res = await fetch(API_BASE + '/ask', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({question})});
  const data = await res.json();
  if (data.abstained){
    result.innerHTML = '<div class="card abstain"><strong>Abstained.</strong> ' +
      'The evidence does not support an answer, so none is given.</div>' +
      '<p class="meta">route=' + esc(data.route) + ' · model=' + esc(data.model) + '</p>';
    return;
  }
  const cites = data.citations.map(c =>
    '<li><span class="badge ' + (c.supported ? 'ok' : 'bad') + '">' +
    (c.supported ? 'supported' : 'UNSUPPORTED') + '</span> ' + esc(c.sentence) +
    ' <span class="meta">(' + esc(c.reason) + ')</span></li>').join('');
  const hits = data.hits.map(h =>
    '<li>' + esc(h.doc_id) + ' · score ' + h.score.toFixed(3) + ' · rank ' + h.rank + '</li>').join('');
  result.innerHTML = '<div class="card"><p>' + esc(data.answer) + '</p>' +
    '<ul>' + cites + '</ul><p class="meta">Retrieved passages:</p><ul>' + hits + '</ul>' +
    '<p class="meta">route=' + esc(data.route) + ' · model=' + esc(data.model) + '</p></div>';
}
form.addEventListener('submit', e => { e.preventDefault(); ask(input.value); });
document.querySelectorAll('.chip').forEach(ch => ch.addEventListener('click', () => {
  input.value = ch.dataset.q; ask(ch.dataset.q);
}));
</script>
</body>
</html>
"""
