import { visits, doctor, usuals } from './store.js';
import { record, extension, prepare, play, quiet } from './audio.js';

const $ = s => document.querySelector(s), app = $('#app');
const h = (tag, props = {}, ...kids) => { // builds elements without innerHTML, so spoken or pasted text can never run as code
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k in el && k !== 'list') el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat(9).filter(k => k != null && k !== false));
  return el;
};
const show = (...kids) => { app.replaceChildren(...kids.flat().filter(Boolean)); };
let toastTimer;
const toast = t => { const el = $('#toast'); el.textContent = t; el.classList.add('show'); clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove('show'), 4500); };
const wait = ms => new Promise(r => setTimeout(r, ms));
const clock = s => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

async function api(path, body) {
  let r;
  try {
    r = await fetch('/api/' + path, body instanceof FormData ? { method: 'POST', body } : body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  } catch { throw new Error('No connection. Your work is saved on this device; try again.'); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'That did not work. Try again.');
  return data;
}

const LIMIT = 4_300_000, MAX_SECONDS = 15 * 60;
// The language is worked out from the script of what was heard, so nobody has to choose it.
const SCRIPTS = [['hi', 'Hindi', /[\u0900-\u097F]/g], ['te', 'Telugu', /[\u0C00-\u0C7F]/g], ['ta', 'Tamil', /[\u0B80-\u0BFF]/g], ['kn', 'Kannada', /[\u0C80-\u0CFF]/g], ['ml', 'Malayalam', /[\u0D00-\u0D7F]/g], ['bn', 'Bengali', /[\u0980-\u09FF]/g], ['gu', 'Gujarati', /[\u0A80-\u0AFF]/g], ['pa', 'Punjabi', /[\u0A00-\u0A7F]/g], ['or', 'Odia', /[\u0B00-\u0B7F]/g], ['en', 'English', /[A-Za-z]/g]];
const languages = lines => {
  const all = lines.map(l => l.text).join(' '), counts = SCRIPTS.map(([code, name, re]) => ({ code, name, n: (all.match(re) || []).length })), total = counts.reduce((a, c) => a + c.n, 0) || 1;
  return counts.filter(c => c.n / total > 0.05).sort((a, b) => b.n - a.n);
};
// Patient copy: the Indian language that was spoken, if we have checked phrases for it.
const slipLanguage = v => v.slip || languages(v.lines).find(l => ['hi', 'te'].includes(l.code))?.code || 'en';
const RX = ['start', 'continue', 'change'];
let health = { ai: false, speech: false }, drugs = [], samples = [], visit = null, rec = null, selected = null, full = false;

/* ---------- home ---------- */
async function home(message) {
  quiet(); rec?.cancel(); rec = null; visit = null; selected = null; full = false;
  const canTalk = health.speech && health.ai;
  const mic = h('button', { class: 'mic', disabled: !canTalk, onclick: startRecording }, 'Record');
  show(h('div', { class: 'home' },
    h('section', {},
      message && h('p', { class: 'notice bad', role: 'alert' }, message),
      !canTalk && h('p', { class: 'notice' }, health.ai ? 'Speech is not set up on this server yet. Paste a conversation or open a sample.' : 'This server has no AI keys yet, so new visits are off. The samples still work.'),
      h('h1', {}, 'Talk normally. Check one screen. Sign.'),
      h('p', { class: 'muted' }, 'Record the visit in any mix of Indian languages and English. The language is detected for you. You get a prescription, and every line shows the words it came from.'),
      h('div', { class: 'card recorder', id: 'recorder' }, mic,
        h('p', { class: 'muted small', style: 'margin-top:20px' }, 'Tell the patient you are recording. Use made-up patients only.'),
        h('div', { class: 'row' },
          h('button', { class: 'btn quiet', disabled: !canTalk, onclick: upload }, 'Upload audio'),
          h('button', { class: 'btn quiet', disabled: !health.ai, onclick: paste }, 'Paste text')))),
    h('section', { class: 'samples' }, h('h2', {}, 'No microphone? Open a sample visit'),
      samples.map(s => h('button', { class: 'sample', onclick: () => openSample(s.id) }, h('b', {}, s.title), h('span', { class: 'muted small' }, 'Shows: ' + s.shows))))));
}

const newVisit = extra => ({ id: crypto.randomUUID(), created: Date.now(), status: 'recorded', patient: { name: '', age: '', sex: '' }, edits: 0, lines: null, facts: null, ...extra });
const save = () => visit && visits.save(visit).catch(() => toast('This browser is not saving visits. Private mode?'));

async function startRecording() {
  const box = $('#recorder'), time = h('div', { class: 'clock' }, '00:00'), hint = h('p', { class: 'muted small', 'aria-live': 'polite' }, 'Listening');
  let heard = 0, startedAt = Date.now();
  try {
    rec = await record({
      maxSeconds: MAX_SECONDS,
      onLevel: (level, s) => {
        box.querySelector('.mic')?.style.setProperty('--level', level);
        time.textContent = clock(s);
        if (level > 0.08) heard = Date.now();
        hint.textContent = Date.now() - Math.max(heard, startedAt) > 6000 ? 'Nothing heard for a while. Is the microphone covered?' : 'Listening';
      },
      onEnd: async ({ blob, seconds }) => {
        rec = null;
        visit = newVisit({ audio: blob, seconds, stopped: Date.now() });
        await save(); // saved before any upload, so a bad connection cannot lose the visit
        process();
      },
    });
  } catch (e) { return home(e.message); }
  const pause = h('button', { class: 'btn quiet', onclick: () => { pause.textContent = rec.pause() ? 'Resume' : 'Pause'; } }, 'Pause');
  box.replaceChildren(h('button', { class: 'mic on', onclick: () => rec.stop() }, 'Stop'), time, hint, h('div', { class: 'row' }, pause, h('button', { class: 'btn quiet', onclick: () => home() }, 'Discard')));
}

function upload() {
  const input = h('input', { type: 'file', accept: 'audio/*,.m4a,.mp3,.wav,.ogg,.opus,.webm,.aac,.flac,.amr' });
  input.onchange = async () => {
    if (!input.files[0]) return;
    try {
      const { blob, name, seconds } = await prepare(input.files[0], LIMIT);
      visit = newVisit({ audio: blob, audioName: name, seconds, stopped: Date.now() });
      await save(); process();
    } catch (e) { home(e.message); }
  };
  input.click();
}

function paste() {
  const area = h('textarea', { placeholder: 'Doctor: What happened?\nPatient: Teen din se fever hai...', 'aria-label': 'Conversation' });
  dialog('Paste a conversation', h('p', { class: 'muted small', style: 'margin-bottom:10px' }, 'One line per speaker works best.'), area, async () => {
    if (!area.value.trim()) return toast('Paste some text first.');
    const text = area.value;
    try {
      const { lines } = await api('lines', { text });
      visit = newVisit({ lines, stopped: Date.now() });
      closeDialog(); await save(); process();
    } catch (e) { toast(e.message); }
  }, 'Make prescription');
}

async function openSample(id) {
  const s = await (await fetch(`samples/${id}.json`)).json();
  visit = newVisit({ lines: s.lines, audioUrl: s.audio, sample: id, stopped: Date.now(), patient: { name: 'Sample patient', age: '', sex: '' } });
  if (health.ai) return process(s.facts);
  await useSaved(s.facts);
}
async function useSaved(facts, why) {
  Object.assign(visit, { saved: true, savedWhy: why, second: 'skipped' });
  accept(await api('check', { facts, lines: visit.lines }));
}

/* ---------- working ---------- */
async function process(fallback, before) {
  const steps = ['Writing down what was said', 'Preparing the prescription'];
  const draw = (now, note) => show(h('div', { class: 'card', style: 'max-width:680px;margin:0 auto' }, h('h2', {}, 'Almost ready'),
    h('ol', { class: 'steps' }, steps.map((s, i) => h('li', { class: i < now ? 'done' : i === now ? 'now' : '' }, s))), h('p', { class: 'muted small' }, note),
    visit.lines && h('div', { class: 'talk' }, visit.lines.map(l => h('p', { class: 'said' }, l.text)))));
  const mine = visit;
  try {
    if (!visit.lines) {
      draw(0, 'Your recording is saved on this device.');
      const f = new FormData();
      f.append('file', visit.audio, visit.audioName || 'visit.' + extension(visit.audio));
      f.append('seconds', visit.seconds || 0); if (visit.language) f.append('language', visit.language);
      f.append('keyterms', JSON.stringify([...new Set(usuals.get().flatMap(u => u.medicines.map(m => m.name)))]));
      let r = visit.job ? { job: visit.job } : await api('transcribe', f);
      const t0 = Date.now();
      while (r.job) {
        if (visit !== mine) return;
        visit.job = r.job;
        if (Date.now() - t0 > 240_000) throw new Error('The speech service is taking too long. Try again; it will pick up where it stopped.');
        await wait(Date.now() - t0 < 4000 ? 4000 : 6000);
        r = await api('transcribe/' + r.job);
      }
      delete visit.job;
      visit.backup = !!r.backup; visit.lines = r.lines; visit.speechMs = Date.now() - t0;
      await save();
    }
    if (visit !== mine) return;
    draw(1, 'You can read along while it finishes.');
    const r = await api('extract', { lines: visit.lines });
    if (visit === mine) { visit.second = 'waiting'; accept(r); secondCheck(); }
  } catch (e) {
    if (visit !== mine) return;
    if (fallback) return useSaved(fallback, e.message);
    if (before) { Object.assign(visit, before); save(); review(); return toast(`${e.message} Your earlier draft is unchanged.`); }
    delete visit.job;
    save();
    show(h('div', { class: 'card', style: 'max-width:680px;margin:0 auto' }, h('p', { class: 'notice bad', role: 'alert' }, e.message),
      h('div', { class: 'row' }, h('button', { class: 'btn main', onclick: () => process() }, 'Try again'), h('button', { class: 'btn quiet', onclick: () => home() }, 'Back'))));
  }
}
// Detection is automatic; this is only for when it guessed wrong. The saved recording is used, so nobody repeats anything.
const SPOKEN = { unknown: 'Detect again', 'hi-IN': 'Hindi', 'te-IN': 'Telugu', 'en-IN': 'English', 'ta-IN': 'Tamil', 'kn-IN': 'Kannada', 'ml-IN': 'Malayalam', 'mr-IN': 'Marathi', 'bn-IN': 'Bengali', 'gu-IN': 'Gujarati', 'pa-IN': 'Punjabi', 'ur-IN': 'Urdu' };
function fixLanguage() {
  const redo = code => {
    closeDialog(); quiet();
    const { lines, facts, issues, leftOut, generics, second, backup, language, slip, seen, edits, status } = visit;
    const before = { lines, facts, issues, leftOut, generics, second, backup, language, slip, seen, edits, status };
    Object.assign(visit, { language: code === 'unknown' ? '' : code, lines: null, facts: null, slip: '', seen: [], edits: 0, status: 'recorded' });
    delete visit.job; selected = null;
    process(null, before);
  };
  dialog('Which language was spoken?', h('p', { class: 'muted small' }, 'Choose the main one; English words mixed in are fine. The recording will be written out again.' + (visit.edits ? ' Your edits to this draft will be replaced.' : '')),
    h('div', { class: 'pick' }, Object.entries(SPOKEN).map(([code, name]) => h('button', { class: 'btn' + ((visit.language || 'unknown') === code ? ' main' : ' quiet'), onclick: () => redo(code) }, name))));
}
function accept(r) {
  visit.facts = r.facts; visit.status = 'draft';
  if (!visit.patient.age) visit.patient.age = r.facts.age;
  if (!visit.patient.sex) visit.patient.sex = r.facts.sex;
  absorb(r); save(); review(); app.focus({ preventScroll: true }); scrollTo(0, 0);
}
const absorb = r => { visit.issues = r.issues; visit.leftOut = r.left_out; visit.generics = r.generics; };
const at = path => path.split('.').slice(0, 2).reduce((o, k) => o?.[k], visit.facts);

async function secondCheck() {
  const mine = visit;
  try {
    const sent = visit.facts, { issues } = await api('verify', { facts: sent, lines: visit.lines });
    // Attach to the item itself, so removing another row cannot move a warning.
    const items = issues.map(i => [i.path.split('.').slice(0, 2).reduce((o, k) => o?.[k], sent), i]);
    items.forEach(([o, i]) => { if (o && !o._touched) (o._second ||= []).push(i); });
    mine.second = 'done';
  } catch { mine.second = 'failed'; }
  if (visit === mine && mine.status === 'draft') { save(); review(); }
}

/* ---------- review ---------- */
const SPEECH = { name: ['not_heard', 'name_changed', 'sound_alike', 'heard_differently'], strength: ['strength_not_heard', 'strength_dropped'], frequency: ['frequency_mismatch', 'frequency_unclear'], duration: ['duration_not_heard'] };
function issuesFor(group, i) {
  const o = visit.facts[group][i], base = `${group}.${i}`;
  return [...visit.issues.filter(x => x.path === base || x.path.startsWith(base + '.')), ...(o._second || [])].filter(x => {
    const field = x.path.split('.')[2] || '';
    return !(o._ok || []).includes(`${field}:${x.code}:${x.message}`) && !((o._edited || []).includes(field) && SPEECH[field]?.includes(x.code));
  });
}
const GROUPS = ['summary', 'complaints', 'history', 'allergies', 'vitals', 'diagnoses', 'medicines', 'tests', 'advice'];
const openIssues = () => GROUPS.flatMap(g => visit.facts[g].flatMap((_, i) => issuesFor(g, i)));
const accepted = (o, x) => { (o._ok ||= []).push(`${x.path.split('.')[2] || ''}:${x.code}:${x.message}`); save(); review(); };

let checking = 0;
async function recheck() {
  const n = ++checking, mine = visit;
  visit.stale = 'checking'; // Sign stays locked until the edited note itself has been checked
  save(); review();
  try { const r = await api('check', { facts: visit.facts, lines: visit.lines }); if (n === checking && visit === mine) { mine.stale = ''; absorb(r); save(); review(); } }
  catch (e) { if (n === checking && visit === mine) { mine.stale = 'failed'; save(); review(); toast(e.message); } }
}
function edit(m, field, value) {
  if (m[field] === value) return;
  m[field] = value; m._touched = true; m._second = []; visit.edits++;
  if (field === 'name') { m._ok = []; if (!m.heard) m.heard = value; }
  m._edited = [...new Set([...(m._edited || []), field])];
  recheck();
}
const blank = (extra = {}) => ({ name: '', heard: '', strength: '', form: 'tablet', frequency: '', food: '', duration: '', action: 'start', lines: [], ...extra });
const select = o => { selected = selected === o ? null : o; review(); showHit(); };
// Scrolls only inside the conversation box, never the page.
const showHit = () => { const box = $('.talk ol'), hit = box?.querySelector('.said.hit'); if (hit) box.scrollTop += hit.getBoundingClientRect().top - box.getBoundingClientRect().top - 12; };
const setFull = on => { full = on; review(); scrollTo(0, 0); app.focus({ preventScroll: true }); };
const label = {
  complaints: f => (f.status === 'absent' ? 'No ' + lower(f.text) : f.status === 'uncertain' ? 'Maybe ' + lower(f.text) : f.text) + (f.duration ? `, ${f.duration}` : ''),
  allergies: a => !a.substance && a.status === 'absent' ? 'No known allergies' : (a.status === 'absent' ? 'No allergy to ' : a.status === 'uncertain' ? 'Maybe ' : '') + a.substance,
  vitals: v => `${v.name} ${v.value}`.trim(), diagnoses: d => (d.certainty === 'suspected' ? 'Suspected ' + lower(d.text) : d.text), tests: x => x.text, advice: x => x.text,
};
label.history = f => (f.who === 'family' ? 'Family: ' : '') + label.complaints(f);
const lower = s => /^[A-Z][a-z]/.test(s) ? s[0].toLowerCase() + s.slice(1) : s;
const FRESH = { complaints: t => ({ text: t, duration: '', status: 'present', who: 'patient', lines: [] }), allergies: t => ({ substance: t, status: 'present', lines: [] }), vitals: t => ({ name: t, value: '', lines: [] }), diagnoses: t => ({ text: t, certainty: 'confirmed', lines: [] }), tests: t => ({ text: t, lines: [] }), advice: t => ({ text: t, lines: [] }) };
FRESH.history = FRESH.complaints;

function section(title, group, empty) {
  const list = visit.facts[group];
  if (!list.length && !empty) return null; // empty sections collapse into the single Add row
  return h('div', { class: 'sec' }, h('h3', {}, title), h('div', {}, h('div', { class: 'facts' },
    list.map((f, i) => {
      if (selected === f) {
        const input = h('input', { value: label[group](f).trim(), 'aria-label': title, onkeydown: e => { if (e.key === 'Enter') input.blur(); }, onchange: () => { const t = input.value.trim(); visit.edits++; if (t) list[i] = FRESH[group](t); else list.splice(i, 1); selected = null; recheck(); } });
        return h('span', { class: 'fact edit sel' }, input, h('button', { class: 'x', 'aria-label': 'Remove', onclick: () => { list.splice(i, 1); visit.edits++; selected = null; recheck(); } }, '×'));
      }
      return h('button', { class: 'fact' + (issuesFor(group, i).length ? ' warn' : ''), onclick: () => select(f) }, label[group](f));
    }),
    !list.length && empty && h('span', { class: 'muted small' }, empty),
    h('button', { class: 'add', 'aria-label': `Add to ${title}`, onclick: () => addTo(group) }, '+ Add')),
    selected && list.includes(selected) && proof(selected),
    list.map((f, i) => issuesFor(group, i).map(x => issueBox(f, x)))));
}
const addTo = (group, text = '', lines = []) => { const f = { ...FRESH[group](text), lines }; visit.facts[group].push(f); selected = f; review(); $('.fact.edit input')?.focus(); $('.fact.edit input')?.select(); };
const proof = o => { // the source, right under the item, so nobody has to scroll up to the transcript
  const ls = visit.lines.filter(l => o.lines?.includes(l.id));
  return h('div', { class: 'proof' }, ls.length ? ls.map(l => said(l, true)) : h('p', { class: 'muted small' }, visit.facts.summary?.includes(o) ? 'No exact line was given. See the transcript.' : 'Added by you.'));
};
function issueBox(o, x) {
  const field = x.path.split('.')[2];
  return h('div', { class: `issue ${x.level}` }, h('p', {}, x.message),
    x.options.map(t => h('button', { class: 'chip', onclick: () => edit(o, field, t) }, t)),
    h('button', { class: 'chip plain', onclick: () => accepted(o, x) }, x.level === 'block' ? (x.code === 'no_frequency' ? 'Leave blank' : 'Keep it, I checked') : 'OK'));
}
function medicine(m, i) {
  const list = visit.facts.medicines, all = issuesFor('medicines', i), level = f => all.find(x => x.path.split('.')[2] === f)?.level || '';
  const field = (title, key, extra = {}) => h('label', {}, title, h('input', { class: level(key), value: m[key], placeholder: 'not said', onfocus: () => mark(m), onchange: e => edit(m, key, e.target.value.trim()), ...extra }));
  return h('div', { class: `med ${all.some(x => x.level === 'block') ? 'block' : all.length ? 'check' : ''} ${selected === m ? 'sel' : ''}` },
    h('div', { class: 'med-top' }, h('input', { value: m.name, placeholder: 'Medicine name', 'aria-label': 'Medicine name', list: 'drug-list', onfocus: () => mark(m), onchange: e => edit(m, 'name', e.target.value.trim()) }),
      m.action !== 'start' && h('span', { class: 'tag' }, m.action === 'change' ? 'Changed' : 'Continue'),
      h('button', { class: 'x', title: 'Show the words', 'aria-label': `Show the words for ${m.name}`, onclick: () => select(m) }, '❝'),
      h('button', { class: 'x', 'aria-label': `Remove ${m.name}`, onclick: () => { list.splice(i, 1); visit.edits++; recheck(); } }, '×')),
    visit.generics[i] && visit.generics[i] !== m.name.toUpperCase() && h('div', { class: 'gen' }, visit.generics[i]),
    h('div', { class: 'dose' }, field('Strength', 'strength'), field('How often', 'frequency', { placeholder: '1-0-1' }),
      h('label', {}, 'Food', h('select', { onfocus: () => mark(m), onchange: e => edit(m, 'food', e.target.value) }, ['', 'before food', 'after food', 'with food'].map(v => h('option', { value: v, selected: v === m.food }, v || 'not said')))),
      field('For', 'duration')),
    selected === m && proof(m), all.map(x => issueBox(m, x)));
}
// Highlights the source lines without redrawing, so typing is not interrupted.
const mark = o => { selected = o; document.querySelectorAll('.said[data-id]').forEach(el => el.classList.toggle('hit', !!o.lines?.includes(el.dataset.id))); showHit(); };
const source = () => visit.audio || visit.audioUrl;
function said(l, plain) {
  const can = source() && l.start != null && l.end != null;
  return h('div', { class: 'said' + (!plain && selected?.lines?.includes(l.id) ? ' hit' : '') + (!plain && visit.leftOut.some(x => x.id === l.id) ? ' lost' : ''), 'data-id': plain ? null : l.id },
    can && h('button', { class: 'play', 'aria-label': 'Play these words', onclick: () => play(source(), l.start, l.end).catch(e => toast(e.message)) }, '▶'),
    h('span', {}, l.speaker && h('small', {}, l.speaker), l.text));
}

function review() {
  if (visit.status === 'signed') return signed();
  const scrolled = $('.talk ol')?.scrollTop;
  const keep = document.activeElement?.closest?.('.dose, .med-top'), index = keep && [...app.querySelectorAll('input,select')].indexOf(document.activeElement);
  const f = visit.facts, p = visit.patient, open = openIssues(), blocks = open.filter(x => x.level === 'block').length;
  const missed = visit.leftOut.filter(x => !(visit.seen || []).includes(x.id));
  const rx = f.medicines.map((m, i) => [m, i]).filter(([m]) => RX.includes(m.action)), stops = f.medicines.filter(m => m.action === 'stop'), now = f.medicines.filter(m => m.action === 'current');
  const summary = f.summary || [];
  const spoken = h('section', { class: 'card talk' }, h('div', { class: 'row', style: 'justify-content:space-between' }, h('h2', {}, 'Full transcript'), (name => visit.audio ? h('button', { class: 'tag fixable', 'aria-label': `Language: ${name}. Change it`, onclick: fixLanguage }, `${name} · Wrong?`) : h('span', { class: 'tag' }, name))(languages(visit.lines).map(l => l.name).join(' + ') || 'Unknown language')), h('p', { class: 'muted small' }, source() ? 'As the speech service heard it. Press play to check a line.' : 'Exactly what was said.'), h('ol', { tabIndex: 0, 'aria-label': 'Conversation, scrollable' }, visit.lines.map(l => h('li', {}, said(l)))));
  const brief = h('div', { class: 'brief' },
    h('section', { class: 'card' }, h('h2', {}, 'Summary'), h('p', { class: 'muted small' }, 'Written by AI. Tap a line to see the words behind it.'),
      summary.length ? h('ul', { class: 'points' }, summary.map((x, i) => h('li', {}, h('button', { class: (selected === x ? 'sel' : '') + (issuesFor('summary', i).length ? ' warn' : ''), onclick: () => select(x) }, x.text), selected === x && proof(x), issuesFor('summary', i).map(y => issueBox(x, y)))))
        : h('p', { class: 'muted', style: 'margin-top:10px' }, 'No summary for this visit.')),
    missed.length > 0 && missedBox(missed));
  // The result, first thing on the screen, so nobody has to scroll to find it.
  const result = h('section', { class: 'result', 'aria-label': 'AI prescription' },
    h('div', { class: 'result-top' }, h('div', {}, h('h2', {}, h('span', { 'aria-hidden': 'true' }, '✦ '), 'AI prescription is ready'), h('p', {}, blocks ? `${blocks} to resolve before you sign` : 'Drafted from what you said. Check it, then sign.')),
      h('div', { class: 'row' }, h('button', { class: 'btn ghost', onclick: downloadPdf }, 'Download PDF'), h('button', { class: 'btn open', onclick: () => setFull(true) }, 'Open full prescription'))),
    h('ul', {}, rx.map(([m, i]) => h('li', { class: issuesFor('medicines', i).some(x => x.level === 'block') ? 'bad' : '' }, h('b', {}, `${m.name || 'Unnamed medicine'} ${m.strength}`.trim()), h('span', {}, [m.frequency || 'how often?', m.food, m.duration].filter(Boolean).join(' · ')))),
      stops.map(m => h('li', { class: issuesFor('medicines', f.medicines.indexOf(m)).some(x => x.level === 'block') ? 'bad' : '' }, h('b', {}, `Stop ${m.name}`))), f.tests.length > 0 && h('li', {}, h('b', {}, 'Tests'), h('span', {}, f.tests.map(t => t.text).join(', '))), f.follow_up.text && h('li', {}, h('b', {}, 'Follow-up'), h('span', {}, f.follow_up.text)),
      !rx.length && !stops.length && h('li', {}, h('b', {}, 'No medicines were prescribed'))));
  const typed = h('input', { class: 'field', placeholder: 'Say or type a fix: “Pan 40 before food, 5 days”', 'aria-label': 'Fix by typing', disabled: !health.ai, onkeydown: e => { if (e.key === 'Enter' && typed.value.trim()) applyFix(typed.value.trim()); } });
  const ready = visit.second !== 'waiting' && !blocks && !visit.stale;
  show(
    visit.saved && h('p', { class: 'notice' }, visit.savedWhy ? `Showing the saved example, because: ${visit.savedWhy}` : 'Saved example. The facts were prepared in advance; the safety checks are running now.'),
    visit.backup && h('p', { class: 'notice' }, 'The backup speech service was used. Check medicine names with extra care.'),
    full ? h('button', { class: 'btn quiet back', onclick: () => setFull(false) }, '← Conversation and summary') : result,
    h('div', { class: 'review' + (full ? ' full' : '') }, full ? missed.length > 0 && missedBox(missed) : [spoken, brief],
      h('section', { class: 'card sheet', id: 'sheet' },
        h('div', { class: 'sheet-head' }, h('h2', {}, 'AI-drafted prescription'), h('p', { class: 'muted small' }, 'Only what the doctor said. Nothing here is AI treatment advice. Check it, then sign.')),
        h('div', { class: 'patient' },
          h('input', { class: 'n', value: p.name, placeholder: 'Patient name', 'aria-label': 'Patient name', onchange: e => { p.name = e.target.value; save(); } }),
          h('input', { class: 'a', value: p.age, placeholder: 'Age', 'aria-label': 'Age', onchange: e => { p.age = e.target.value; save(); } }),
          h('select', { 'aria-label': 'Sex', style: 'min-height:36px', onchange: e => { p.sex = e.target.value; save(); } }, ['', 'male', 'female', 'other'].map(v => h('option', { value: v, selected: v === p.sex }, v || 'Sex')))),
        section('Allergies', 'allergies', 'Not discussed. Ask before prescribing.'),
        h('div', { class: 'rx' }, h('div', { class: 'rx-head' }, h('h2', { 'aria-label': 'Medicines' }, '℞'),
          h('div', { class: 'row' }, h('button', { class: 'add', onclick: usualsDialog }, 'My usuals'), h('button', { class: 'add', onclick: () => { f.medicines.push(blank()); visit.generics.push(''); review(); [...document.querySelectorAll('.med-top input')].pop().focus(); } }, '+ Add medicine'))),
          rx.length ? rx.map(([m, i]) => medicine(m, i)) : h('p', { class: 'muted' }, 'No medicines were prescribed.'),
          stops.length > 0 && h('div', { class: 'facts', style: 'margin-top:8px' }, h('b', {}, 'Stop:'), stops.map(m => h('button', { class: 'fact stop', onclick: () => select(m) }, `${m.name} ${m.strength}`.trim()))),
          now.length > 0 && h('div', { class: 'facts', style: 'margin-top:8px' }, h('b', {}, 'Already takes:'), now.map(m => h('button', { class: 'fact', onclick: () => select(m) }, `${m.name} ${m.strength} ${m.frequency}`.trim()))),
          [...stops, ...now].map(m => [selected === m && proof(m), issuesFor('medicines', f.medicines.indexOf(m)).map(x => issueBox(m, x))]),
          h('div', { class: 'fixbar' }, h('button', { class: 'btn', id: 'say', disabled: !health.speech || !health.ai, onclick: sayFix }, 'Speak'), typed)),
        section('Tests', 'tests'),
        h('div', { class: 'sec' }, h('h3', {}, 'Follow-up'), h('input', { class: 'field', value: f.follow_up.text, placeholder: 'not said', 'aria-label': 'Follow-up', onfocus: () => mark(f.follow_up), onchange: e => { const t = e.target.value.trim(); f.follow_up = { text: t, days: t.match(/(\d+)\s*day/i)?.[1] || '', lines: [] }; visit.edits++; recheck(); } })),
        section('Diagnosis', 'diagnoses'), section('Symptoms', 'complaints'), section('Examination', 'vitals'), section('History', 'history'), section('Advice', 'advice'),
        h('div', { class: 'facts', style: 'padding-top:10px' }, [['Diagnosis', 'diagnoses'], ['Symptom', 'complaints'], ['Examination', 'vitals'], ['History', 'history'], ['Test', 'tests'], ['Advice', 'advice']].filter(([, g]) => !f[g].length).map(([t, g]) => h('button', { class: 'add', onclick: () => addTo(g) }, '+ ' + t))))),
    h('div', { class: 'signbar' }, h('div', {}, h(blocks || visit.stale === 'failed' ? 'button' : 'span', { 'aria-live': 'polite', class: blocks || visit.stale === 'failed' ? 'jump' : '', onclick: () => visit.stale === 'failed' ? recheck() : $('.issue.block')?.scrollIntoView({ block: 'center', behavior: 'smooth' }) },
        visit.stale === 'failed' ? 'The safety check did not run. Try again' : visit.stale ? 'Checking your change' : blocks ? `${blocks} to resolve before signing. Show me` : visit.second === 'waiting' ? 'Double-checking medicines, allergies and denials' : visit.second === 'failed' ? 'The second check could not run. Check medicines and allergies yourself.' : open.length ? `Ready. ${open.length} worth a look` : 'Ready to sign'),
      h('button', { class: 'btn quiet to-rx', onclick: () => setFull(!full) }, full ? 'Conversation' : 'Full prescription'),
      h('button', { class: 'btn main', disabled: !ready, onclick: sign }, 'Sign'))));
  if (scrolled && $('.talk ol')) $('.talk ol').scrollTop = scrolled;
  if (index >= 0) app.querySelectorAll('input,select')[index]?.focus({ preventScroll: true });
}
const missedBox = missed => { const f = visit.facts; return h('section', { class: 'card missed' }, h('h2', {}, 'Said, but not in the note'), h('ul', {}, missed.map(x => h('li', {}, h('p', {}, x.text), h('div', { class: 'row' },
  h('button', { class: 'chip', onclick: () => {
    seen(x.id); visit.edits++;
    if (x.why === 'medicine') { f.medicines.push(blank()); recheck(); }
    else if (x.why === 'stop') { x.found.split(', ').forEach(name => f.medicines.push(blank({ name, heard: name, action: 'stop', lines: [x.id] }))); recheck(); }
    else if (x.why === 'test') { x.found.split(', ').forEach(t => f.tests.push({ text: t, lines: [x.id] })); recheck(); }
    else if (x.why === 'follow') { f.follow_up = { text: x.found, days: x.found.match(/after (\d+) days/)?.[1] || '', lines: [x.id] }; recheck(); }
    else { addTo(x.why === 'number' ? 'vitals' : 'complaints', x.text, [x.id]); toast('Write it the way you want it printed.'); save(); }
  } }, x.why === 'medicine' ? 'Add a medicine' : x.why === 'stop' ? `Stop ${x.found}` : x.why === 'test' ? `Add ${x.found}` : x.why === 'follow' ? 'Add follow-up' : x.why === 'number' ? 'Add to examination' : 'Add to symptoms'),
  h('button', { class: 'chip plain', onclick: () => { seen(x.id); save(); review(); } }, 'Not needed')))))); };
const seen = id => (visit.seen ||= []).push(id);

/* ---------- spoken fix ---------- */
async function sayFix() {
  const b = $('#say');
  if (rec) return rec.stop();
  try {
    rec = await record({
      maxSeconds: 25, onLevel: (_, s) => { const el = $('#say'); if (el) el.textContent = `Stop ${clock(s)}`; },
      onEnd: async ({ blob, seconds }) => {
        rec = null; const el = $('#say'); if (el) { el.textContent = 'Listening back'; el.disabled = true; el.classList.remove('on'); }
        try {
          const f = new FormData(); f.append('file', blob, 'fix.' + extension(blob)); f.append('seconds', Math.max(1, seconds)); if (visit.language) f.append('language', visit.language);
          await applyFix((await api('transcribe', f)).lines.map(l => l.text).join(' '));
        } catch (e) { toast(e.message); review(); }
      },
    });
    b.classList.add('on');
  } catch (e) { toast(e.message); }
}
async function applyFix(words) {
  const mine = visit, id = 'V' + (visit.lines.filter(l => l.id[0] === 'V').length + 1), meds = visit.facts.medicines;
  toast('Applying: ' + words);
  let r;
  try { r = await api('fix', { words, line_id: id, medicines: meds }); } catch (e) { toast(e.message); return review(); }
  if (visit !== mine || mine.status !== 'draft') return; // never change a note that was signed meanwhile
  visit.lines.push({ id, text: words, speaker: 'You, correcting', start: null, end: null });
  if (visit.facts.doctor_lines.length) visit.facts.doctor_lines.push(id);
  const gone = [];
  for (const c of r.medicine_changes) {
    if (c.index === -1) { meds.push({ ...c.medicine, lines: [id] }); continue; }
    const m = meds[c.index]; if (!m) continue;
    if (c.remove) { gone.push(m); continue; }
    for (const k of ['name', 'strength', 'form', 'frequency', 'food', 'duration']) if (c.medicine[k]) { m[k] = c.medicine[k]; m._edited = [...new Set([...(m._edited || []), k])]; }
    if (c.medicine.name && c.medicine.heard) m.heard = c.medicine.heard;
    m.lines = [...new Set([...m.lines, id])]; m._touched = true; m._second = [];
  }
  visit.facts.medicines = meds.filter(m => !gone.includes(m));
  r.add_tests.forEach(t => visit.facts.tests.push({ text: t, lines: [id] }));
  r.add_advice.forEach(t => visit.facts.advice.push({ text: t, lines: [id] }));
  if (r.follow_up_text) visit.facts.follow_up = { text: r.follow_up_text, days: r.follow_up_days, lines: [id] };
  visit.edits++;
  toast(r.not_understood ? `Not applied: ${r.not_understood}` : 'Done. Check the change.');
  recheck();
}

/* ---------- usuals ---------- */
function usualsDialog() {
  const list = usuals.get(), body = h('div', { class: 'list' }, list.length ? list.map((u, i) => h('div', { class: 'card item' }, h('div', {}, h('b', {}, u.name), h('p', { class: 'muted small' }, u.medicines.map(m => m.name).join(', '))),
    h('div', { class: 'row' }, h('button', { class: 'btn', onclick: () => { visit.facts.medicines.push(...structuredClone(u.medicines)); visit.usedUsual = true; closeDialog(); recheck(); } }, 'Use'), h('button', { class: 'x', 'aria-label': `Delete ${u.name}`, onclick: () => { list.splice(i, 1); usuals.set(list); usualsDialog(); } }, '×')))) :
    h('p', { class: 'muted' }, 'Nothing saved yet. Sign a prescription, then choose “Save as my usual”. Next time it is one tap, and those medicine names are recognised better when you speak.'));
  dialog('My usuals', body);
}
function saveUsual() {
  const name = h('input', { class: 'field', value: visit.facts.diagnoses[0]?.text || '', placeholder: 'e.g. Viral fever, adult' });
  dialog('Save as my usual', h('label', {}, 'Name', name), () => {
    if (!name.value.trim()) return toast('Give it a name.');
    const medicines = visit.facts.medicines.filter(m => RX.includes(m.action)).map(({ name, strength, form, frequency, food, duration }) => blank({ name, strength, form, frequency, food, duration }));
    usuals.set([{ name: name.value.trim(), medicines }, ...usuals.get()]); closeDialog(); toast('Saved to My usuals.');
  }, 'Save');
}

/* ---------- PDF of the whole visit ---------- */
const localTime = ms => { const d = new Date(ms), z = -d.getTimezoneOffset(), p = n => String(Math.floor(Math.abs(n))).padStart(2, '0'); return new Date(ms + z * 60000).toISOString().slice(0, 19) + (z < 0 ? '-' : '+') + p(z / 60) + ':' + p(z % 60); };
async function downloadPdf(e) {
  const b = e.currentTarget, was = b.textContent, v = visit;
  b.disabled = true; b.textContent = 'Preparing PDF';
  try {
    const done = v.status === 'signed';
    const r = await fetch('/api/report', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ facts: v.facts, lines: v.lines, patient: v.patient, doctor: v.by && done ? v.by : doctor.get(), visited: localTime(v.created), signed: done ? localTime(v.signed) : null, unresolved: done ? [] : openIssues().filter(x => x.level === 'block').map(x => x.message) }) }).catch(() => { throw new Error('No connection. Try again.'); });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail?.toString() || 'The PDF could not be made. Try again.');
    const url = URL.createObjectURL(await r.blob());
    const who = (v.patient.name || 'visit').replace(/[^\p{L}\p{M}\p{N}]+/gu, '-').slice(0, 40);
    const a = h('a', { href: url, download: `${who}-${localTime(v.created).slice(0, 10)}${done ? '' : '-draft'}.pdf` });
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (err) { toast(err.message); }
  b.disabled = false; b.textContent = was;
}

