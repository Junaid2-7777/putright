/* The recorded run without a server. Each reply was written beforehand by the program itself, one for every way a visitor can take with an answer (see site.py).
   This file remembers the way in this browser and picks the reply. What the visitor typed, and the time of each click, are put in where the program would write them. */
;(() => {  // its names are its own, because every page has a script beside it
const KEEP = 'putright-recording', files = new Map(), started = new Date().toISOString()
/* decided: {answer: [{what, at, repair, ...what was typed}]}, the way it went. undone: repairs whose approval was taken back. seen, collected: when a letter was read, or went into the file.
   objections: {repair: what a customer wrote}. asked: questions of the visitor. lessons: what the desk decided, as the agent would read it. log: what happened, oldest first */
const fresh = () => ({decided: {}, undone: [], seen: {}, collected: {}, objections: {}, asked: [], lessons: [], forgotten: [], log: []})
let mine = fresh(), forgets = false
/* Read again before every reply, because another tab may have decided something. What was decided on an older recording is dropped. */
function recall(all) {
  let text
  try { text = localStorage.getItem(KEEP) } catch { forgets = true; return }  // no storage, so the decisions last until the page is left
  if (forgets) return
  let there = {}
  try { there = JSON.parse(text) || {} } catch { /* nothing that this file wrote */ }
  mine = there.of === all.of ? {...fresh(), ...there} : fresh()
}
const keep = all => { try { localStorage.setItem(KEEP, JSON.stringify({...mine, of: all.of})) } catch { forgets = true } }
function file(name) {
  if (!files.has(name)) files.set(name, fetch('/data/' + name).then(r => { if (!r.ok) throw Object.assign(new Error('That was not found.'), {status: 404}); return r.json() }).catch(e => { files.delete(name); throw e }))
  return files.get(name)
}
const now = () => new Date().toISOString()
const refuse = (why, warnings, status = 409) => { throw Object.assign(new Error(why), {status, warnings}) }
const LIVE = 'This is a recorded run, and no AI model is connected to it. The README says how to start a live one.'
const ONLY_NOTES = 'This is a recorded run. It can only play back the notes it was recorded with.', ONLY_QUESTIONS = 'This is a recorded run. It can only answer the questions it was recorded with.'

/* States */
const wayOf = steps => steps.map(s => s.what).join('/') || 'waiting', steps = id => mine.decided[id] || [], state = id => wayOf(steps(id))
/* The new value out of the old one. site.py writes down only what differs */
function changed(old, by) {
  if (!by) return old
  if ('=' in by) return by['=']
  if (Array.isArray(old)) return Array.from({length: by.n}, (_, i) => changed(old[i], by.at[i]))
  const out = {...old}
  for (const gone of by.out || []) delete out[gone]
  for (const [key, how] of Object.entries(by.at)) out[key] = changed(out[key], how)
  return out
}
const reply = (states, way) => way === 'waiting' ? states.waiting : changed(reply(states, way.includes('/') ? way.slice(0, way.lastIndexOf('/')) : 'waiting'), states[way])
/* Letters are numbered in the order in which they were sent. Both decisions of a way may have sent one */
function letterNumber(all, id, n) {
  const sent = Object.entries(mine.decided).flatMap(([a, way]) => way.map((s, i) => ({a, i, at: s.at})).filter(({i}) => JSON.stringify(reply(all.states[a], wayOf(way.slice(0, i + 1))).file).includes(`"@n${i}"`)))
  return all.letters + sent.sort((x, y) => x.at < y.at ? -1 : x.at > y.at ? 1 : 0).findIndex(s => s.a === id && s.i === n) + 1
}
const escaped = text => JSON.stringify(text).slice(1, -1)
/* The marks of site.py: the time of each decision, the number of its letter, and what was typed */
function filled(value, way, number = () => 0) {
  let text = JSON.stringify(value)
  way.forEach((s, n) => { text = text.replaceAll(`"@${n}"`, JSON.stringify(s.at)).replaceAll(`"@n${n}"`, () => number(n)) })
  const typed = way.findLast(s => s.text)?.text, reason = way.findLast(s => s.what === 'declined')?.reason
  if (typed) text = text.replaceAll('@text', () => escaped(typed))
  return JSON.parse(reason ? text.replaceAll('@reason', () => escaped(reason)) : text.replaceAll(': @reason', '.').replaceAll('@reason', ''))
}
const objectionsTo = id => Object.values(mine.objections).filter(o => o.answer === id), open = o => o.state === 'open'
/* What the program would say about one answer now, with the names, the wording and the objections of this visitor */
function told(all, id, states) {
  const way = steps(id), copy = filled(reply(states, state(id)), way, n => letterNumber(all, id, n)), objected = objectionsTo(id).some(open)
  for (const r of [...(copy.rows || []), ...(copy.detail?.repairs || []), ...(copy.mine || []).flatMap(a => [...a.corrections, ...(a.quiet ? [a.quiet] : [])]), ...(copy.file || [])]) {
    const repair = r.repair ?? r.id, decision = way.find(s => s.repair === repair && s.what !== 'right' && !s.note), about = objected ? [all.says.objected] : []
    if (mine.undone.includes(repair)) { if (r.proof) r.proof.undone = true; about.push(all.says.undone) }
    if (r.approval === 'waiting' && r.flags && about.length) { r.flags = [...r.flags, ...about]; if (r.together) r.together = false }
    if (r.sent) r.seen ||= mine.seen[repair] || null
    if ('collected' in r) r.collected ||= mine.collected[repair] || null
    if (r.undo && mine.collected[repair]) r.undo = false
    if ('seen' in r && r.repair) { r.seen ||= mine.seen[repair] || null; r.objection = objection(mine.objections[repair]) }
    if (decision?.by && 'decided_by' in r) r.decided_by = decision.by
    if (r.proof?.declined_because === '') delete r.proof.declined_because
    if (!decision?.words) continue
    if (r.new_answer) r.new_answer = inside(r.message, r.new_answer, decision.words)
    if (r.message) r.message = decision.words
    if (r.proof) r.proof.edited = true
  }
  const last = way.at(-1)
  if (last?.words && last.what === 'approved' && copy.detail) copy.detail.body = last.words
  return copy
}
const objection = o => o ? {note: o.reason, asked: o.asked, state: o.state, said: o.said, reply: o.reply, replied: o.replied} : null
/* The answer within a letter that a person worded anew, for the bot and for what the agent learns. The frame around it is ours */
function inside(letter, answer, words) {
  const at = letter.indexOf(answer), after = letter.slice(at + answer.length, at + answer.length + 20)
  if (at < 0) return words
  const from = words.startsWith(letter.slice(0, at)) ? at : words.indexOf('\n\n') + 2, to = after ? words.indexOf(after, from) : -1
  return words.slice(from, to < 0 ? words.length : to)
}

/* What a person may change in a message. These are the rules of edited.py: the words, but no number and no quoted line */
const MONTH = '(?:January|February|March|April|May|June|July|August|September|October|November|December)', SPAN = '(?:second|minute|hour|day|week|month|year)'
const IN_WORDS = 'two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred|thousand|lakh|million|crore|billion|dozen|half|twice|double|unlimited'
const NUMBER = new RegExp(`${MONTH}(?= \\d)|(?<=\\d )${MONTH}\\b|(?:[$€£₹]|\\bRs\\.? ?)?\\d[\\d,.]*(?:\\s?(?:%|million|billion|thousand|lakhs?|crores?|[KMGT]i?B|[KM])(?!\\w))?(?:[ -]${SPAN}s?\\b)?|\\b(?:per|an?|every|each)[ -]${SPAN}\\b|\\b(?:${IN_WORDS})\\b`, 'gi')
const QUOTED = /^(?:>|(?:The page|Before that)\b.*:$)/
const quoted = message => message.split('\n').filter(line => QUOTED.test(line)).map(line => line.trim()).join('\n'), ownWords = message => message.split('\n').filter(line => !QUOTED.test(line)).join('\n')
const TOLD = /On \d{1,2} \w+ \d{4} (?:I|we) (?:told|answered) you\b[^"\n]*: "([^"\n]*)" ?/g, oldWords = message => [...message.matchAll(TOLD)].map(m => m[1]).join('\n')
const numbers = message => (ownWords(message).match(NUMBER) || []).map(found => {
  const words = found.replace(/[.,\s]+$/, '')
  return {words, key: words.toLowerCase().replace(/^(?:per|an?|every|each)[ -]|[,\s-]/g, '').replace(new RegExp(`(${SPAN})s$`), '$1')}
})
/* What is in a more often than in b */
const more = (a, b) => { const count = (all, key) => all.filter(n => n.key === key).length; return [...new Map(a.filter(n => count(a, n.key) > count(b, n.key)).map(n => [n.key, n.words])).values()].join(', ') }
function moved(before, after) {
  if (quoted(before) !== quoted(after)) return 'The wording may be changed, but the lines from the page must stay exactly as they were published.'
  if (oldWords(before) !== oldWords(after)) return 'The wording may be changed, but the old answer has to be quoted as it was.'
  const had = numbers(before), has = numbers(after), gone = more(had, has), added = more(has, had)
  if (gone) return `You took out ${gone}. You may change the words around a number, but the number has to stay.`
  if (added) return `You added ${added}. You may change the words, but no number may be added.`
  return had.some((n, i) => n.key !== has[i].key) ? 'The numbers have to stay in their order, or one may end up beside the wrong thing.' : ''
}
/* A running copy reads the new words with the whole gate. Without a program, these three catch what turns a sentence around: a denial, another plan, another thing that is counted */
const DENIES = /\b(?:not|no|never|none|neither|nor|without|nothing|nobody|cannot|unless|except)\b|n['’]t\b/gi
const found = (message, pattern, key) => [...ownWords(message).matchAll(pattern)].map(m => ({words: m[0], key: key(m)}))
function turned(before, after, names) {
  const denials = text => found(text, DENIES, () => 'no'), plans = text => names.plans.length ? found(text, new RegExp(`\\b(?:${names.plans.join('|')})\\b`, 'g'), m => m[0]) : []
  const counted = text => Object.entries(names.counted).flatMap(([thing, words]) => found(text, new RegExp(`\\b(?:${words})\\b`, 'gi'), () => thing))
  const a = denials(before), b = denials(after), new_ = kind => more(kind(after), kind(before)), another = [...new Set([new_(plans), new_(counted)])].filter(Boolean).join(', ')
  if (a.length !== b.length) return `You ${a.length > b.length ? 'took out' : 'added'} “${[...(a.length > b.length ? a : b)].at(-1).words}”, and that can turn a sentence around. You may change the words, but not what they deny.`
  return another ? `You added ${another}. You may change the words, but not which plan or which limit they are about.` : ''
}
function signed(message) {
  const said = message.replace(/\b(I|[Ww]e|A program) compared every\b/g, (_, who) => `Before a person changed the wording of this message, ${who === 'A program' ? 'a program' : who} compared every`)
    .replaceAll(', a second AI model read it for missing conditions, and a person approved this message.', ', and a second AI model read it for missing conditions. The person who changed it approved it as it is now.')
  return said !== message ? said : message.trimEnd() + '\n\nA person changed the wording of this message.'
}
/* What stands against a text that a visitor wrote. A running copy holds it against the whole gate, this against the lines of the day's pages near it */
function doubts(text, question, near, decides = []) {
  const there = numbers([...near, question].join('\n').replaceAll('>', '')), out = [], had = new Set(there.map(n => n.key)), denies = said => said.search(DENIES) >= 0
  const strange = [...new Map(numbers(text).filter(n => !had.has(n.key)).map(n => [n.key, n.words])).values()]
  if (strange.length) out.push(`no line I compared it with says ${strange.map(n => `“${n}”`).join(' or ')}`)
  const words = said => new Set(said.toLowerCase().match(/[a-z]{4,}/g) || [])
  for (const line of decides) for (const sentence of text.split(/(?<=[.!?])\s+|\n+/)) {
    const line_ = words(line)
    if (denies(sentence) !== denies(line) && [...words(sentence)].filter(w => line_.has(w)).length > 2) { out.push(`the page seems to say the opposite: “${line}”`); break }
  }
  return out
}
const look = (body, question, near, decides) => { const against = body.anyway ? [] : doubts(body.text, question, near, decides); if (against.length) refuse(`Please look at this once more: ${against.join('; ')}. If you know that it is right, send it anyway.`, against) }

/* Decisions */
const byName = (text, by) => by ? text.replace(/^(?:A person|The operator)\b/, by[0].toUpperCase() + by.slice(1)) : text
const note = (kind, text, answer, by = '', at = now()) => mine.log.push({at, kind, answer, text: byName(text, by)})
const signature = by => { const name = (by || '').split(/\s+/).filter(Boolean).join(' ').slice(0, 80); return /^(?:putright|the recording script)$/i.test(name) ? '' : name }
/* One more step on the way of an answer, if the program knows the state that it leads to */
function go(all, id, step, impossible) {
  const way = [...steps(id), {...step, by: signature(step.by), at: now()}], small = all.states[id]
  if (!small[wayOf(way)]) refuse(impossible)
  mine.decided[id] = way
  const next = filled(reply(small, wayOf(way)), way, n => letterNumber(all, id, n)), last = way.at(-1)
  last.repair ??= next.rows.at(-1)?.id
  for (const e of next.log) note(e.kind, e.text, id, last.by, last.at)
  for (const l of next.learned) if (l.said) mine.lessons.push({...l, id: Date.parse(last.at) + mine.lessons.length, at: last.at, answer: id, by: last.by})
  keep(all)
  return next
}
const withCard = (all, repair) => all.order.find(a => told(all, a, all.states[a]).rows.some(r => r.id === repair)) || refuse('There is no repair with this number.', undefined, 404)
async function approve(all, repair, body) {
  const id = withCard(all, repair), card = told(all, id, (await file(id + '.json')).states).detail.repairs.find(r => r.id === repair)
  if (card.approval !== 'waiting') return
  let words = body.message?.replaceAll('\r\n', '\n') ?? card.message
  if (words === card.message) return void go(all, id, {what: 'approved', repair, by: body.by}, 'There is nothing to approve here yet. Write the answer yourself, or send this back with a note.')
  if (words.length > 6000) refuse('Please keep it under 6,000 letters.')
  const why = moved(card.message, words) || turned(card.message, words, all.names)
  if (why) refuse(why, undefined, 400)
  const was = reply(all.states[id], state(id) === 'waiting' ? 'approved' : state(id) + '/approved').file?.find(r => r.repair === repair)?.new_answer || ''
  words = signed(words)
  go(all, id, {what: 'approved', repair, by: body.by, words}, 'This can no longer be approved.')
  const sentences = text => text.trim().split(/(?<=[.!?])\s+|\n+/), old = sentences(was), put = sentences(inside(card.message, was, words)), said = was ? put.filter(s => !old.includes(s)).join(' ') : ''
  if (said) mine.lessons.push({id: Date.now() + mine.lessons.length, at: now(), kind: 'reworded', answer: id, given: old.filter(s => !put.includes(s)).join(' '), said, by: signature(body.by)})
  keep(all)
}
const settled = id => { const last = steps(id).at(-1); for (const o of objectionsTo(id).filter(open)) Object.assign(o, {state: 'corrected', replied: last.at, was: o.said, said: ''}) }
/* The last decision about an answer, or the reply to a question, never happened. key: the number of a repair, an answer or a question */
function undo(all, key) {
  const asked = [...mine.asked, ...Object.values(mine.objections)].find(q => q.id === key)
  if (asked) {
    if (!['replied', 'closed'].includes(asked.state)) refuse('This can no longer be undone.')
    note('undone', 'A person took a reply back.', asked.answer || asked.id)
    Object.assign(asked, {state: 'open', reply: null, replied: null, said: asked.was ?? asked.said}); return keep(all)
  }
  const id = all.states[key] ? key : withCard(all, +key), last = steps(id).at(-1)
  if (!last || last.note || mine.collected[last.repair]) refuse('This can no longer be undone.')
  mine.decided[id].pop()
  if (!steps(id).length) delete mine.decided[id]
  if (last.what === 'approved') { mine.undone.push(last.repair); note('undone', 'A person took an approval back. No bot and no file had collected it.', id) }
  if (last.what === 'right' || last.what === 'written') note('undone', 'A person took this decision back.', id)
  for (const o of objectionsTo(id)) if (o.state === 'corrected' && o.replied === last.at) Object.assign(o, {state: 'open', replied: null, said: o.was})
  mine.lessons = mine.lessons.filter(l => l.answer !== id || l.at < last.at)
  delete mine.seen[last.repair]; keep(all)
}
/* A prepared note, and how long the agent really took with it */
function send(all, id, kind, word, text, by) {
  const n = (all[kind][id] || []).findIndex(p => p.note === text.trim())
  if (n < 0 || steps(id).length) refuse(ONLY_NOTES)
  return go(all, id, {what: `${word}:${n}`, note: text.trim(), by}, ONLY_NOTES) && all[kind][id][n].seconds
}

/* Questions of the visitor, and what they object to */
const question = async key => { const q = mine.asked.find(q => q.id === key); return q && {q, was: (await file('asked.json'))[q.n]} }
const times = q => [{at: q.asked}, {at: q.replied, text: q.reply}]
// Each question was recorded once, under one name. Here it belongs to the visitor as whom it was asked
const theirs = (row, q) => ({...row, person: q.who})
const place = (value, was, q) => JSON.parse(JSON.stringify(filled(value, times(q))).replaceAll(JSON.stringify(was.id), JSON.stringify(q.id)))
async function settle(all, key, body, closes) {
  const asked = await question(key), o = Object.values(mine.objections).find(o => o.id === key), it = asked?.q || o
  if (it?.state !== 'open') refuse(closes ? 'This is not open any more.' : 'This question is not waiting for an answer.')
  const by = signature(body.by)
  if (o) {
    const replaced = told(all, o.answer, all.states[o.answer]).rows.some(r => r.id > o.repair && r.approval === 'approved'), says = all.says
    Object.assign(o, {was: o.said}, closes ? {state: 'closed', said: replaced ? says.replaced : says.stays} : {state: 'replied', reply: body.text.trim(), replied: now(), said: ''})
    note(closes ? 'closed' : 'replied', closes ? replaced ? says.closed_replaced : says.closed_objection : says.replied_objection, o.answer, by)
  } else {
    if (!closes) look(body, asked.was.question, asked.was.near)
    Object.assign(asked.q, closes ? {state: 'closed', replied: now()} : {state: 'replied', reply: body.text.trim(), replied: now()})
    note(closes ? 'closed' : 'replied', closes ? all.says.closed_question : all.says.replied_question, key, by)
    if (!closes) mine.lessons.push({id: Date.now() + mine.lessons.length, at: now(), kind: 'written', answer: key, given: '', said: body.text.trim(), by})
  }
  keep(all); return {ok: true}
}

/* What the pages read */
async function desk(all) {
  const parts = all.order.map(id => told(all, id, all.states[id])), who = {}, last = all.desk.events[0]?.id || 0
  const made = Object.fromEntries(Object.values(mine.decided).flat().map(s => [s.repair, s.at])), when = r => r.id > all.repairs ? made[r.id] || '' : ''  // a new one has a number by its answer, and its place by its time
  const list = parts.flatMap(p => p.rows).sort((a, b) => when(a) < when(b) ? -1 : when(a) > when(b) ? 1 : a.id - b.id).map(r => ({...r, who: who[r.person] ??= Object.keys(who).length})), all_ = parts.flatMap(p => p.file), out = all_.filter(r => r.holds)
  const read = parts.flatMap(p => p.read).sort((a, b) => all.reading.indexOf(a.answer) - all.reading.indexOf(b.answer)), news = mine.log.map((e, n) => ({...e, id: last + n + 1})).reverse()
  const asked = mine.asked.some(open) ? await file('asked.json') : [], questions = [...mine.asked.filter(q => open(q) && asked[q.n].desk).map(q => theirs(place(asked[q.n].desk, asked[q.n], q), q)), ...Object.values(mine.objections).filter(open).map(({was, said, state, reply, replied, ...row}) => row)]
  return {...all.desk, events: [...news, ...all.desk.events].slice(0, 12), cells: parts.map(p => p.cell), repairs: list, to_read: read, pending: parts.flatMap(p => p.pending), questions: [...all.desk.questions, ...questions].sort((a, b) => a.asked < b.asked ? -1 : 1),
    file: out.length, file_new: out.filter(r => !r.collected).length, held_back: all_.length - out.length, ...(forgets ? {forgets} : {})}
}
async function me(all, name) {
  const who = Object.hasOwn(all.people, name) ? name : all.first, id = all.people[who], {states} = await file(id + '.json'), asked = mine.asked.length ? await file('asked.json') : []
  const answers = told(all, id, states).mine, unread = answers.flatMap(a => a.corrections).filter(c => !c.seen)
  for (const c of unread) mine.seen[c.repair] = now()
  if (unread.length) keep(all)
  const now_ = mine.asked.filter(q => q.who === who).map(q => { const was = asked[q.n], part = q.state === 'replied' ? {answer: was.replied} : q.state === 'closed' && was.closed ? {waiting: was.closed} : was; return {answer: part.answer && place(part.answer, was, q), waiting: part.waiting && place(part.waiting, was, q)} })
  return {...all.me, who, answers: [...answers, ...now_.map(q => q.answer).filter(Boolean)], waiting: [...all.me.waiting, ...now_.map(q => q.waiting).filter(Boolean)], ...(forgets ? {forgets} : {})}
}
const twins = (all, repair) => { const r = told(all, withCard(all, repair), all.states[withCard(all, repair)]).rows.find(r => r.id === repair); return [{id: r.id, answer: r.answer, person: r.person, answered: r.answered, action: r.action, action_reason: r.action_reason}] }
async function object(all, repair, body) {
  if ((body.note || '').trim().length < 3) refuse('Write a few words about what is wrong.', undefined, 422)
  if (mine.objections[repair] && open(mine.objections[repair])) refuse('A person at the desk already has your note on this correction.')
  for (const id of all.order) {
    const {detail, mine: letters} = told(all, id, (await file(id + '.json')).states), sent = detail.repairs.find(r => r.id === repair && r.sent)
    if (!sent || !letters.some(a => a.corrections.some(c => c.repair === repair))) continue
    mine.objections[repair] = {id: `objection-${repair}-${Date.now()}`, kind: 'objection', person: detail.person, question: detail.question, asked: now(), version: sent.after_release, why: '', reason: body.note.trim(), steps: 0, answer: id, repair, state: 'open', said: all.says.note, reply: null, replied: null}
    note('objection', all.says.objection, id); keep(all); return {ok: true}
  }
  refuse('That correction was not found.', undefined, 404)
}

call = async (url, options) => {
  const [path, query = ''] = url.split('?'), [, name, rest = '', more_ = ''] = path.match(/^\/api\/([\w-]+)(?:\/([^/]+))?(?:\/([^/]+))?$/) || refuse('That was not found.', undefined, 404), asked = new URLSearchParams(query), body = JSON.parse(options?.body || '{}')
  if (!options && name === 'story') return file('story.json')  // these two are also read on pages that need nothing of the desk
  if (!options && name === 'record') return file(`record-${asked.get('library') || 'langchain'}.json`)
  const all = await file('desk.json'); recall(all)
  if (!options) switch (name) {
    case 'desk': return desk(all)
    case 'me': return me(all, asked.get('as'))
    case 'answer': return told(all, rest, (await file(rest + '.json')).states).detail
    case 'trace': { const runs = (await file(rest + '-trace.json')), noted = steps(rest).some(s => s.note) ? JSON.stringify((await call('/api/answer/' + rest)).repairs.map(r => r.proof.trace)) : ''; return runs.filter(r => !r.prepared || noted.includes(r.id)) }
    case 'twins': return twins(all, +rest)
    case 'lessons': return [...all.lessons, ...mine.lessons].filter(l => !mine.forgotten.includes(l.id)).reverse()
    case 'question': {
      const it = await question(rest), o = Object.values(mine.objections).find(o => o.id === rest)
      if (it?.was.whole) return {...theirs(place(it.was.whole, it.was, it.q), it.q), state: it.q.state, reply: it.q.reply ?? null, replied: it.q.replied ?? null}
      return o ? {...o, steps: []} : refuse('That was not found.', undefined, 404)
    }
  }
  else switch (name) {
    case 'approve': await approve(all, +rest, body); return {approval: 'approved', answers: 1}
    case 'decline': { const id = withCard(all, +rest); if (told(all, id, all.states[id]).rows.find(r => r.id === +rest).approval === 'waiting') go(all, id, {what: 'declined', repair: +rest, reason: (body.reason || '').trim(), by: body.by}, 'This can no longer be declined.'); return {ok: true, answers: 1} }
    case 'undo': undo(all, rest); return {approval: 'waiting', answers: 1}
    case 'approve-quiet': {
      const quiet = all.order.flatMap(id => told(all, id, all.states[id]).rows).filter(r => r.together && (!body.repairs || body.repairs.includes(r.id))).sort((a, b) => a.id - b.id)
      for (const r of quiet) await approve(all, r.id, {by: body.by})
      return {approved: quiet.length}
    }
    case 'by-hand': {
      if (body.right) { go(all, rest, {what: 'right', by: body.by}, 'This answer is not waiting for you to read it.'); return {ok: true, answers: 1} }
      if ((body.note || '').trim().length < 3) refuse('Write what is wrong with it, so the agent knows what to look for.', undefined, 422)
      return {ok: true, answers: 1, seconds: send(all, rest, 'wrong', 'wrong', body.note, body.by)}
    }
    case 'again': return {ok: true, seconds: send(all, withCard(all, +rest), 'notes', 'again', body.note || '', body.by)}
    case 'write': {
      const {near, decides} = await file(rest + '.json'), next = all.states[rest]?.[state(rest) === 'waiting' ? 'written' : state(rest) + '/written'], here = next && told(all, rest, all.states[rest]), nothing = 'Nothing is open about this answer.'
      if (!next || !(here.read.length || here.pending.length || here.rows.some(r => r.approval === 'waiting') || objectionsTo(rest).some(open))) refuse(nothing)
      if ((body.text || '').trim().length < 3) refuse('Write a few words.', undefined, 422)
      look(body, (here.rows[0] || here.read[0] || here.pending[0])?.question || '', near, decides)
      const made = go(all, rest, {what: 'written', text: body.text.trim(), by: body.by}, nothing), row = made.rows.at(-1)
      settled(rest); keep(all); return {ok: true, repair: row.id, answers: 1, action: row.action}
    }
    case 'reply': case 'close': return settle(all, rest, body, name === 'close')
    case 'ask': {
      const list = await file('asked.json'), n = list.findIndex(q => q.question === (body.question || '').trim())
      if (n < 0) refuse(ONLY_QUESTIONS)
      const id = list[n].id + (mine.asked.filter(q => q.n === n).length || ''), q = {id, n, who: Object.hasOwn(all.people, body.as) ? body.as : all.first, asked: now(), state: list[n].desk ? 'open' : 'answered'}
      mine.asked.push(q); for (const e of list[n].log) note(e.kind, e.text, id)
      keep(all); return {id}
    }
    case 'object': return object(all, +rest, body)
    case 'lessons': if (more_ !== 'forget') break; mine.forgotten.push(+rest); keep(all); return {ok: true}
    case 'start-over': mine = fresh(); keep(all); return {ok: true}
  }
  refuse(LIVE)
}

/* The file for the helpdesk */
document.addEventListener('click', async event => {
  if (!event.target.closest?.('a[href="/api/outbox.csv"]')) return
  event.preventDefault()
  const all = await file('desk.json'); recall(all)
  const rows = all.order.flatMap(id => told(all, id, all.states[id]).file).filter(r => r.holds).sort((a, b) => a.number - b.number), heads = ['number', 'person', 'question', 'message', 'approved', 'repair', 'collected', 'send', 'kind', 'old_answer', 'new_answer', 'part', 'lines', 'page', 'release', 'sent_by', 'ticket']
  const plain = text => /^\s*[=+\-@＝＋－＠]/.test(text) ? `'${text}` : text, cell = text => /[",\n]/.test(text = plain(String(text ?? ''))) ? `"${text.replaceAll('"', '""')}"` : text  // a spreadsheet would run a cell that starts like a formula
  for (const row of rows) mine.collected[row.repair] ||= now()
  keep(all)
  const link = document.createElement('a'); link.download = 'corrections.csv'
  link.href = URL.createObjectURL(new Blob(['\ufeff' + [heads, ...rows.map(r => ({...r, send: r.send ? 'yes' : 'no', lines: r.lines.join('\n')})).map(r => heads.map(h => r[h]))].map(r => r.map(cell).join(',')).join('\r\n') + '\r\n'], {type: 'text/csv'})); link.click()
})
})()
