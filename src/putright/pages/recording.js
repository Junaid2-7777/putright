/* The recorded run without a server. Each reply was written beforehand by the program itself, one for every way a visitor can take with an answer (see site.py).
   This file remembers the way in this browser and picks the reply. What the visitor typed, and the times of what they did, are put in where the program would write them: see now(). */
;(() => {  // its names are its own, because every page has a script beside it
const KEEP = 'putright-recording', files = new Map()
/* decided: {answer: [{what, at, repair, ...what was typed}]}, the way it went. undone: repairs whose approval was taken back. seen, collected: when a letter was read, or went into the file.
   objections: {repair: what a customer wrote}. asked: questions of the visitor. lessons: what the desk decided, as the agent would read it. log: what happened, oldest first.
   done: how many things have been done here, for the clock */
const fresh = () => ({decided: {}, undone: [], seen: {}, collected: {}, objections: {}, asked: [], lessons: [], forgotten: [], log: [], done: 0})
let mine = fresh(), forgets = false, stopped = 0  // stopped: when the last thing in the recording happened
/* Read again before every reply, because another tab may have decided something. What was decided on an older recording is dropped. */
function recall(all) {
  const {day, events} = all.desk, last = events[0]?.at || ''
  stopped = Date.parse(last.startsWith(day) ? last : day + 'T09:00:00Z')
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
/* The recording stands on the day of its newest pages, and what a visitor does is done on that day, as in the program: Copy in site.py has such a clock too.
   With the date of today, their question would stand among cards of another year. The clock moves on by a second with each thing done,
   so everything keeps its order and comes after what was recorded, whenever the visitor comes back. */
const now = () => new Date(stopped + ++mine.done * 1000).toISOString()
const refuse = (why, warnings, status = 409, more = {}) => { throw Object.assign(new Error(why), {status, warnings, ...more}) }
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
    if (r.new_answer) r.new_answer = decision.answer ?? inside(r.message, r.new_answer, decision.words)  // a row of the file holds no letter if nobody gets one, so the answer was cut out when the words were changed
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
/* The few words that turn a sentence around while every number stands: a denial, another user, another bound, a price, another time, another plan. A running copy lets the whole gate read the new words first */
const DENIES = /\b(?:not|no|never|none|neither|nor|without|nothing|nobody|cannot|unless|except|lacks?|loses?|lost)\b|n['’]t\b/gi
const TURNS = new RegExp(`\\b(?:anything but|far from|almost|nearly|hardly|barely|scarcely|rarely|seldom|den(?:y|ies|ied)|refused?|stop(?:s|ped)?|false|untrue)\\b|${DENIES.source}`, 'gi')
const WEAKENS = /\b(?:miss(?:es|ed|ing)? out|so[- ]called|(?:only|just) (?:some|certain))\b/gi  // counted apart, or one of these could stand in for a "no" that was taken out
const COSTS = /\b(?:pay(?:s|ing)?|buy(?:s|ing)?|costs?|charge[sd]?|billed|fees?)\b/i, MONEY = /[$€£₹]|\b(?:USD|EUR|GBP|INR|Rs)\b/i
const FIGURE = `(?=\\s+(?:[$€£₹]\\s?)?(?:\\d|(?:${IN_WORDS})\\b))`
const SIDES = Object.entries({
  'signed out': '\\b(?:unauthenticated|(?:not|never) (?:signed|logged) in|(?:signed|logged) out|anonymous(?:ly)?)\\b', 'signed in': '\\b(?:authenticated|(?:signed|logged) in)\\b',
  'at most': `\\b(?:up to|at most|no more than|not more than|a maximum of)${FIGURE}`, 'at least': `\\b(?:at least|no less than|no fewer than|a minimum of)${FIGURE}`,
  'more than': `\\b(?:more than|over|above|beyond)${FIGURE}`, 'fewer than': `\\b(?:fewer than|less than|under|below)${FIGURE}`,
}).map(([side, words]) => [side, new RegExp(words, 'gi')])
const USED_TO = /\bused\s+to\b/gi, PAST = /\b(?:was|were|had|said)\b/gi, IS_USED_TO = /\b((?:is|are|be|been|being|was|were|gets?|got)(?: (?:only|also|now|not|never|still|always|often|then|being|\w+ly))?)\s+used\s+to\b/gi  // "a token is used to sign in" says nothing of an earlier time
const TENSES = {now: /\b(?:is|are|has|have)\b/gi, then: /\b(?:was|were|had)\b|\bused\s+to\b/gi, later: /\b(?:will|shall|going to)\b/gi}
const RELY = ['Please do not rely on it.', 'Please do not rely on that part.']
function sides(text) {
  const found = new Map()
  for (const [side, words] of SIDES) { const some = text.match(words); if (some) found.set(side, some.at(-1)); text = text.replace(words, ' ') }
  return [found, text]
}
function turned(before, after, names) {
  const rely = RELY.find(r => before.includes(r) && !after.includes(r))
  if (rely) return `This letter takes an answer back, so “${rely}” has to stay in it.`
  const [had, rest] = sides(ownWords(before)), [has, left] = sides(ownWords(after)), other = (a, b) => [...a].find(([side]) => !b.has(side))?.[1]
  for (const [a, b, did] of [[had, has, 'took out'], [has, had, 'added']]) if (other(a, b)) return `You ${did} “${other(a, b)}”. You may change the words, but not whom or how much they are about.`
  const price = left.match(COSTS), count = (text, words) => (text.match(words) || []).length, kind = [TURNS, WEAKENS].find(words => count(rest, words) !== count(left, words)) || TURNS
  const a = rest.match(kind) || [], b = left.match(kind) || []
  const [some, others] = (a.length > b.length ? [a, b] : [b, a]).map(words => words.map(w => w.toLowerCase())), times = (words, w) => words.filter(x => x === w).length
  if (a.length !== b.length) return `You ${a.length > b.length ? 'took out' : 'added'} “${some.find(w => times(some, w) > times(others, w))}”, and that can turn a sentence around. You may change the words, but not what they deny.`
  if (price && !COSTS.test(rest) && !MONEY.test(rest)) return `You added “${price[0]}”. You may change the words, but not what something costs.`
  const bodies = [rest, left].map(text => text.split('\n\n').filter(p => p.search(TOLD) < 0).join('\n\n').replace(IS_USED_TO, '$1'))  // the first paragraph only says that we are sorry
  const [old, new_] = bodies.map(body => Object.fromEntries(Object.entries(TENSES).map(([t, words]) => [t, body.match(words) || []])))
  const then = ['then', 'later'].find(t => new_[t].length > old[t].length)
  if (new_.now.length < old.now.length && then) return `You wrote “${new_[then].at(-1)}” where it said “${old.now.at(-1)}”. You may change the words, but not from when to when they hold.`
  const [[used, past], [uses, still]] = bodies.map(body => [count(body, USED_TO), count(body, PAST)])
  if (uses - used > Math.max(0, past - still)) return 'You added “used to”. You may change the words, but not from when to when they hold.'  // "the page said 40" may become "the page used to say 40"
  const plans = text => names.plans.length ? (text.match(new RegExp(`\\b(?:${names.plans.join('|')})\\b`, 'g')) || []).map(p => ({key: p, words: p})) : []
  const counted = text => Object.entries(names.counted).flatMap(([thing, words]) => (text.match(new RegExp(`\\b(?:${words})\\b`, 'gi')) || []).map(w => ({key: thing, words: w})))
  const known = counted(rest).map(x => x.key), another = [more(plans(left), plans(rest)), ...new Map(counted(left).filter(x => !known.includes(x.key)).map(x => [x.key, x.words])).values()].filter(Boolean).join(', ')
  if (another) return `You added ${another}. You may change the words, but not which plan or which limit they are about.`
  const beside = text => [...text.matchAll(/(?:\d[\d,.]*|\bunlimited\b)(?=((?:\s+[\w-]+){0,3}))/gi)].map(m => counted(m[1])[0]), then_ = beside(left), gone = beside(rest).find((x, n) => x && n < then_.length && x.key !== then_[n]?.key)  // what each number and each "unlimited" counts, from the three words after it
  return gone ? `You took out ${gone.words}. You may change the words, but not what a number counts.` : ''
}
function signed(message) {
  const said = message.replace(/\b(I|[Ww]e|A program) compared every\b/g, (_, who) => `Before a person changed the wording of this message, ${who === 'A program' ? 'a program' : who} compared every`)
    .replace(/, a second AI model read it( for missing conditions)?, and a person approved this message\./g, (_, more = '') => `, and a second AI model read it${more}. The person who changed it approved it as it is now.`)
  return said !== message ? said : message.trimEnd() + '\n\nA person changed the wording of this message.'
}
/* What stands against a text that a visitor wrote. The questions are those of by_person.py. A running copy has the whole gate behind them, and this only the lines of the day's pages near the question */
function doubts(typed, question, near, all, decides = []) {
  const own = all.own_answers, some = Object.keys(own.numbers).join('|'), text = typed.replace(new RegExp(`\\b(?:${some})(?:(?:[ -]| and )(?:${some}))*\\b`, 'gi'), said => {  // "two hundred" is 200, and "without one" stays as it is
    let sum = 0, part = 0
    for (const n of said.toLowerCase().split(/[ -](?:and )?/).map(w => own.numbers[w])) if (n < 100) part += n; else { part = (part || 1) * n; if (n > 100) { sum += part; part = 0 } }
    return sum + part === 1 ? said : String(sum + part)
  }), rule = (name, flags = 'i') => new RegExp(own[name], flags), says = (name, said) => rule(name).test(said), without = (name, said) => said.replace(rule(name, 'gi'), ' ')
  const endless = said => says('endless', without('not_endless', said)), denies = said => said.search(DENIES) >= 0, words = said => new Set(said.toLowerCase().match(/[a-z]{4,}/g) || [])
  const keys = said => new Set(numbers(said).map(n => n.key)), counts = said => new Set(Object.entries(all.names.counted).filter(([, some]) => new RegExp(`\\b(?:${some})\\b`, 'i').test(said)).map(([thing]) => thing)), meet = (a, b) => [...a].some(x => b.has(x))
  const signedIn = said => { const found = new Set(sides(said)[0].keys()); return new Set(['signed out', 'signed in'].filter(side => found.has(side))) }
  const whom = said => new Set([...own.who.flatMap(([pattern, flags, kinds]) => new RegExp(pattern, flags).test(said) ? kinds : []), ...(signedIn(said).has('signed out') ? ['unauthenticated'] : [])])
  const bare = said => new Set([...keys(said)].filter(k => /^\d+$/.test(k)))
  const beside = (sentence, line) => {
    const mine = bare(sentence), theirs = bare(line), same = meet(keys(sentence), keys(line)) && meet(mine, theirs), alike = [...words(sentence)].filter(w => words(line).has(w)).length > 2, a = signedIn(sentence), b = signedIn(line)
    if (mine.size && !meet(mine, theirs) && says('a_limit', line) && meet(counts(sentence), counts(line))) {
      const other = [...own.limits.map(x => x.text), ...near].find(x => x !== line && [...mine].every(k => keys(without('former', x)).has(k))), ends = said => said.endsWith('.') ? '' : '.'
      return `you write ${[...new Map(numbers(sentence).filter(n => mine.has(n.key)).map(n => [n.key, n.words])).values()].join(' and ')}, and the line for this question says: "${line}"` + (other ? `${ends(line)} What you write is in another line: "${other}"${ends(other)} Which of the two is about this customer?` : '')
    }
    if (endless(sentence) !== endless(line) && (endless(sentence) && keys(line).size || alike && /\blimit/i.test(sentence))) return `the page seems to say the opposite: "${line}"`
    if (same && a.size && b.size && !meet(a, b)) return `the line for this question is about somebody else: "${line}"`
    const said = sentence.split(/[,;:] (?:(?:and|but|or) )?/).filter(p => [...words(p)].filter(w => words(line).has(w)).length > 2 || same && meet(keys(p), theirs) && says('refuses', p))  // "5 a day, and we do not count failed ones" denies nothing of the 5
    return said.length && said.some(p => denies(without('not_endless', p))) !== denies(line) && !endless(line) && !endless(sentence) ? `the page seems to say the opposite: "${line}"` : ''
  }
  const found = [], settled = new Set()
  for (const sentence of text.trim().split(/(?<=[.!?])\s+|\n+/)) {
    let against = decides.map(line => beside(sentence, line)).find(Boolean) || ''
    if (!against && endless(sentence) && !(decides.length && endless(decides[0]))) {
      const about = whom(sentence).size ? whom(sentence) : whom(question), what = counts(sentence), limit = own.limits.find(x => meet(about, new Set(x.about)) && (!what.size || meet(what, new Set(x.counts))))
      if (limit) against = `the page gives a limit there: "${limit.text}"`
    }
    if (against) { found.push(against); for (const k of keys(sentence)) settled.add(k) }
  }
  const lines = [...near, ...own.limits.map(x => x.text), question].join('\n').replaceAll('>', ''), had = keys(lines), now_ = keys(without('former', lines)), of = some => some.map(n => `"${n.words}"`).join(' or ')
  const left = [...new Map(numbers(text).filter(n => !now_.has(n.key) && !settled.has(n.key)).map(n => [n.key, n])).values()], strange = left.filter(n => !had.has(n.key)), was = left.filter(n => had.has(n.key))
  return [...found, ...(strange.length ? [`no line I compared it with says ${of(strange)}`] : []), ...(was.length ? [`${of(was)} is what it was before the change`] : [])]
}
const look = (body, question, near, all, decides) => { const against = body.anyway ? [] : doubts(body.text, question, near, all, decides); if (against.length) refuse(`Please look at this once more: ${against.join('; ')}. If you know that it is right, send it anyway.`, against) }

/* Decisions */
const byName = (text, by) => by ? text.replace(/^(?:A person|The operator)\b/, by[0].toUpperCase() + by.slice(1)) : text
const note = (kind, text, answer, by = '', at = now()) => mine.log.push({at, kind, answer, text: byName(text, by)})
const signature = by => { const name = (by || '').split(/\s+/).filter(Boolean).join(' ').slice(0, 80); return /^(?:putright|the recording script)$/i.test(name) ? '' : name }
/* One more step on the way of an answer, if the program knows the state that it leads to */
function go(all, id, step, impossible) {
  const way = [...steps(id), {...step, by: signature(step.by), at: now(), pressed: Date.now()}], small = all.states[id]
  if (!small[wayOf(way)]) refuse(impossible)
  mine.decided[id] = way
  const next = filled(reply(small, wayOf(way)), way, n => letterNumber(all, id, n)), last = way.at(-1)
  last.repair ??= next.rows.at(-1)?.id
  for (const e of next.log) note(e.kind, e.text, id, last.by, last.at)
  for (const l of next.learned) if (l.said) mine.lessons.push({...l, id: Date.parse(last.at) + mine.lessons.length, at: last.at, answer: id, by: last.by})
  keep(all)
  return next
}
/* Two tabs, and the other one was faster. Whoever comes second reads what was decided and when, and that their own click did nothing. instead: the words on that. As in routes_desk.py,
   and counted on the visitor's own clock, because the one of the recording stands still between two clicks */
function ago({at, pressed}) {
  const minutes = Math.floor((Date.now() - pressed) / 60_000), of = (n, one) => `${n} ${one}${n === 1 ? '' : 's'} ago`
  return minutes < 1 ? 'a moment ago' : minutes < 60 ? of(minutes, 'minute') : minutes < 1440 ? of(Math.floor(minutes / 60), 'hour') : `on ${day(at)}`
}
function decidedAlready(id, card, instead) {
  const step = steps(id).findLast(s => s.repair === card.id), by = card.decided_by || ''
  refuse(`${by.replace(/^./, c => c.toUpperCase()) || 'Somebody'} ${card.method === 'none' ? 'closed' : card.approval} this ${step ? ago(step) : 'already'}${instead}`, undefined, 409, {decided: card.approval, at: step?.at || '', by})
}
const withCard = (all, repair) => all.order.find(a => told(all, a, all.states[a]).rows.some(r => r.id === repair)) || refuse('There is no repair with this number.', undefined, 404)
async function approve(all, repair, body) {
  const id = withCard(all, repair), card = told(all, id, (await file(id + '.json')).states).detail.repairs.find(r => r.id === repair)
  let words = body.message?.replaceAll('\r\n', '\n') ?? card.message
  if (card.approval === 'approved') return (body.message == null ? !card.proof.edited : [words, signed(words)].includes(card.message)) || decidedAlready(id, card, ', with other words than those on your screen. The approved words stay.')
  if (card.approval !== 'waiting') decidedAlready(id, card, ', so nothing goes out. If that was a mistake, undo it first.')
  if (words === card.message) return void go(all, id, {what: 'approved', repair, by: body.by}, 'There is nothing to approve here yet. Write the answer yourself, or send this back with a note.')
  if (words.length > 6000) refuse('Please keep it under 6,000 letters.')
  const why = moved(card.message, words) || turned(card.message, words, all.names)
  if (why) refuse(why, undefined, 400)
  const was = reply(all.states[id], state(id) === 'waiting' ? 'approved' : state(id) + '/approved').file?.find(r => r.repair === repair)?.new_answer || ''
  words = signed(words)
  const answer = inside(card.message, was, words)
  go(all, id, {what: 'approved', repair, by: body.by, words, answer}, 'This can no longer be approved.')
  const sentences = text => text.trim().split(/(?<=[.!?])\s+|\n+/), old = sentences(was), put = sentences(answer), said = was ? put.filter(s => !old.includes(s)).join(' ') : ''
  if (said) mine.lessons.push({id: Date.now() + mine.lessons.length, at: now(), kind: 'reworded', answer: id, given: old.filter(s => !put.includes(s)).join(' '), said, by: signature(body.by)})
  keep(all)
}
const settled = id => { const last = steps(id).at(-1); for (const o of objectionsTo(id).filter(open)) Object.assign(o, {state: 'corrected', replied: last.at, was: o.said, said: ''}) }
/* The last decision about an answer, or the reply to a question, never happened, and nothing is learnt from it. key: the number of a repair, an answer or a question. by: who takes it back */
function undo(all, key, by) {
  const asked = [...mine.asked, ...Object.values(mine.objections)].find(q => q.id === key)
  if (asked) {
    if (!['replied', 'closed'].includes(asked.state)) refuse('This can no longer be undone.')
    note('undone', asked.state === 'closed' ? 'A person took this decision back.' : 'A person took a reply back.', asked.answer || asked.id, signature(by))
    mine.lessons = mine.lessons.filter(l => l.answer !== key)
    Object.assign(asked, {state: 'open', reply: null, replied: null, said: asked.was ?? asked.said}); return keep(all)
  }
  const id = all.states[key] ? key : withCard(all, +key), last = steps(id).at(-1)
  if (!last || last.note || mine.collected[last.repair]) refuse('This can no longer be undone.')
  mine.decided[id].pop()
  if (!steps(id).length) delete mine.decided[id]
  if (last.what === 'approved') { mine.undone.push(last.repair); note('undone', 'A person took an approval back. No bot and no file had collected it.', id, signature(by)) }
  if (last.what === 'right' || last.what === 'written') note('undone', 'A person took this decision back.', id, signature(by))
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
    if (!closes) { const {near, decides} = await file(o.answer + '.json'); look(body, o.question, near, all, decides) }
    const replaced = told(all, o.answer, all.states[o.answer]).rows.some(r => r.id > o.repair && r.approval === 'approved'), says = all.says
    Object.assign(o, {was: o.said}, closes ? {state: 'closed', said: replaced ? says.replaced : says.stays} : {state: 'replied', reply: body.text.trim(), replied: now(), said: ''})
    note(closes ? 'closed' : 'replied', closes ? replaced ? says.closed_replaced : says.closed_objection : says.replied_objection, o.answer, by)
  } else {
    if (!closes) look(body, asked.was.question, asked.was.near, all)
    Object.assign(asked.q, closes ? {state: 'closed', replied: now()} : {state: 'replied', reply: body.text.trim(), replied: now()})
    note(closes ? 'closed' : 'replied', closes ? all.says.closed_question : all.says.replied_question, key, by)
    if (!closes) mine.lessons.push({id: Date.now() + mine.lessons.length, at: now(), kind: 'written', answer: key, given: '', said: body.text.trim(), by})
  }
  keep(all); return {ok: true}
}

/* What the pages read */
/* What this visitor did, newest first, each with the person and the question it is about */
function logged(all) {
  const last = all.desk.events[0]?.id || 0, whose = Object.fromEntries(Object.entries(all.people).map(([person, id]) => [id, person])), asked = Object.fromEntries(mine.asked.map(q => [q.id, q]))
  return mine.log.map((e, n) => ({...e, id: last + n + 1, person: whose[e.answer] ?? asked[e.answer]?.who ?? null, question: (all.questions[e.answer] ?? asked[e.answer]?.question ?? null)?.slice(0, 140) ?? null})).reverse()
}
async function desk(all) {
  const parts = all.order.map(id => told(all, id, all.states[id])), who = {}
  const made = Object.fromEntries(Object.values(mine.decided).flat().map(s => [s.repair, s.at])), when = r => r.id > all.repairs ? made[r.id] || '' : ''  // a new one has a number by its answer, and its place by its time
  const list = parts.flatMap(p => p.rows).sort((a, b) => when(a) < when(b) ? -1 : when(a) > when(b) ? 1 : a.id - b.id).map(r => ({...r, who: who[r.person] ??= Object.keys(who).length})), all_ = parts.flatMap(p => p.file), out = all_.filter(r => r.holds)
  const read = parts.flatMap(p => p.read).sort((a, b) => all.reading.indexOf(a.answer) - all.reading.indexOf(b.answer))
  const asked = mine.asked.some(open) ? await file('asked.json') : [], questions = [...mine.asked.filter(q => open(q) && asked[q.n].desk).map(q => theirs(place(asked[q.n].desk, asked[q.n], q), q)), ...Object.values(mine.objections).filter(open).map(({was, said, state, reply, replied, ...row}) => row)]
  return {...all.desk, events: [...logged(all), ...all.desk.events].slice(0, 12), cells: parts.map(p => p.cell), repairs: list, to_read: read, pending: parts.flatMap(p => p.pending), questions: [...all.desk.questions, ...questions].sort((a, b) => a.asked < b.asked ? -1 : 1),
    file: out.length, file_new: out.filter(r => !r.collected).length, held_back: all_.length - out.length, ...(forgets ? {forgets} : {})}
}
async function me(all, name) {
  const who = Object.hasOwn(all.people, name) ? name : all.first, id = all.people[who], {states} = await file(id + '.json'), asked = mine.asked.length ? await file('asked.json') : []
  const answers = told(all, id, states).mine, unread = answers.flatMap(a => a.corrections).filter(c => !c.seen)
  if (unread.length) { const at = now(); for (const c of unread) mine.seen[c.repair] = at; keep(all) }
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
    case 'trace': { const runs = (await file(rest + '-trace.json')), noted = steps(rest).some(s => s.note) ? JSON.stringify((await call('/api/answer/' + rest)).repairs.map(r => [r.proof.trace, r.proof.tried?.trace])) : ''; return runs.filter(r => !r.prepared || noted.includes(r.id)) }
    case 'twins': return twins(all, +rest)
    case 'log': { const before = +(asked.get('before') || 0); return [...logged(all), ...await file('log.json')].filter(e => !before || e.id < before).slice(0, 50) }
    case 'earlier': return (await file('earlier.json')).map(r => ({...r, seen: r.seen || r.sent && mine.seen[r.id] || null}))
    case 'lessons': return [...all.lessons, ...mine.lessons].filter(l => !mine.forgotten.includes(l.id)).reverse()
    case 'question': {
      const it = await question(rest), o = Object.values(mine.objections).find(o => o.id === rest)
      if (it?.was.whole) return {...theirs(place(it.was.whole, it.was, it.q), it.q), state: it.q.state, reply: it.q.reply ?? null, replied: it.q.replied ?? null}
      return o ? {...o, steps: []} : refuse('That was not found.', undefined, 404)
    }
  }
  else switch (name) {
    case 'approve': await approve(all, +rest, body); return {approval: 'approved', answers: 1}
    case 'decline': {
      const id = withCard(all, +rest), card = told(all, id, all.states[id]).rows.find(r => r.id === +rest), reason = (body.reason || '').trim(), waits = card.approval === 'waiting'
      if (waits) go(all, id, {what: 'declined', repair: +rest, reason, by: body.by}, 'This can no longer be declined.')
      else if (card.approval !== 'declined') decidedAlready(id, card, ', so it was not declined. If the approval was a mistake, the card shows whether it can still be undone.')
      else if (reason && reason !== steps(id).findLast(s => s.repair === +rest)?.reason) decidedAlready(id, card, ', and your reason was not kept.')
      return {ok: true, answers: waits ? 1 : 0}
    }
    case 'undo': undo(all, rest, body.by); return {approval: 'waiting', answers: 1}
    case 'approve-quiet': {
      const quiet = all.order.flatMap(id => told(all, id, all.states[id]).rows).filter(r => r.together && (!body.repairs || body.repairs.includes(r.id))).sort((a, b) => a.id - b.id)
      for (const r of quiet) await approve(all, r.id, {by: body.by})
      return {approved: quiet.length}
    }
    case 'by-hand': {
      if (more_ === 'undo') { if (steps(rest).at(-1)?.what !== 'right') refuse('This can no longer be undone.'); undo(all, rest, body.by); return {ok: true, answers: 1} }
      if (body.right) { go(all, rest, {what: 'right', by: body.by}, 'This answer is not waiting for you to read it.'); return {ok: true, answers: 1} }
      if ((body.note || '').trim().length < 3) refuse('Write what is wrong with it, so the agent knows what to look for.', undefined, 422)
      return {ok: true, answers: 1, seconds: send(all, rest, 'wrong', 'wrong', body.note, body.by)}
    }
    case 'again': return {ok: true, seconds: send(all, withCard(all, +rest), 'notes', 'again', body.note || '', body.by)}
    case 'write': {
      const {near, decides} = await file(rest + '.json'), next = all.states[rest]?.[state(rest) === 'waiting' ? 'written' : state(rest) + '/written'], here = next && told(all, rest, all.states[rest]), nothing = 'Nothing is open about this answer.'
      if (!next || !(here.read.length || here.pending.length || here.rows.some(r => r.approval === 'waiting') || objectionsTo(rest).some(open))) refuse(nothing)
      if ((body.text || '').trim().length < 3) refuse('Write a few words.', undefined, 422)
      look(body, (here.rows[0] || here.read[0] || here.pending[0])?.question || '', near, all, decides)
      const made = go(all, rest, {what: 'written', text: body.text.trim(), by: body.by}, nothing), row = made.rows.at(-1)
      settled(rest); keep(all); return {ok: true, repair: row.id, answers: 1, action: row.action}
    }
    case 'reply': case 'close': return settle(all, rest, body, name === 'close')
    case 'ask': {
      const list = await file('asked.json'), n = list.findIndex(q => q.question === (body.question || '').trim())
      if (n < 0) refuse(ONLY_QUESTIONS)
      const id = list[n].id + (mine.asked.filter(q => q.n === n).length || ''), q = {id, n, question: list[n].question, who: Object.hasOwn(all.people, body.as) ? body.as : all.first, asked: now(), state: list[n].desk ? 'open' : 'answered'}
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
  const pressed = event.target.closest?.('a[href^="/api/outbox.csv"]')
  if (!pressed) return
  event.preventDefault()
  const all = await file('desk.json'); recall(all)
  const rows = all.order.flatMap(id => told(all, id, all.states[id]).file).filter(r => r.holds && !(r.collected && pressed.getAttribute('href').endsWith('?new=1'))).sort((a, b) => a.number - b.number), heads = ['number', 'person', 'question', 'message', 'approved', 'repair', 'collected', 'send', 'kind', 'old_answer', 'new_answer', 'part', 'lines', 'page', 'release', 'sent_by', 'ticket']
  const plain = text => /^\s*[=+\-@＝＋－＠]/.test(text) ? `'${text}` : text, cell = text => /[",\n]/.test(text = plain(String(text ?? ''))) ? `"${text.replaceAll('"', '""')}"` : text  // a spreadsheet would run a cell that starts like a formula
  const at = now()  // one file, one moment
  for (const row of rows) mine.collected[row.repair] ||= at
  keep(all)
  const link = document.createElement('a'); link.download = 'corrections.csv'
  link.href = URL.createObjectURL(new Blob(['\ufeff' + [heads, ...rows.map(r => ({...r, send: r.send ? 'yes' : 'no', lines: r.lines.join('\n')})).map(r => heads.map(h => r[h]))].map(r => r.map(cell).join(',')).join('\r\n') + '\r\n'], {type: 'text/csv'})); link.click()
})
})()