/* ---------- signed ---------- */
function sign() {
  if (visit.stale) return;
  if (visit.facts.medicines.some(m => !m.name.trim())) return toast('One medicine has no name. Fill it in or remove it.');
  full = false; visit.status = 'signed'; visit.signed = Date.now(); visit.firstSigned ||= visit.signed; visit.by = doctor.get();
  save(); signed(); app.focus({ preventScroll: true }); scrollTo(0, 0);
}
const took = v => Math.round((v.firstSigned - v.stopped) / 1000);
const human = s => s < 90 ? `${s} seconds` : `${Math.round(s / 60)} minutes`;
async function signed() {
  const v = visit, f = v.facts, d = v.by, lang = slipLanguage(v);
  const { slip, text } = await api('slip', { facts: f, lang }).catch(e => { toast(e.message); return {}; });
  if (visit !== v || v.status !== 'signed') return;
  const rows = [['Symptoms', 'complaints'], ['History', 'history'], ['Allergies', 'allergies'], ['Examination', 'vitals'], ['Diagnosis', 'diagnoses']].filter(([, g]) => f[g].length);
  const after = [['Stop', f.medicines.filter(m => m.action === 'stop').map(m => `${m.name} ${m.strength}`.trim())], ['Tests', f.tests.map(x => x.text)], ['Advice', f.advice.map(x => x.text)], ['Follow-up', f.follow_up.text ? [f.follow_up.text] : []]].filter(([, x]) => x.length);
  const print = what => { document.body.dataset.print = what; window.print(); };
  show(h('div', { class: 'row no-print', style: 'justify-content:space-between;margin-bottom:16px' },
      h('p', {}, h('b', {}, 'Signed. '), h('span', { class: 'muted' }, `${human(took(v))} after the visit ended, ${v.edits} ${v.edits === 1 ? 'edit' : 'edits'}.`)),
      h('div', { class: 'row' }, h('button', { class: 'btn quiet', onclick: () => { v.status = 'draft'; save(); review(); } }, 'Reopen'), h('button', { class: 'btn quiet', onclick: saveUsual }, 'Save as my usual'), h('button', { class: 'btn', onclick: () => print('rx') }, 'Print prescription'), h('button', { class: 'btn', onclick: downloadPdf }, 'Download PDF'), h('button', { class: 'btn main', onclick: () => home() }, 'Next patient'))),
    h('div', { class: 'signed' },
      h('article', { class: 'card pad' },
        h('div', { class: 'pad-head' }, h('div', {}, h('b', {}, d.name), d.degree, h('br'), `Reg. No. ${d.reg}`), h('div', { style: 'text-align:right' }, d.clinic, h('br'), new Date(v.signed).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }))),
        h('dl', {}, h('dt', {}, 'Patient'), h('dd', {}, h('b', {}, v.patient.name || 'Name not entered'), [v.patient.age, v.patient.sex].filter(Boolean).map(x => `, ${x}`)), rows.map(([t, g]) => [h('dt', {}, t), h('dd', {}, f[g].map(label[g]).join('; '))])),
        h('table', {}, h('thead', {}, h('tr', {}, ['℞', 'Dose', 'For'].map(t => h('th', {}, t)))), h('tbody', {}, f.medicines.map((m, i) => RX.includes(m.action) && h('tr', {},
          h('td', {}, h('b', {}, v.generics[i] || m.name.toUpperCase()), m.strength && ` ${m.strength}`, h('div', { class: 'muted small' }, [m.form, v.generics[i] && v.generics[i] !== m.name.toUpperCase() && `Brand: ${m.name}`].filter(Boolean).join(' · '))),
          h('td', {}, m.frequency || '-', m.food && h('div', { class: 'muted small' }, m.food)), h('td', {}, m.duration || '-'))))),
        h('dl', {}, after.map(([t, x]) => [h('dt', {}, t), h('dd', {}, x.join('; '))])),
        h('p', { class: 'sign' }, `Signed by ${d.name}`), h('p', { class: 'not-valid' }, 'Demo with made-up data. Not a valid prescription.')),
      slip && h('article', { class: 'card slip' },
        h('div', { class: 'row no-print', style: 'justify-content:space-between' }, h('div', { class: 'langs', role: 'group', 'aria-label': 'Patient language' }, [['hi', 'हिन्दी'], ['te', 'తెలుగు'], ['en', 'English']].map(([k, t]) => h('button', { 'aria-pressed': String(k === lang), onclick: () => { v.slip = k; save(); signed(); } }, t))),
          h('div', { class: 'row' }, h('a', { class: 'btn', href: 'https://wa.me/?text=' + encodeURIComponent(text), target: '_blank', rel: 'noopener' }, 'WhatsApp'), h('button', { class: 'btn quiet', onclick: () => print('slip') }, 'Print'))),
        h('div', { lang: slip.lang }, h('h2', {}, slip.title),
          slip.medicines.map(m => h('div', { class: 'slip-med' }, h('b', {}, m.name), m.times.length ? h('div', { class: 'times' }, [['morning', '🌅'], ['noon', '☀️'], ['night', '🌙']].map(([k, icon]) => { const t = m.times.find(x => x.slot === k); return h('div', { class: 'time' + (t ? ' yes' : '') }, h('i', {}, icon), t ? `${t.label} ${t.qty}` : '-'); })) : h('p', {}, m.words), h('p', { class: 'muted' }, [m.food, m.days].filter(Boolean).join(' · ')))),
          [[slip.stop_title, slip.stops], [slip.tests_title, slip.tests], [slip.advice_title, slip.advice], [slip.follow_title, slip.follow_up ? [slip.follow_up] : []]].filter(([, x]) => x.length).map(([t, x]) => h('div', { class: 'slip-med' }, h('b', {}, t), h('p', {}, x.join(', ')))),
          h('p', { class: 'muted small', style: 'margin-top:12px' }, slip.help)))));
}

