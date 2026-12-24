/* The recorded run without a server. Each reply was written beforehand by the program itself, one for every decision a visitor can take on an answer. This file remembers the decisions in this browser and picks the reply. */
;(() => {  // its names are its own, because every page has a script beside it
const KEEP = 'putright-recording', files = new Map(), started = new Date().toISOString()
let decided = {}, past = [], seen = {}, collected = {}, forgets = false  // {answer: decision}, every decision in its order, and when the message of a repair was read or taken along
/* Read again before every reply, because another tab may have decided something. What was decided on an older recording is dropped. */
function recall(all) {
  let text
  try { text = localStorage.getItem(KEEP) } catch { forgets = true; return }  // no storage, so the decisions last until the page is left
  let there = {}
  try { there = JSON.parse(text) || {} } catch { /* nothing that this file wrote */ }
  if (forgets) return
  ({decided = {}, past = [], seen = {}, collected = {}} = there.of === all.of ? there : {})
}
const keep = all => { try { localStorage.setItem(KEEP, JSON.stringify({of: all.of, decided, past, seen, collected})) } catch { forgets = true } }
function file(name) {
  if (!files.has(name)) files.set(name, fetch('/data/' + name).then(r => { if (!r.ok) throw new Error('That was not found.'); return r.json() }).catch(e => { files.delete(name); throw e }))
  return files.get(name)
}
const refuse = why => { throw new Error(why) }
/* Messages are numbered in the order in which they were sent */
const number = (all, id) => all.number + Object.keys(decided).filter(a => all.states[a][state(a)].sent).indexOf(id) + 1
/* What the program would say about one answer now, with the time of the click and the wording of this visitor */
function told(reply, id, sent) {
  const mine = decided[id] || {}, undone = past.filter(p => p.what === 'undone').map(p => p.repair), copy = JSON.parse(JSON.stringify(reply).replaceAll('"@now"', JSON.stringify(mine.at || started)))
  for (const r of [...(copy.rows || []), ...(copy.detail?.repairs || []), ...(copy.mine || []).flatMap(a => [...a.corrections, ...(a.quiet ? [a.quiet] : [])]), ...(copy.file || [])]) {
    const repair = r.repair ?? r.id
    if (undone.includes(repair) && r.proof) r.proof.undone = true
    if (undone.includes(repair) && r.approval === 'waiting') { r.flags = [...r.flags, 'You took an approval of this back.']; if (r.together) r.together = false }
    if (r.sent) r.seen ||= seen[repair] || null
    if ('collected' in r) r.collected ||= collected[repair] || null
    if (repair !== mine.repair) continue
    if (mine.words && r.message) r.message = mine.words
    if (mine.words && r.proof) r.proof.edited = true
    if (r.number) r.number = sent; else if (r.sent && r.repair) r.id = sent
  }
  if (mine.words && copy.detail?.repairs.some(r => r.id === mine.repair && r.approval === 'approved')) copy.detail.body = mine.words
  return copy
}
/* What a person may change in a message. These are the rules of edited.py: the words, but no number and no quoted line */
const MONTH = '(?:January|February|March|April|May|June|July|August|September|October|November|December)', SPAN = '(?:second|minute|hour|day|week|month|year)'
const IN_WORDS = 'two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred|thousand|lakh|million|crore|billion|dozen|half|twice|double|unlimited'
const NUMBER = new RegExp(`${MONTH}(?= \\d)|(?<=\\d )${MONTH}\\b|(?:[$€£₹]|\\bRs\\.? ?)?\\d[\\d,.]*(?:\\s?(?:%|million|billion|thousand|lakhs?|crores?|[KMGT]i?B|[KM])(?!\\w))?(?:[ -]${SPAN}s?\\b)?|\\b(?:per|an?|every|each)[ -]${SPAN}\\b|\\b(?:${IN_WORDS})\\b`, 'gi')
const QUOTED = /^(?:>|(?:The page|Before that)\b.*:$)/
const quoted = message => message.split('\n').filter(line => QUOTED.test(line)).map(line => line.trim()).join('\n')
const TOLD = /On \d{1,2} \w+ \d{4} (?:I|we) (?:told|answered) you\b[^"\n]*: "([^"\n]*)" ?/g, oldWords = message => [...message.matchAll(TOLD)].map(m => m[1]).join('\n')
const numbers = message => (message.split('\n').filter(line => !QUOTED.test(line)).join('\n').match(NUMBER) || []).map(found => {
  const words = found.replace(/[.,\s]+$/, '')
  return {words, key: words.toLowerCase().replace(/^(?:per|an?|every|each)[ -]|[,\s-]/g, '').replace(new RegExp(`(${SPAN})s$`), '$1')}
})
function moved(before, now) {
  if (quoted(before) !== quoted(now)) return 'The wording may be changed, but the lines from the page must stay exactly as they were published.'
  if (oldWords(before) !== oldWords(now)) return 'The wording may be changed, but the old answer has to be quoted as it was.'
  const had = numbers(before), has = numbers(now), count = (all, key) => all.filter(n => n.key === key).length
  const more = (a, b) => [...new Map(a.filter(n => count(a, n.key) > count(b, n.key)).map(n => [n.key, n.words])).values()].join(', '), gone = more(had, has), added = more(has, had)
  if (gone) return `You took out ${gone}. You may change the words around a number, but the number has to stay.`
  if (added) return `You added ${added}. You may change the words, but no number may be added.`
  return had.some((n, i) => n.key !== has[i].key) ? 'The numbers have to stay in their order, or one may end up beside the wrong thing.' : ''
}
function signed(message) {
  const said = message.replace(/\b(I|[Ww]e|A program) compared every\b/g, (_, who) => `Before a person changed the wording of this message, ${who === 'A program' ? 'a program' : who} compared every`)
    .replaceAll(', a second AI model read it for missing conditions, and a person approved this message.', ', and a second AI model read it for missing conditions. The person who changed it approved it as it is now.')
  return said !== message ? said : message.trimEnd() + '\n\nA person changed the wording of this message.'
}
const state = id => decided[id]?.what || 'waiting'
async function desk() {
  const all = await file('desk.json'); recall(all)
  const parts = all.order.map(id => told(all.states[id][state(id)], id, number(all, id))), who = {}
  const list = parts.flatMap(p => p.rows).sort((a, b) => a.id - b.id).map(r => ({...r, who: who[r.person] ??= Object.keys(who).length})), out = parts.flatMap(p => p.file)
  const read = parts.flatMap(p => p.read).sort((a, b) => all.reading.indexOf(a.answer) - all.reading.indexOf(b.answer))
  const news = past.flatMap(p => p.what === 'undone' ? [{at: p.at, kind: 'undone', answer: p.id, text: 'A person took an approval back. No bot and no file had collected it.'}] : all.states[p.id][p.what].log.map(e => ({...e, at: p.at}))).map((e, n) => ({...e, id: all.desk.events[0].id + n + 1})).reverse()
  return {...all.desk, events: [...news, ...all.desk.events].slice(0, all.desk.events.length), cells: parts.map(p => p.cell), repairs: list, to_read: read, file: out.length, file_new: out.filter(r => !r.collected).length, ...(forgets ? {forgets} : {})}
}
async function me(name) {
  const all = await file('desk.json'), who = Object.hasOwn(all.people, name) ? name : all.first, id = all.people[who], replies = await file(id + '.json'); recall(all)
  const answers = told(replies[state(id)], id, number(all, id)).mine, unread = answers.flatMap(a => a.corrections).filter(c => !seen[c.repair])
  for (const c of unread) seen[c.repair] = new Date().toISOString()
  if (unread.length) keep(all)
  return {...all.me, answers, who, ...(forgets ? {forgets} : {})}
}
async function decide(what, repair, words) {
  const all = await file('desk.json'), id = all.order.find(a => all.states[a].waiting.rows.some(r => r.id === repair)) || refuse('That was not found.')
  const row = (await file(id + '.json')).waiting.detail.repairs.find(r => r.id === repair); recall(all)
  if (what === 'waiting') {
    if (!['approved', 'declined'].includes(state(id)) || collected[repair]) refuse('This can no longer be undone.')
    if (state(id) === 'approved') past.push({id, repair, what: 'undone', at: new Date().toISOString()})
    delete decided[id]; delete seen[repair]; return keep(all)
  }
  if (state(id) !== 'waiting') return
  words = words?.replaceAll('\r\n', '\n') ?? row.message
  if (what === 'approved' && words !== row.message) {
    if (words.length > 6000) refuse('Please keep it under 6,000 letters.')
    const why = moved(row.message, words)
    if (why) refuse(why)
    words = signed(words)
  }
  decided[id] = {what, repair, at: new Date().toISOString(), ...(words !== row.message ? {words} : {})}; past.push({id, what, at: decided[id].at}); keep(all)
}
const LIVE = 'This is a recorded run, and no AI model is connected to it. The README says how to start a live one.'
call = async (url, options) => {
  if (!options && url === '/api/story') return file('story.json')  // these two are also read on pages that need nothing of the desk
  if (!options && url.startsWith('/api/record')) return file(`record-${new URLSearchParams(url.split('?')[1]).get('library') || 'langchain'}.json`)
  const all = await file('desk.json')
  const [, name, rest = '', query = ''] = url.match(/^\/api\/([\w-]+)(?:\/([^?]+))?(?:\?(.*))?$/), asked = new URLSearchParams(query), body = JSON.parse(options?.body || '{}')
  if (!options) switch (name) {
    case 'desk': return desk()
    case 'me': return me(asked.get('as'))
    case 'answer': { const replies = await file(rest + '.json'); recall(all); return told(replies[state(rest)], rest).detail }
    case 'trace': return file(rest + '-trace.json')
  }
  else switch (name) {
    case 'approve': await decide('approved', +rest, body.message); return {approval: 'approved', answers: 1}
    case 'decline': await decide('declined', +rest); return {ok: true, answers: 1}
    case 'undo': await decide('waiting', +rest); return {approval: 'waiting', answers: 1}
    case 'approve-quiet': {
      recall(all); const quiet = all.order.flatMap(id => told(all.states[id][state(id)], id).rows).filter(r => r.together && (!body.repairs || body.repairs.includes(r.id))).sort((a, b) => a.id - b.id)
      for (const r of quiet) await decide('approved', r.id)
      return {approved: quiet.length}
    }
    case 'by-hand': if (!body.right) refuse(LIVE); recall(all); decided[rest] = {what: 'right', at: new Date().toISOString()}; past.push({id: rest, ...decided[rest]}); keep(all); return {ok: true, answers: 1}
    case 'start-over': decided = {}; past = []; seen = {}; collected = {}; keep(all); return {ok: true}
  }
  refuse(LIVE)
}
/* The file for the helpdesk */
document.addEventListener('click', async event => {
  if (!event.target.closest?.('a[href="/api/outbox.csv"]')) return
  event.preventDefault()
  const all = await file('desk.json'); recall(all)
  const rows = all.order.flatMap(id => told(all.states[id][state(id)], id, number(all, id)).file).sort((a, b) => a.number - b.number), heads = ['number', 'person', 'question', 'message', 'approved', 'repair', 'collected', 'send', 'kind', 'old_answer', 'new_answer', 'part', 'lines', 'page', 'release', 'sent_by']
  const cell = text => /[",\n]/.test(text = String(text ?? '')) ? `"${text.replaceAll('"', '""')}"` : text
  for (const row of rows) collected[row.repair] ||= new Date().toISOString()
  keep(all)
  const link = document.createElement('a'); link.download = 'corrections.csv'
  link.href = URL.createObjectURL(new Blob(['\ufeff' + [heads, ...rows.map(r => ({...r, send: r.send ? 'yes' : 'no', lines: r.lines.join('\n')})).map(r => heads.map(h => r[h]))].map(r => r.map(cell).join(',')).join('\r\n') + '\r\n'], {type: 'text/csv'})); link.click()
})
})()
