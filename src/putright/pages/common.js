// Everything from people, models and GitHub is placed as text, never as HTML.
const $ = id => document.getElementById(id)
function el(tag, cls, text) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text !== undefined) node.textContent = text
  return node
}
async function call(url, options) {
  const reply = await fetch(url, options).catch(() => { throw new Error('The connection was lost. Please try again.') })
  const body = await reply.json().catch(() => ({}))
  if (!reply.ok) throw Object.assign(new Error(typeof body.detail === 'string' ? body.detail : 'That did not work. Please check what you typed and try again.'), {status: reply.status, warnings: body.warnings, decided: body.decided, at: body.at, by: body.by})
  return body
}
const get = url => call(url)
/* After a page could not be filled. A browser has words of its own for a lost connection, such as "Failed to fetch" */
const whatNow = error => error instanceof TypeError ? 'Please load the page again.' : error.message
const send = (url, body) => call(url, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body || {})})
async function loop(work, every) {
  try { await work(); document.body.classList.remove('offline') } catch (error) { console.error(error); document.body.classList.add('offline') }
  setTimeout(() => loop(work, every), every)
}
/* The day of a moment in world time, wherever the reader is. The letters name their days so too, and nobody may read one day in a letter and another above it */
const day = (moment, month = 'long') => new Date(moment.slice(0, 10)).toLocaleDateString('en-GB', {day: 'numeric', month, year: 'numeric', timeZone: 'UTC'})
// A version of a page is its date: 2025.1.21
const dated = version => { const [y, m, d, at] = version.split('.'); return day([y, m, d].map(x => (x ?? '').padStart(2, '0')).join('-')) + (at ? `, ${at.slice(0, 2)}:${at.slice(2)} UTC` : '') }  // at: the time, if it is not the first version of its day
const count = (n, one, many = one + 's') => `${n.toLocaleString('en')} ${n === 1 ? one : many}`
const seconds = n => n < 100 ? `${n.toFixed(1)} s` : `${Math.floor(n / 60)} min ${Math.round(n % 60)} s`
const sleep = ms => new Promise(done => setTimeout(done, ms))
const doing = {plan: 'Planning what the answer has to settle', search: 'Searching the release', list: 'Reading what a module offers', read: 'Reading the source', add: 'Adding a separate package', proof: 'Checking the answer', 'look up': 'Looking up where the import went',
  calls: 'Comparing every call with the new release', 'go on': 'Going on from where it stopped', 'by rule': 'Applying a fixed rule', 'cloud check': 'Asking Future AGI whether the page says this'}
const doingOnPages = {...doing, search: 'Searching the pages', read: 'Reading a page', proof: 'Comparing every number, unit and name with the page'}

function inline(node, text) {
  text.split(/(`[^`]+`)/).forEach(part => node.append(part.startsWith('`') && part.length > 2 ? el('code', '', part.slice(1, -1)) : part))
  return node
}
const FENCE = /```(?:python|py)?[^\n]*\n([\s\S]*?)```/g
const codeOf = text => [...text.matchAll(FENCE)].map(m => m[1].trimEnd()).join('\n\n') || text

// Lines that are not in the other version are marked.
function codeBox(code, other, cls) {
  const box = el('div', 'code'), pre = el('pre'), inner = el('code'), copy = el('button', 'copy', 'Copy')
  const same = other === undefined ? null : new Set(other.split('\n').map(l => l.trim()))
  for (const line of code.split('\n')) inner.append(el('span', same && line.trim() && !same.has(line.trim()) ? cls : '', line))
  copy.type = 'button'
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(code); copy.textContent = 'Copied' } catch { getSelection().selectAllChildren(inner); copy.textContent = 'Press Ctrl+C' }
    setTimeout(() => copy.textContent = 'Copy', 1800)
  }
  pre.tabIndex = 0; pre.setAttribute('aria-label', 'Code'); pre.append(inner); box.append(pre, copy)
  return box
}
function prose(text, other, cls) {
  const box = el('div', 'prose')
  text.split(new RegExp(FENCE.source)).forEach((part, i) => {
    if (i % 2) return box.append(codeBox(part.trimEnd(), other, cls))
    for (const block of part.split(/\n{2,}/)) {
      const lines = block.split('\n').filter(l => l.trim()), bullet = /^\s*[-*] /
      if (lines.length && lines.every(l => l.startsWith('>'))) {
        const page = el('blockquote'); lines.map(l => l.slice(1).trim()).filter(Boolean).forEach(l => page.append(el('p', '', l))); box.append(page); continue
      }
      const words = lines.filter(l => !bullet.test(l)), items = lines.filter(l => bullet.test(l))
      if (words.length) box.append(inline(el('p'), words.join(' ')))
      if (items.length) { const list = el('ul'); items.forEach(l => list.append(inline(el('li'), l.replace(bullet, '')))); box.append(list) }
    }
  })
  return box
}

