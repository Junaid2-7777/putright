/* The recorded run without a server. Each reply was written beforehand by the program itself, one for every decision a visitor can take on an answer. This file remembers the decisions in this browser and picks the reply. */
;(() => {  // its names are its own, because every page has a script beside it
const KEEP = 'putright-recording', files = new Map(), started = new Date().toISOString()
let decided = {}, past = [], seen = {}, collected = {}  // {answer: decision}, every decision in its order, and when the message of a repair was read or taken along
try { ({decided, past = [], seen, collected} = JSON.parse(localStorage.getItem(KEEP)) || {decided, past, seen, collected}) } catch { /* no storage, so the decisions last until the page is left */ }
const keep = () => { try { localStorage.setItem(KEEP, JSON.stringify({decided, past, seen, collected})) } catch { /* as above */ } }
function file(name) {
  if (!files.has(name)) files.set(name, fetch('/data/' + name).then(r => { if (!r.ok) throw new Error('That was not found.'); return r.json() }).catch(e => { files.delete(name); throw e }))
  return files.get(name)
}
const refuse = why => { throw new Error(why) }
/* Messages are numbered in the order in which they were sent */
const number = (all, id) => all.number + Object.keys(decided).filter(a => all.states[a][state(a)].sent).indexOf(id) + 1
/* What the program would say about one answer now, with the time of the click and the wording of this visitor */
function told(reply, id, sent) {
  const mine = decided[id] || {}, copy = JSON.parse(JSON.stringify(reply).replaceAll('"@now"', JSON.stringify(mine.at || started)))
  for (const r of [...(copy.rows || []), ...(copy.detail?.repairs || []), ...(copy.mine || []).flatMap(a => [...a.corrections, ...(a.quiet ? [a.quiet] : [])]), ...(copy.file || [])]) {
    const repair = r.repair ?? r.id
    if (r.sent) r.seen ||= seen[repair] || null
    if ('collected' in r) r.collected ||= collected[repair] || null
    if (repair !== mine.repair) continue
    if (mine.words && 'message' in r) r.message = mine.words
    if (mine.words && r.proof) r.proof.edited = true
    if (r.number) r.number = sent; else if (r.sent && r.repair) r.id = sent
  }
  if (mine.words && copy.detail?.repairs.some(r => r.id === mine.repair && r.approval === 'approved')) copy.detail.body = mine.words
  return copy
}
const state = id => decided[id]?.what || 'waiting'
async function desk() {
  const all = await file('desk.json'), parts = all.order.map(id => told(all.states[id][state(id)], id, number(all, id))), who = {}
  const list = parts.flatMap(p => p.rows).sort((a, b) => a.id - b.id).map(r => ({...r, who: who[r.person] ??= Object.keys(who).length})), out = parts.flatMap(p => p.file)
  const read = parts.flatMap(p => p.read).sort((a, b) => all.reading.indexOf(a.answer) - all.reading.indexOf(b.answer))
  const news = past.flatMap(p => p.what === 'undone' ? [{at: p.at, kind: 'undone', answer: p.id, text: 'A person took an approval back. Nothing had gone out.'}] : all.states[p.id][p.what].log.map(e => ({...e, at: p.at}))).map((e, n) => ({...e, id: all.desk.events[0].id + n + 1})).reverse()
  return {...all.desk, events: [...news, ...all.desk.events].slice(0, all.desk.events.length), cells: parts.map(p => p.cell), repairs: list, to_read: read, file: out.length, file_new: out.filter(r => !r.collected).length}
}
async function me(name) {
  const all = await file('desk.json'), who = all.people[name] ? name : all.first, id = all.people[who]
  const answers = told((await file(id + '.json'))[state(id)], id, number(all, id)).mine
  for (const c of answers.flatMap(a => a.corrections)) seen[c.repair] ||= new Date().toISOString()
  keep()
  return {...all.me, answers, who}
}
async function decide(what, repair, words) {
  const all = await file('desk.json'), id = all.order.find(a => all.states[a].waiting.rows.some(r => r.id === repair)) || refuse('That was not found.')
  if (what === 'waiting') {
    if (!['approved', 'declined'].includes(state(id)) || collected[repair]) refuse('This can no longer be undone.')
    if (state(id) === 'approved') past.push({id, what: 'undone', at: new Date().toISOString()})
    delete decided[id]; delete seen[repair]; return keep()
  }
  if (state(id) !== 'waiting') return
  const row = (await file(id + '.json')).waiting.detail.repairs.find(r => r.id === repair)
  words &&= words.replaceAll('\r\n', '\n')
  if (what === 'approved' && words && words !== row.message) {
    if (words.length > 6000) refuse('Please keep it under 6,000 letters.')
    if (!words.includes(row.code)) refuse('The wording may be changed, but the lines from the page must stay exactly as they were published.')
    const numbers = text => text.replace(/(\d),(?=\d{3}\b)/g, '$1').match(/(?<![\w.])\d+(?:\.\d+)?%?/g) || [], known = new Set(numbers(row.message)), extra = [...new Set(numbers(words).filter(n => !known.has(n)))].sort()
    if (extra.length) refuse(`${extra.join(', ')} stands neither in the checked answer nor in the lines from the page.`)
    const inIt = text => { const all = new Map(); for (const f of figures(said(text).answer)) if (!all.has(f.number + '/' + f.rate)) all.set(f.number + '/' + f.rate, f.words); return all }, had = inIt(row.message), has = inIt(words), only = (a, b) => [...a].filter(([f]) => !b.has(f)).map(([, w]) => w).join(', ')
    if (only(had, has)) refuse(`The checked answer says ${only(had, has)}. You may change the words around a figure, but the figure has to stay.`)
    if (only(has, had)) refuse(`The checked answer does not say ${only(has, had)}. You may change the words, but no figure may be added.`)
    words = words.replace(/I compared every (?:number, unit and name|amount) in this answer with the lines above and with your question\./g, 'I compared the figures in this answer with the lines above. After that, a person changed the wording of this message.')
  }
  decided[id] = {what, repair, at: new Date().toISOString(), ...(words && words !== row.message ? {words} : {})}; past.push({id, what, at: decided[id].at}); keep()
}
const LIVE = 'This is a recorded run, and no AI model is connected to it. The README says how to start a live one.'
call = async (url, options) => {
  const [, name, rest = '', query = ''] = url.match(/^\/api\/([\w-]+)(?:\/([^?]+))?(?:\?(.*))?$/), asked = new URLSearchParams(query), body = JSON.parse(options?.body || '{}')
  if (!options) switch (name) {
    case 'desk': return desk()
    case 'me': return me(asked.get('as'))
    case 'answer': return told((await file(rest + '.json'))[state(rest)], rest).detail
    case 'trace': return file(rest + '-trace.json')
    case 'record': return file(`record-${asked.get('library') || 'langchain'}.json`)
  }
  else switch (name) {
    case 'approve': await decide('approved', +rest, body.message); return {approval: 'approved'}
    case 'decline': await decide('declined', +rest); return {ok: true}
    case 'undo': await decide('waiting', +rest); return {approval: 'waiting'}
    case 'approve-quiet': return {approved: 0}  // nothing in this recording was repaired by lookup
    case 'by-hand': if (!body.right) refuse(LIVE); decided[rest] = {what: 'right', at: new Date().toISOString()}; past.push({id: rest, ...decided[rest]}); keep(); return {ok: true}
    case 'start-over': decided = {}; past = []; seen = {}; collected = {}; keep(); return {ok: true}
  }
  refuse(LIVE)
}
/* The file for the helpdesk */
document.addEventListener('click', async event => {
  if (!event.target.closest?.('a[href="/api/outbox.csv"]')) return
  event.preventDefault()
  const all = await file('desk.json'), rows = all.order.flatMap(id => told(all.states[id][state(id)], id, number(all, id)).file).sort((a, b) => a.number - b.number), heads = ['number', 'person', 'question', 'message', 'approved', 'repair', 'collected']
  const cell = text => /[",\n]/.test(text = String(text ?? '')) ? `"${text.replaceAll('"', '""')}"` : text
  for (const row of rows) collected[row.repair] ||= new Date().toISOString()
  keep()
  const link = document.createElement('a'); link.download = 'corrections.csv'
  link.href = URL.createObjectURL(new Blob(['\ufeff' + [heads, ...rows.map(r => heads.map(h => r[h]))].map(r => r.map(cell).join(',')).join('\r\n') + '\r\n'], {type: 'text/csv'})); link.click()
})
})()