/* ---------- history, details, dialog ---------- */
async function history() {
  quiet(); rec?.cancel(); rec = null;
  const all = await visits.all().catch(() => []), done = all.filter(v => v.firstSigned && !v.sample), avg = done.length && Math.round(done.reduce((a, v) => a + took(v), 0) / done.length);
  visit = null;
  show(h('div', { class: 'row', style: 'justify-content:space-between' }, h('h1', {}, 'Past visits'), all.length > 0 && h('button', { class: 'btn quiet', onclick: async () => { if (confirm('Delete every visit on this device?')) { await visits.clear(); history(); } } }, 'Delete all')),
    h('p', { class: 'muted' }, done.length ? `Average ${human(avg)} from end of visit to signature, over ${done.length} signed. ` : '', 'Visits are kept only in this browser.'),
    h('div', { class: 'list' }, all.length ? all.map(v => h('div', { class: 'card item' }, h('div', {}, h('b', {}, v.patient.name || 'Unnamed patient'), h('p', { class: 'muted small' }, new Date(v.created).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) + ' · ' + (v.facts ? v.facts.diagnoses[0]?.text || v.facts.complaints[0]?.text || 'No diagnosis' : 'Not processed yet'))),
      h('div', { class: 'row' }, h('span', { class: 'tag' }, { signed: 'Signed', draft: 'Draft', recorded: 'Saved audio' }[v.status]), h('button', { class: 'btn', onclick: () => { visit = v; selected = null; full = false; if (!v.facts) return process(); if (v.second === 'waiting') secondCheck(); if (v.stale) recheck(); else review(); } }, 'Open'), h('button', { class: 'x', 'aria-label': 'Delete visit', onclick: async () => { await visits.remove(v.id); history(); } }, '×')))) : h('p', { class: 'muted' }, 'No visits yet. Record one or open a sample.')));
}
function details() {
  const d = doctor.get(), f = Object.fromEntries([['name', 'Name'], ['degree', 'Qualification'], ['reg', 'Registration number'], ['clinic', 'Clinic']].map(([k, t]) => [k, [t, h('input', { class: 'field', value: d[k] })]]));
  dialog('My details', h('p', { class: 'muted small', style: 'margin-bottom:12px' }, 'Printed on the prescription. Kept only in this browser.'), Object.values(f).map(([t, i]) => h('label', {}, t, i)), () => { doctor.set(Object.fromEntries(Object.entries(f).map(([k, [, i]]) => [k, i.value.trim()]))); closeDialog(); toast('Saved.'); }, 'Save');
}
function dialog(title, ...rest) {
  const action = typeof rest.at(-1) === 'string' ? rest.pop() : null, go = action ? rest.pop() : null, d = $('#dialog');
  d.replaceChildren(h('h2', {}, title), ...rest.flat(), h('div', { class: 'row', style: 'margin-top:16px;justify-content:flex-end' }, h('button', { class: 'btn quiet', onclick: closeDialog }, action ? 'Cancel' : 'Close'), action && h('button', { class: 'btn main', onclick: go }, action)));
  if (!d.open) d.showModal();
}
const closeDialog = () => $('#dialog').close();

$('#go-home').onclick = () => home(); $('#go-history').onclick = history; $('#go-doctor').onclick = details;
[health, drugs, samples] = await Promise.all([api('health').catch(() => health), api('drugs').catch(() => []), fetch('samples/index.json').then(r => r.json()).catch(() => [])]);
$('#drug-list').append(...drugs.map(d => h('option', { value: d.name }, d.generic)));
home();