// What changes between two versions of the code: the names each one takes from the library, or else the calls it makes on them.
function swap(before, after, family) {
  const read = code => {
    const from = new Map(), calls = new Set()
    const rest = code.replace(/^[ \t]*from[ \t]+([\w.]+)[ \t]+import[ \t]+(\([^)]*\)|[^\n]+)/gm, (_, module, names) => {
      if (module.startsWith(family)) for (const part of names.replace(/[()\\]|#.*/g, '').split(',')) if (part.trim()) from.set(part.trim().split(/\s/)[0], module)
      return ''
    })
    for (const [found, name] of rest.matchAll(/\b([A-Za-z_]\w*)(?:\.\w+)?(?=\()/g)) if (from.has(name)) calls.add(found + '()')
    return {from, calls}
  }
  const a = read(before), b = read(after), only = (x, y) => [...x].filter(n => !y.has(n))
  let out = only(a.from.keys(), b.from), put = only(b.from.keys(), a.from)
  for (const [name, module] of a.from) if (b.from.has(name) && b.from.get(name) !== module) { out.push(module); put.push(b.from.get(name)) }
  if (!out.length && !put.length) { out = only(a.calls, b.calls); put = only(b.calls, a.calls) }
  return {out: [...new Set(out)], put: [...new Set(put)]}
}
function names(list, cls, most = 6) {
  const box = el('span', 'names')
  for (const name of list.slice(0, most)) box.append(el('span', cls, name))
  if (list.length > most) box.append(el('span', 'note', `and ${list.length - most} more`))
  return box
}
function fact(list, label, ...values) {
  const value = el('dd'); value.append(...values); list.append(el('dt', '', label), value)
}
// Only the sentences on where to look and whom to ask get links. This program wrote them, below everything else. Old answers and lines of a page are other people's text.
const CLOSING = /^(?:A program compared every |Only this part of the answer was checked: |A person approved this message\.|The script of this recording approved this message\.|A person wrote this answer|Before a person changed the wording of this message, )/
/* How to reach a person stands below that sentence, and below it the signature of a service that has one: a few words without a number, an address or a quotation. -1 if anything else stands there. */
const signs = text => text.split(/\s+/).length <= 12 && !/[\d"“”@]|:\/\/|www\./.test(text)
function contactAt(parts) {
  const end = parts.findLastIndex(p => CLOSING.test(p)), below = parts.length - 1 - end
  return end > 0 && (below === 1 || below === 2 && signs(parts.at(-1))) ? end + 1 : -1
}
function linked(box) {
  const all = [...box.children], own = 'You can look for yourself: ', texts = all.map(p => p.tagName === 'P' ? p.textContent : ''), end = texts.findLastIndex(t => CLOSING.test(t))
  for (const p of [all.find((p, i) => p.textContent.startsWith(own) && (i === end - 1 || i === all.length - 1)), all[contactAt(texts)]]) {
    if (p?.tagName !== 'P') continue
    const parts = p.textContent.split(/(https?:\/\/[^\s<>]*[^\s<>.,;:!?)])/)
    p.replaceChildren(...parts.map((part, i) => { if (i % 2 === 0) return part; const a = el('a', '', part); a.href = part; a.rel = 'noreferrer'; a.target = '_blank'; return a }))
  }
  return box
}
/* The quotation marks of print, in everything of a letter that is not code */
const printed = text => text.split(/(```[\s\S]*?```|`[^`]*`)/).map((part, i) => i % 2 ? part : curly(part)).join('')
// The correction as the person receives it. The desk shows the same thing before it is sent. Yellow paper goes to a person, white stays here.
function slip(message, before, family, note, label = 'Correction', stays = false) {
  message = printed(message)
  const box = el('section', stays ? 'slip stays' : 'slip'), text = linked(prose(message, before, 'fresh')), head = el('p', 'slip-top')
  head.append(el('b', '', label), el('span', '', note)); box.append(head, text)
  const told = said(message), lead = message.includes('\n\nThe page, as it stood on ') && told.answer && !told.answer.startsWith('>') ? [...text.children].find(p => p.tagName === 'P' && told.answer.startsWith(p.textContent)) : null
  if (lead) {  // the right answer comes in print, its new figures in blue
    const now = told.opens ? written(lead.textContent, said(before).answer) : all(lead.textContent)
    now.className = 'print lead'; lead.replaceWith(now)
  }
  // What the page said before is there for whoever wants to look. The new lines stay in sight.
  const then = [...text.children].find(p => p.tagName === 'P' && /^(The page of .* said|Before that, it said):$/.test(p.textContent)), lines = then?.nextElementSibling
  if (lines?.tagName === 'BLOCKQUOTE') { const old = el('details'); old.append(el('summary', '', then.textContent.replace(/^Before that, it said:$/, 'What the page said before').replace(/:$/, ''))); then.replaceWith(old); old.append(lines) }
  const {out, put} = swap(before, codeOf(message), family), list = el('dl', 'swap')
  // Code can also stop using a name that still works. If the message names what broke, only that is struck.
  const words = message.split('```')[0], named = out.filter(n => words.includes(n.replace('()', '')))
  if (out.length) fact(list, 'Take out', names(named.length ? named : out, 'struck'))
  if (put.length) fact(list, 'Put in', names(put, 'put'))
  if (list.children.length) head.after(list)
  tested(text, [...text.children].find(p => /^I (ran|checked) /.test(p.textContent)))
  return box
}
// How the code was tested is said right above the code.
function tested(text, line) {
  if (!line) return
  line.className = 'tested'
  const code = text.querySelector('.code')
  code ? code.before(line) : text.append(line)
}

// Arrow keys move inside a group of squares or rows. A group with one stop takes a single press of Tab.
function roam(box, item, oneStop, then) {
  box.addEventListener('keydown', e => {
    const all = [...box.querySelectorAll(item)].filter(n => n.offsetParent), at = all.indexOf(document.activeElement)
    const wide = all.findIndex(n => n.offsetTop > all[0].offsetTop), row = wide < 0 ? all.length : wide
    const to = all[at + ({ArrowRight: 1, ArrowLeft: -1, ArrowDown: row, ArrowUp: -row}[e.key] || NaN)]
    if (at < 0 || !to) return
    e.preventDefault(); e.stopPropagation(); to.focus(); then?.(to)
  })
  if (oneStop) box.addEventListener('focusin', e => { box.querySelectorAll('[tabindex="0"]').forEach(n => n.tabIndex = -1); e.target.tabIndex = 0 })
}

/* An editor's marks on an answer. No model draws them: they compare the figures of two texts. */
const MONTHS = '(?:January|February|March|April|May|June|July|August|September|October|November|December)'
// 40 images per hour, 5 GB, 6-hour, March 1, 2025, unlimited. Not the digits of IPv4 or /64
const FIGURE = new RegExp(`${MONTHS} \\d{1,2}(?:, \\d{4})?|\\d{1,2} ${MONTHS}(?: \\d{4})?|(?<![\\w./])[$€£]?\\d[\\d,.]*(?:-(?:second|minute|hour|day|week|month|year)\\b)?(?:\\s?(?:million|[KMGT]i?B|%|[KM]\\b))?(?:(?: [A-Za-z][\\w-]*){0,6}? (?:per|an?|every) (?:\\d+ )?(?:second|minute|hour|day|week|month|year|user|seat)s?\\b)?|\\bunlimited\\b`, 'gi')
const figures = text => [...text.matchAll(FIGURE)].map(m => {
  const words = m[0].replace(/[.,]+$/, ''), rate = words.match(/ (?:per|an?|every) ((?:\d+ )?[a-z]+?)s?$/i)?.[1].toLowerCase() || ''
  const size = words.match(/^[$€£]?([\d.,]*\d)\s?(million|K\b|M\b)?/i)
  const unit = words.match(/\d\s?([KMGT]i?B|%)/)?.[1] || ''  // 5 GB is not the 5 of "5 repositories"
  const number = new RegExp(MONTHS, 'i').test(words) || !size ? words.toLowerCase() : String(+size[1].replace(/,/g, '') * ({million: 1e6, m: 1e6, k: 1e3}[size[2]?.toLowerCase()] || 1)) + unit
  return {at: m.index, words, number, rate}
})
/* A day at the start of a sentence goes with its preposition and its comma: without them the rest is no sentence. */
const OPENING = /(?:^|[.!?]\s+)((?:From|Since|Starting|Starting on|As of|Until|On|Effective) )$/
function phrases(text) {
  return figures(text).map(f => {
    const opens = new RegExp(MONTHS, 'i').test(f.words) && text.slice(0, f.at).match(OPENING)?.[1], comma = opens && text[f.at + f.words.length] === ','
    return opens ? {...f, at: f.at - opens.length, words: opens + f.words + (comma ? ',' : ''), day: true} : {...f, day: new RegExp(MONTHS, 'i').test(f.words)}
  })
}
/* The words that carry the meaning, by their first five letters */
const carrying = text => new Set((text.toLowerCase().match(/[a-z][a-z-]{3,}/g) || []).filter(w => !/^(?:that|this|with|from|when|have|your|will|they|them|there|their|than|then|what|which|each|every|also|only|more|most|does|docker|january|february|march|april|june|july|august|september|october|november|december)$/.test(w)).map(w => w.slice(0, 5).replace(/s$/, '')))
const DENIED = /([^,.;]*?)\b(?:no|not|never|without)\b([^,.;]*)/gi
/* The text without what it denies. "Going over it does not incur a charge" is no support for a charge, so all of that goes. "Counted by address and not by account" still says the first half */
const claimed = (text, words) => text.replace(DENIED, (_, said, denied) => { const first = carrying(said), other = carrying(denied); return words.some(w => other.has(w) && !first.has(w)) ? '' : said })
const STATEMENTS = /(?<=[.!?;])\s+(?![A-Z][^:.“"]{1,60}: \S)/  // one sentence, or one row of a table: "Plan: Pro. Pulls: Unlimited."
const all = (text, tag, cls) => { if (text.includes('```')) return prose(text); const box = el('p', text.length > 420 ? 'print long' : 'print'); box.append(tag ? el(tag, cls || '', text) : text); return box }
function marks(text, hit, tag, parts = figures(text)) {
  if (text.includes('```')) return prose(text)
  const box = el('p', text.length > 420 ? 'print long' : 'print'); let at = 0
  for (const f of parts) if (f.at >= at && hit(f)) { box.append(text.slice(at, f.at), el(tag, '', f.words)); at = f.at + f.words.length }
  box.append(text.slice(at)); return box
}
/* before: what was said. after: the new answer. lines: what the page says now. A figure is struck if neither has it any more, or if the new answer gives it at another rate.
   A part of a sentence is struck as a whole if no single statement of the new answer or the page has more than a few of its words, and it holds no figure or only a day that is gone.
   Some of its words here and some there say nothing together. If every one of them stands somewhere, the page may say it in two sentences, so it is left alone.
   "There is no charge" may stay true although nobody says it again, so a denial without a figure is left alone. */
function struck(before, after, lines) {
  const said = figures(after), there = new Set([...said, ...figures(lines)].map(f => f.number)), all = `${after} ${lines}`
  if (/\b(?:no|not|without)\b[^.]{0,60}\blimits?\b/i.test(all)) there.add('unlimited')
  const gone = f => !there.has(f.number) || (f.rate && said.some(s => s.number === f.number && s.rate) && !said.some(s => s.number === f.number && s.rate === f.rate))
  let parts = phrases(before)
  if (lines) for (const part of before.matchAll(/[^\s,;](?:[^.!?;]|[.!?](?!\s|$))*?(?:[.!?](?=\s|$)|;|$|,(?= (?:so|and|but|with|because|while)\b))/g)) {
    const at = part.index, words = [...carrying(part[0])], inside = parts.filter(f => f.at >= at && f.at < at + part[0].length)
    const denies = part[0].match(DENIED), now = (denies ? all : claimed(all, words)).split(STATEMENTS).map(carrying), most = Math.max(...now.map(one => words.filter(w => one.has(w)).length))
    if ((inside.length || !denies) && inside.every(f => f.day && gone(f)) && words.length > 2 && most < words.length / 2 && !words.every(w => now.some(one => one.has(w)))) parts = [...parts.filter(f => !inside.includes(f)), {at, words: part[0].replace(/[,;]$/, ''), whole: true}].sort((a, b) => a.at - b.at)
  }
  return marks(before, f => f.whole || gone(f), 'del', parts)
}
const written = (after, before) => { const old = figures(before); return marks(after, f => !old.some(o => o.number === f.number && (!f.rate || !o.rate || o.rate === f.rate)), 'ins') }
/* The answer inside a message of this program, without the greeting, the note on what changed and the proof. The same rules as in edited.py */
const GREETING = /^(?:Hi|Hello|Hey|Dear|Good (?:morning|afternoon|evening))(?: [A-Z][\w'’-]*){0,3}[.,!]\s*/gm, OPENS = /^On \d{1,2} \w+ \d{4} (?:I|we) (?:gave|told|answered) you\b/
function said(message) {
  const every = message.replace(GREETING, '').split('\n\n'), parts = every.length > 1 && OPENS.test(every[1]) ? every.slice(1) : every  // the greeting of a service may be any words
  const proof = parts.findIndex((p, i) => p.startsWith('The page, as it stood on ') || i && (CLOSING.test(p) || p.startsWith('You can look for yourself: '))), head = proof < 0 ? parts : parts.slice(0, proof)  // not every letter quotes a page
  const note = head.find(p => /^What (changed|was wrong|differs|is different): /.test(p))
  const opens = head.find(p => OPENS.test(p))
  return {opens: opens || '', answer: head.filter(p => p !== note && p !== opens).join('\n\n'), note: note?.replace(/^What [\w ]+: /, '') || ''}
}

/* One run, step by step, as GET /api/story and /api/answer give it. Home, the replay and the desk draw the same rows. */
const curly = text => text.replace(/(^|[\s([])"/g, '$1“').replace(/"/g, '”')
const sentences = text => text.split(/(?<=[.!?]["”]?)\s+(?=[A-Z“"])/)
/* As many whole sentences as fit, or else a cut between two words */
function brief(text, most = 220) {
  text = text.trim()
  if (text.length <= most) return text
  let out = ''
  for (const s of sentences(text)) { if ((out + ' ' + s).length > most) break; out = (out + ' ' + s).trim() }
  return out || text.slice(0, most).replace(/[\s,;:]+\S*$/, '') + ' …'
}
const ended = text => /[.!?…]["”)]?$/.test(text) ? text : text + '.'
const plainly = text => ended(curly(brief(text.replace(/^in `changed`, /, 'its note on what changed: ').replace(/^`changed` /, 'its note on what changed ').replace(/`([^`]*)`/g, '“$1”').replace(/ \((?:[A-Z][a-z]+){2,}\)/g, '')))).replace(/^[a-z]/, c => c.toUpperCase())
/* After a limit the program asks Future AGI nothing for a while, and writes down until when, by the clock of its own computer. Nobody can tell that hour from those of the pages, which are in world time, so only the reason is shown */
const RESTS = /nothing is sent before \d\d:\d\d, because /
/* Future AGI may have no verdict on a draft: no keys, a limit, no reply. That lets the draft pass, and it is no approval. text: the sentence that the program wrote down about it */
function noVerdict(text = '') {
  const why = text.replace(RESTS, '').match(/(?:in this answer|last one stands): ([\s\S]+)/)?.[1]
  return `${/^no keys/.test(why || '') || RESTS.test(text) ? 'was not asked' : 'gave no verdict'}${why ? `, because ${why.replace(/ \([A-Z]\w+\)$/, '').replace(/^it gave no verdict$/, 'its reply holds none')}` : ''}.${/last one stands/.test(text) ? ' So its objection to the draft before still stands.' : ''}`
}
/* A row of a table is written down as "Column: cell. Column: cell.". Whoever reads that has to know why it is no sentence */
const inTable = line => line.row || /^[A-Z][^:.“"]{1,60}: [^:]+\. [A-Z][^:.“"]{1,60}: \S/.test(line.text)  // the ledgers of older versions do not say which line was a row
const LOOKS = ['search', 'read', 'look up', 'list', 'add'], NO = ['refused', 'look again', 'disputed', 'held back', 'objects', 'not grounded', 'still on the page']
/* Lookups that follow each other are one row. A draft stands before what was said about it, and knows which of its words were refused. */
function stepsOf(list) {
  const steps = [...list], rows = []
  steps.forEach((s, i) => { if (s.what === 'draft' && i && steps[i - 1].who === 'code' && ['refused', 'passed'].includes(steps[i - 1].what) && s.at - steps[i - 1].at < .2) [steps[i - 1], steps[i]] = [s, steps[i - 1]] })
  for (const s of steps) {
    const last = rows.at(-1)
    if (s.who === 'agent' && LOOKS.includes(s.what)) last?.looks ? last.looks.push(s) : rows.push({at: s.at, who: 'agent', what: 'looks', looks: [s]})
    else rows.push({...s})
  }
  rows.forEach((row, i) => {
    if (row.what !== 'draft') return
    const to = rows.findIndex((r, n) => n > i && r.what === 'draft'), after = rows.slice(i + 1, to < 0 ? undefined : to), no = after.find(r => NO.includes(r.what))
    row.final = to < 0 && !no
    if (no) row.wrong = [...(no.text || '').matchAll(/["“]([^"”]+)["”]/g)].map(m => m[1].replace(/[.,]$/, '')).find(w => w.length > 2 && row.text.includes(w)) || ''
  })
  return rows
}
const several = (list, most = 3) => { const some = list.slice(0, most), more = list.length - some.length; return more ? `${some.join(', ')} and ${more} more` : some.length > 1 ? `${some.slice(0, -1).join(', ')} and ${some.at(-1)}` : some[0] }
function lookedUp(looks) {
  const of = what => [...new Set(looks.filter(s => s.what === what).map(s => `“${curly(brief(s.text.replace(/^([\w.]+):(?=\w)/, ''), 90))}”`))], asked = looks.filter(s => s.what === 'search').length, out = []
  if (asked) out.push(asked > 1 ? `searches ${asked} times, first for ${of('search')[0]}` : `searches for ${of('search')[0]}`)
  if (of('read').length) out.push(`reads ${several(of('read'))}`)
  if (of('look up').length) out.push(`looks up ${several(of('look up'))}`)
  if (of('list').length) out.push(`reads what is in ${several(of('list'))}`)
  if (of('add').length) out.push(`adds ${several(of('add'))}`)
  return out.join(', then ') + '.'
}
/* about: {before: the old answer, run: the run, link: true if the last row leads to the desk} */
function walkRow(row, about = {}) {
  const {run = {}} = about, no = NO.includes(row.what), text = row.text ? plainly(row.text) : '', body = el('div'), li = el('li', no ? 'no' : ''), maker = row.maker ? 'from another maker, ' : ''
  let who = {page: 'The page changed', agent: 'The agent', code: 'Plain code', 'second model': 'A second model', 'Future AGI': 'Future AGI', person: 'You'}[row.who] || row.who
  const say = words => { body.append(el('p', '', words)) }, desk = words => { const p = el('p', '', words + ' '), a = el('a', '', 'Open this one on the desk'); a.href = '/desk#' + run.answer; if (about.link && run.answer) p.append(a); body.append(p) }
  if (row.what === 'looks') say(lookedUp(row.looks))
  else if (row.what === 'plan') say(curly(row.text.startsWith('changed ') ? `changes its plan ${row.text.slice(8)}` : `first names what the answer has to settle: ${row.text}`))
  else if (row.what === 'draft') {
    const p = row.final ? written(`“${row.text}”`, about.before || '') : el('p', 'print'), at = row.wrong ? row.text.indexOf(row.wrong) : -1
    if (!row.final) at < 0 ? p.append(`“${row.text}”`) : p.append('“' + row.text.slice(0, at), el('del', '', row.wrong), row.text.slice(at + row.wrong.length) + '”')
    p.classList.remove('long'); body.append(p)
  }
  else if (row.what === 'overtaken') { who = 'Nobody'; say(`decided before the pages changed again. It was tested once more on ${row.text}.`) }
  else if (row.what === 'disputed' && about.disputed?.lines.length) { say('The pages do not agree.'); for (const l of about.disputed.lines) say(`“${l.page}” says${inTable(l) ? ' in a table' : ''}: “${curly(l.text)}”`) }
  else if (row.who === 'page') { if (row.what !== 'line gone') who = 'The page'; say(row.what === 'line gone' ? row.text ? `The line under this answer is gone: “${curly(brief(row.text))}”` : 'A line under this answer is gone.' : row.text ? `says something else: “${curly(brief(row.text))}”` : 'says something else.') }
  else if (row.who === 'code') say({
    passed: /^every /.test(row.text || 'every ') ? 'compares every number, unit and name in it with the page, and lets it pass.' : `lets it pass: ${brief(row.text)}.`,
    'look again': `sends the agent back to look again. ${text}`, 'taken back': `takes the old answer back. ${text}`, disputed: `The pages do not agree. ${text}`, 'held back': `holds this answer back. ${text}`, 'left out': `leaves something out. ${text}`, 'starts over': `starts over. ${text}`, calls: `compares the calls with the new release. ${text}`, 'goes on': `goes on. ${text}`,
  }[row.what] ?? text)
  else if (row.who === 'second model') say({
    'no objection': `${maker}has no objection. It can only object, never approve.`, objects: text || 'It objects.', 'no reply': `gave no reply. ${text}`,
    'still says it': `${maker}finds the same thing on the page in new words.`, 'no longer says it': `${maker}compares the old answer with the page. ${text}`,
    'it matters': `finds that this person still needs to know. ${text}`, 'it does not matter': `finds that nothing changes for this person. ${text}`,
  }[row.what] ?? text)
  else if (row.who === 'Future AGI') say(({
    grounded: `finds it grounded in the page${row.score === undefined ? '' : `, ${(+row.score).toFixed(1)} of 1`}.`, 'not grounded': text || 'The page does not say this.', 'not asked': noVerdict(row.text),
    'rightly taken back': 'agrees that the page no longer says it.', 'still on the page': text || 'The page still says it.',
  }[row.what] ?? text) + (run.trace && ['grounded', 'rightly taken back'].includes(row.what) ? ` The whole run was trace ${run.trace.slice(0, 8)} there.` : ''))
  else if (row.what === 'gives up') say(row.after === 'disputed' ? 'does not choose between them.' : `finds nothing that settles it. ${text}`)
  else if (row.what === 'question') { who = 'A person'; say(`asks: “${row.text}”`) }
  else if (row.what === 'note') { who = 'A person'; say(`says that the answer is not right: “${row.text}”`) }
  else if (row.what === 'waiting') desk('approve the message, change it, or decline it.')
  else if (row.what === 'approved' && run.ended === 'confirmed') { who = 'Nobody'; say('has to do anything. The old answer still holds, so it stays, and no message goes out.') }
  else if (row.what === 'approved') { who = 'A script'; desk('approved it for this recording. In use, a person does.') }
  else if (row.what === 'declined') { who = 'A person'; desk('declined it, so no message goes out.') }
  else if (row.what === 'needed') desk(`decide. ${row.told ? 'The pages do not settle it.' : text}`)
  else say(text)
  li.append(el('span', 'time', seconds(row.at || 0)), el('b', 'who', no ? who + ' says no' : who), body)
  return li
}
function walk(list, about) {
  const box = el('ol', 'walk'), rows = stepsOf(list), second = rows.find(r => ['no objection', 'still says it', 'no longer says it'].includes(r.what))
  if (second) second.maker = true  // said once is enough
  rows.forEach((row, i) => { if (row.what === 'gives up') row.after = rows[i - 1]?.what; if (row.what === 'needed') row.told = rows.slice(0, i).some(r => ['gives up', 'disputed'].includes(r.what)) })
  box.append(...rows.map(row => walkRow(row, about))); return box
}
/* "200 pulls per 6 hours" as an editor would write it above a line: "200 per 6 hours" */
const shortAmount = text => text.replace(/^(\S+) .*?\b((?:per|an?|every) .+)$/, '$1 $2')
/* The text before this repair, the text it wrote, and the lines it stands on */
function around(a, id) {
  const r = a.repairs.find(x => x.id === id) || a.repairs.at(-1), earlier = a.repairs.filter(x => x.id < (r?.id || 0) && x.approval === 'approved' && x.status === 'repaired').at(-1)
  return {before: earlier ? said(earlier.message).answer : a.original_body || a.body, after: r?.status === 'repaired' ? said(r.message).answer : '', lines: (r?.proof.lines || []).map(l => l.text).join(' '), repair: r}
}
/* "22 February 2025", and only "22 February" if the date before it is of the same year */
const shortDay = (date, before) => { const all = day(date); return before?.slice(0, 4) === date.slice(0, 4) ? all.replace(/ \d{4}$/, '') : all }
/* One answer that was corrected more than once: the first text, with what came after written above the words it replaced, the newest on top.
   texts: [{text, amount}] as story.question.texts, the first is what the bot said. A text without words means that the answer was taken back. */
function stacked(texts) {
  const first = texts[0], later = texts.slice(1), now = texts.at(-1), box = el('p', 'print'), day = text => phrases(text).find(f => f.day)?.words || ''
  if (!later.length) { box.append(first.text); return box }
  const mark = (tag, n, ...inside) => { const node = el(tag); node.append(...inside); node.style.setProperty('--n', n); return node }, at = first.amount ? first.text.indexOf(first.amount) : -1
  const over = later.map(t => shortAmount(t.amount || '')).filter((a, i, all) => a !== (i ? all[i - 1] : shortAmount(first.amount || '')) || !a), rows = []
  over.forEach((amount, i) => { if (amount) rows.unshift(mark('ins', 2 * i + 1, i < over.length - 1 ? mark('del', 2 * i + 2, amount) : amount)) })
  const pile = (words, layers) => { if (!layers.length) return mark('del', 0, words); const node = el('span', 'twice'); node.append(...layers, mark('del', 0, words)); return node }
  const old = day(first.text), fresh = day(now.text), parts = []
  if (old && old !== fresh) parts.push({at: first.text.indexOf(old), words: old, layers: fresh ? [mark('ins', 1, fresh)] : []})
  if (at >= 0 && over.length) parts.push({at, words: first.amount, layers: rows})
  if (!parts.length) { box.append(now.text ? first.text : mark('del', 0, first.text)); return box }
  let from = 0
  for (const part of parts.sort((a, b) => a.at - b.at)) { if (part.at < from) continue; box.append(first.text.slice(from, part.at), pile(part.words, part.layers)); from = part.at + part.words.length }
  box.append(first.text.slice(from)); return box
}
