// The operator's desk. It stands in a function of its own, so that no name in it can clash with common.js or recording.js.
;(() => {
let data, story = null, every = [], byAnswer = new Map(), piles = {}  // piles: what waits, sorted by what it needs
let chosen = '', held = '', shown = '', pile = '', dayOpen = '', first = null, moved = 0, arrived = 0, playing = false, look = null
let unfilled = false  // an empty pile was pressed, so no card stands beside it
const titles = new Map(), twins = new Map(), MOST = 200  // MOST: a longer list helps nobody, and a browser gets slow
const QUESTION = 'q-'  // a card is an answer, or a question that nobody answered yet

/* Words */
const num = n => n.toLocaleString('en')
const clock = at => new Date(at).toISOString().slice(11, 16) + ' UTC'  // of the same clock as day(). An hour of the reader's own could belong to another day
const dayAndHour = at => `${day(at, 'short')}, ${clock(at)}`
const be = (n, one, many) => n === 1 ? one : many
const total = rows => rows.reduce((n, r) => n + (r.answers || 1), 0)  // one card may stand for the same answer to many people
const people = rows => new Set(rows.map(r => r.who)).size + rows.reduce((n, r) => n + Math.max(0, (r.letters || 1) - 1), 0)  // one person may have several answers
const upper = text => text.replace(/^[a-z]/, c => c.toUpperCase())
const full = text => /[.!?…]["”)]?$/.test(text.trim()) ? text.trim() : text.trim() + '.'
const curly = text => text.replace(/(^|[\s([])"/g, '$1“').replace(/"/g, '”')
const plain = text => full(upper(curly(text.replace(/ \([A-Z][A-Za-z]+(?:Exceeded|Error|Exception|Timeout)\)/g, '').replace(/`([^`]*)`/g, '“$1”').trim())))  // the name of an error is for the log
const cut = (text, most) => text.length <= most ? text : text.slice(0, most).replace(/[\s,;:]+\S*$/, '') + ' …'
const title = q => q.split('\n')[0].replace(/\[(question|bug|documentation|feature request)\]:?\s*/i, '').trim() || 'No title'
const named = version => data.pages && version ? dated(version) : version
const dateOf = version => version.split('.').slice(0, 3).map(x => x.padStart(2, '0')).join('-')
const soon = (date, before) => before && before.slice(0, 4) === date.slice(0, 4) ? day(date).replace(/ \d{4}$/, '') : day(date)  // the year stands there only where it changes
const button = (text, cls, press) => { const b = el('button', cls, text); b.type = 'button'; if (press) b.onclick = press; return b }
const alarm = () => { const p = el('p', 'problem'); p.setAttribute('role', 'alert'); return p }
const link = (text, url) => { const a = el('a', '', text); a.href = url; a.rel = 'noreferrer'; a.target = '_blank'; return a }
const fold = (cls, text, ...inside) => { const box = el('details', cls); box.append(el('summary', '', text), ...inside); return box }
const small = () => innerWidth <= 900
const me = () => { try { return $('by').value.trim() } catch { return '' } }

/* What somebody has typed and not sent, by card and box. It outlives another card, Escape and a reload of the page. */
let drafts = {}; try { drafts = JSON.parse(sessionStorage.getItem('putright drafts')) || {} } catch {}  // some browsers keep nothing
const keepDrafts = () => { try { sessionStorage.setItem('putright drafts', JSON.stringify(drafts)) } catch {} }
const draftsOf = card => Object.keys(drafts).filter(k => k.startsWith(card + ' '))
const drop = card => { for (const k of draftsOf(card)) delete drafts[k]; keepDrafts() }
/* box: 'answer', 'note', 'why' or 'words 7', where 7 is the correction whose words they are */
function remembers(input, box, now = '') {
  const key = `${chosen} ${box}`, typed = input.oninput
  input.defaultValue = now; input.value = drafts[key] ?? now
  input.oninput = event => { typed?.(event); if (input.value.trim() && input.value !== now) drafts[key] = input.value; else delete drafts[key]; keepDrafts() }
}
/* What a repair is */
const ready = r => r?.status === 'repaired' || r?.status === 'taken back'
const undecided = r => r?.approval === 'waiting' && ready(r)
const did = r => r.status === 'taken back' ? 'Taken back' : (r.proof || r).still_true ? 'Still true' : 'Corrected'
const told = r => r.source !== 'history' && r.action === 'tell' && ready(r) && !r.blocked
const going = id => !!data.work.running || data.work.again.includes(id) || id in data.work.steps
/* Where the page says again what the old answer says. The same sentences may only have got another heading, and then the card calls them the same further down as well */
const place = ({p, detail}) => detail.lines?.length && detail.lines.every(l => p.lines?.some(now => now.text === l.text)) ? 'under another heading' : 'in other lines'
const quietly = c => ({'Taken back': 'Nobody is messaged. If you approve, the old answer is taken back, and the bot has none then.', 'Still true': `Nobody is messaged. The page still says it, ${place(c)}.`})[did(c.r)]
  || `Nobody is messaged. If you approve, the stored answer is corrected${data.pages ? '' : ', and new questions about the same thing can use it'}.`
function outcome(r) {
  const by = r.decided_by === 'Putright' ? ' by Putright itself' : r.decided_by ? ` by ${r.decided_by}` : ''  // an older ledger does not say who decided
  if (r.approval === 'declined') return `${r.method === 'none' ? 'Closed' : 'Declined'}${by}. Nothing was sent or changed`
  if (!r.sent) return `${by && did(r) === 'Still true' ? 'Found still true' : did(r)}${by}. ${r.action === 'tell' && r.source === 'history' ? 'Not sent: this person is from public history' : 'Nobody was messaged'}`
  if (r.source === 'file' && data.recorded) return r.seen ? `Approved${by}. You have read it as this person` : `Approved${by}. Your helpdesk or your bot can send it now`
  if (r.source === 'file') return `Approved${by}${r.unsent ? ', and not sent yet' : r.collected ? ', and collected for sending' : r.collected === '' ? ' for sending' : '. Neither your bot nor a download has collected it yet'}`
  return r.seen ? `Sent${by}, and the person has seen it` : `Sent${by}. The person has not opened the page yet`
}
/* First the letters that take an answer back: these people go by something that no page says, and the bot has nothing to tell them. Then those about a changed figure. */
const urgent = r => r.status === 'taken back' ? 2 : figures(r.changed || '').length ? 1 : 0

/* Draws again only when something changed, so focus and scrolling stay where they are */
function only(node, key, make) {
  const now = JSON.stringify(key)
  if (node.dataset.key === now) return
  const focused = node.contains(document.activeElement) && document.activeElement.dataset.id
  node.dataset.key = now; node.replaceChildren(...make())
  if (focused) node.querySelector(`[data-id="${CSS.escape(focused)}"]`)?.focus()
}

/* ---- The top: what waits, and what is wrong with this copy ---- */
function drawTop() {
  const busy = data.work.running, all = data.cells.length, tell = piles.tell.rows.filter(x => told(x.r)), quiet = piles.quiet.rows, read = piles.read.rows
  const n = ['tell', 'read', 'questions', 'quiet'].reduce((sum, id) => sum + piles[id].rows.length, 0), person = total(read.filter(x => x.r).map(x => x.r)), unsettled = total(data.to_read), left = total(data.pending)
  const untested = data.cells.filter(c => state(c) === 'waiting').length, tested = Object.values(data.work.checked).length, mine = total(every.filter(r => r.after_release === data.release && r.method !== 'none')), testing = busy.startsWith('Re-testing'), repairing = busy.startsWith('Repairing')
  document.body.classList.toggle('guest', data.looking_only)
  $('headline').textContent = busy ? data.pages ? busy.replace(/ on ([\d.]+)$/, (_, v) => ' against the pages of ' + dated(v)) : busy
    : n ? `${count(n, 'card')} ${be(n, 'waits', 'wait')} for your decision` : untested ? `${count(untested, 'answer')} ${be(untested, 'is', 'are')} not tested yet` : all ? 'Nothing waits for you' : 'No answer is on record yet'
  const owing = data.owed.reduce((sum, o) => sum + o.people, 0)
  const lines = testing ? [`${tested.toLocaleString('en')} of ${all.toLocaleString('en')} tested. ${Object.values(data.work.checked).filter(v => v === 'broken').length} broken so far.`] : [
    repairing && `${num(mine)} done, ${num(left)} to go.`,
    tell.length && `${count(people(tell.map(x => x.r)), 'person', 'people')} will get a message.`,
    quiet.length && `${num(total(quiet.map(x => x.r)))}${tell.length ? ' more' : ''} ${be(total(quiet.map(x => x.r)), 'changes', 'change')} only the stored answer.`,
    person && `${num(person)} ${be(person, 'needs', 'need')} a person.`, left && !repairing && `${num(left)} ${be(left, 'has', 'have')} no correction yet.`,
    unsettled && `${count(unsettled, 'answer')} ${be(unsettled, 'is', 'are')} for you to read.`, data.questions.length && `${count(data.questions.length, 'question')} ${be(data.questions.length, 'is', 'are')} open.`, untested && n && `${count(untested, 'answer')} ${be(untested, 'is', 'are')} not tested yet.`, owing && `${count(owing, 'person', 'people')} ${be(owing, 'is', 'are')} still owed an answer.`]
  if (data.work.provider_pause) lines.push(`The AI provider has asked us to wait. The work goes on by itself in about ${count(Math.ceil(data.work.provider_pause), 'second')}.`)
  $('under').textContent = lines.filter(Boolean).join(' ') || (busy || untested ? '' : every.some(r => r.approval !== 'waiting') ? 'You have decided on every correction.' : all ? `All ${all.toLocaleString('en')} answers were tested on ${data.pages ? 'the pages of ' : ''}${named(data.release)}.` : '')
  $('recorded').hidden = !data.recorded; $('again').hidden = !data.own_copy || !(every.some(r => r.approval !== 'waiting' && r.decided_by !== 'Putright') || data.cells.some(c => c.by_hand))
  const bar = $('bar'); bar.hidden = !testing && !repairing; bar.max = (testing ? all : mine + left) || 1; bar.value = testing ? tested : mine
  for (const n of $('hints').querySelectorAll('.for-a-team')) n.hidden = data.recorded  // nobody shares a recording
  drawNotices(busy)
}
/* Each notice says what is the matter and what to do about it */
function drawNotices(busy) {
  const ask = data.asks_first, waits = total(data.pending)
  const itself = (some, all) => data.next_try && some && !busy ? ` The program tries ${some < all ? `${num(some)} of them ` : ''}again by itself at ${clock(data.next_try)}.` : ''  // some: how many of all it takes up. The others wait for a person
  const key = data.no_key ? 'no key for an AI model is set. Copy .env.example to .env, put the key there and start again.' : `${data.why_unread}.`
  const list = [
    data.looking_only && ['You can look at everything here. Deciding, sending back and loading a new version need the key of the operator.'],
    data.forgets && ['This browser keeps no data for this site, so your decisions last only until you leave this page.'],
    data.why_empty && !busy && [data.why_empty],
    !data.why_empty && !busy && !data.cells.length && ['Past answers come from your bot, from a file, or from visitors who ask on this site.', '', 'How to give them to Putright', '/connect'],
    data.unread && !busy && [`${count(data.unread, 'past answer')} could not be read, because ${key}${itself(data.unread_by_itself, data.unread)}`, 'Read them now'],
    ask && !busy && [`${count(ask.done + ask.left, 'different answer')} need the agent on this version. ${num(ask.done)} ${be(ask.done, 'is', 'are')} done, and the agent does not go on without you.`, onward(ask), '', '', true],
    data.can_carry_on && !data.unread && [ask ? 'Some other work stopped before it was done.' + itself(1, 1) : waits ? `${count(waits, 'answer')} ${be(waits, 'has', 'have')} no correction yet, because the work stopped.${itself(total(data.pending.filter(p => p.by_itself)), waits)}` : 'Some work stopped before it was done.' + itself(1, 1), 'Carry on'],
    data.no_key && !data.unread && !data.why_empty && !data.looking_only && ['No key for an AI model is set, so the agent cannot work here. You can still decide and write.'],
  ].filter(Boolean)
  only($('notices'), list, () => list.map(([text, act, words, to, more]) => {
    const p = el('p', 'notice', text + ' ')
    if (to) { const a = el('a', '', words); a.href = to; p.append(a) }
    if (act && !data.looking_only) p.append(button(act, 'link', event => carryOn(event.target, more)))
    return p
  }))
}
/* The agent has worked on as many different answers as it may alone. Pressing this is the yes to the next ones, and no other button is. */
const onward = ask => ask.next < ask.left ? `Carry on with the next ${num(ask.next)}` : ask.left === 1 ? 'Carry on with the last one' : `Carry on with the other ${num(ask.left)}`
async function carryOn(pressed, more) {
  pressed.disabled = true; $('problem').textContent = ''
  try { await send('/api/carry-on', more ? {more} : undefined); shown = ''; await refresh() } catch (e) { $('problem').textContent = e.message }
  pressed.disabled = false
}

/* ---- The line of days ---- */
const STATES = {wait: 'waiting for your decision', person: 'left to a person', unsure: 'for you to read', done: 'corrected', kept: 'still true, on other lines', taken: 'taken back', '': 'still true, nothing changed', read: 'read by you, and right', broken: 'broken, not corrected', waiting: 'not tested yet'}
function state(cell) {
  const r = byAnswer.get(cell.same_as || cell.id)
  if (r && r.approval !== 'declined') return r.approval === 'approved' ? cell.decided || 'done' : ready(r) ? 'wait' : 'person'
  if (data.work.running.startsWith('Re-testing') && !data.work.checked[cell.id]) return 'waiting'
  return {broken: 'broken', 'already broken': 'broken', unknown: 'unsure', corrected: cell.decided || 'done', unchecked: 'waiting'}[cell.status] ?? (cell.by_hand ? 'read' : cell.partly ? 'unsure' : '')
}
const LIVE = 'live', wasTested = version => !data.tested || data.tested.includes(version)  // an older ledger does not say
/* Each stop: {id, date or name, text, here}. The recording knows what happened on every day, a live copy knows the version it stands on */
function stops() {
  const n = ['tell', 'read', 'questions', 'quiet'].reduce((sum, id) => sum + piles[id].rows.length, 0), waits = n ? `${count(n, 'card')} ${be(n, 'waits', 'wait')} for you` : 'Nothing waits for you'
  if (story?.days?.length) return story.days.map((d, i) => {
    const of = d.check ? 0 : d.answers.stood + d.answers.broke + d.answers.open, here = d.day === data.day, person = d.ends?.['left to a person']
    const text = d.check ? `${d.still} of ${d.of} answers still stand` : here ? waits : d.disputed?.length ? `Two pages disagree: ${person || d.disputed.length} left to a person`
      : i ? `${d.answers.broke} of ${of} did not hold any more` : `${count(of, 'answer')} checked, ${d.answers.broke} did not hold`
    return {id: d.day, name: soon(d.day, story.days[i - 1]?.day), text, here, d}
  })
  const at = data.releases.indexOf(data.release), from = Math.max(0, at - 2), near = data.releases.slice(from, at + 2), later = data.releases.length - at - 1
  return [...near.map((v, i) => ({id: v, name: data.pages && v.split('.').length === 3 ? soon(dateOf(v), i && dateOf(near[i - 1])) : named(v), here: v === data.release,
    text: v === data.release ? waits : from + i < at ? wasTested(v) ? 'Tested before' : 'Skipped' : later > 1 ? `Not tested yet, and ${later - 1} after it` : 'Not tested yet'})),
    ...(data.live ? [{id: LIVE, name: 'The live pages', text: data.work.looking ? 'Reading them now' : 'Look whether they have changed'}] : [])]
}
function drawDays() {
  const list = stops()
  if (!list.some(s => s.id === dayOpen)) dayOpen = ''
  only($('days'), [dayOpen, list.map(s => [s.id, s.text, s.here])], () => list.map(s => {
    const li = el('li', s.here ? 'here' : ''), b = button('', '', () => openDay(s.id))
    const name = el('b', '', s.name); name.dataset.short = s.name.replace(/([A-Z][a-z]{2})[a-z]+(?= \d{4}$|$)/, (whole, month) => /^\d/.test(s.name) ? month : whole)  // five days side by side on a phone
    b.dataset.id = s.id; b.setAttribute('aria-pressed', dayOpen ? dayOpen === s.id : !!s.here); b.setAttribute('aria-label', `${s.name}. ${s.text}`); b.append(name, el('span', '', s.text)); li.append(b); return li
  }))
  $('split').hidden = !!dayOpen || !data.cells.length; $('day').hidden = !dayOpen
  const s = list.find(s => s.id === dayOpen)
  if (s) only($('day'), [s.id, s.text, data.work.looking, !!data.work.running, look, data.cells.length, totals()], () => [...(s.d ? toldDay(s) : liveDay(s)), button(!data.cells.length ? 'Back' : `Back to the cards${s.here ? '' : ` of ${list.find(x => x.here)?.name || 'today'}`}`, 'plain', () => openDay(''))])
}
const totals = () => { const n = {}; for (const c of data.cells) { const k = state(c); n[k] = (n[k] || 0) + 1 } return n }
/* The day it stands on is the one with the cards. Pressed once more, it tells what happened that day. */
function openDay(id) {
  const here = stops().find(s => s.here)?.id
  dayOpen = id === dayOpen ? '' : id === here && dayOpen ? '' : id
  look = null; $('problem').textContent = ''
  drawDays()
  if (dayOpen) $('day').focus({preventScroll: true})
}
const numbers = (list, about) => { const dl = el('ul', 'numbers'); if (about) dl.append(el('li', '', about)); for (const [n, text] of list) if (n) { const li = el('li'); li.append(el('b', '', n.toLocaleString('en')), ' ' + text); dl.append(li) } return dl }
function quoted(lines, links) {
  const box = el('div', links ? 'near' : 'pair')
  for (const l of lines) { const q = el('blockquote'); const at = el('p', 'where'), url = links && data.addresses[l.page]; at.append(url ? link(l.page, url) : l.page); const p = el('p'); if (inTable(l)) p.append(el('span', 'where', 'From a table on the page: ')); p.append(`“${l.text}”`); q.append(p, at); box.append(q) }
  return box
}
function toldDay({d, here}) {
  const out = [el('h2', '', day(d.day))]
  if (d.check) {
    const gone = Object.keys(d.answers || {}).filter(id => !d.answers[id].holds && !d.answers[id].back).map(id => ({answer: id, question: (story.runs.findLast(r => r.answer === id) || (story.answers || []).find(a => a.answer === id) || byAnswer.get(id))?.question || titles.get(id) || `An answer of ${day(data.cells.find(c => c.id === id)?.answered || d.day)}`}))
    out.push(el('p', '', d.note || 'The live pages, read again without a model.'), numbers([[d.still, `${be(d.still, 'answer still stands', 'answers still stand')}, in the same words or in new ones`], [d.of - d.still, `${be(d.of - d.still, 'has', 'have')} no line there any more`], [d.back?.still, `${be(d.back?.still, 'was taken back, and is still not on the page', 'were taken back, and are still not on the page')}`], [d.back && d.back.of - d.back.still, 'taken back, and on the page again']]))
    out.push(source(d, 'Open the live page'))
    if (gone.length) out.push(fold('', `The ${count(gone.length, 'answer')} without a line`, cards(gone.map(r => [r.answer, r.question, '']))))
    return out
  }
  const e = d.ends || {}, what = source(d, 'See the change')
  if (d.lines.gone || d.lines.new) what.append(` ${count(d.lines.gone, 'line')} went, and ${d.lines.new.toLocaleString('en')} came.`)
  out.push(el('p', '', d.note), what)
  const asked_ = (story.answers || []).map(a => a.asked).sort()
  if (d === story.days[0] && asked_.length) out.push(el('p', '', `The bot gave these answers between ${soon(asked_[0], asked_.at(-1))} and ${day(asked_.at(-1))}, while this page was in use.`))
  const pairs = new Map()  // the same two lines may leave several answers open
  for (const x of d.disputed || []) { const k = x.lines.map(l => l.text).join('|'); pairs.set(k, [...(pairs.get(k) || []), x]) }
  for (const group of pairs.values()) {
    const box = el('div', 'disputed')
    box.append(el('h3', '', 'These two lines disagree, so the agent did not choose'), quoted(group[0].lines), el('p', '', `Left to a person: ${group.map(x => `“${x.question}”`).join(', ')}`)); out.push(box)
  }
  out.push(numbers([[d.answers.stood, `${be(d.answers.stood, 'answer', 'answers')} stood`], [d.answers.broke, 'did not hold'], [d.answers.open, `${be(d.answers.open, 'stays', 'stay')} open, because no line settles ${be(d.answers.open, 'it', 'them')}`]], 'Tested again:'))
  const carried = d.carried || 0, fresh = d.answers.broke - carried
  if (carried) out.push(el('p', '', `Of the ${d.answers.broke} that did not hold, ${fresh} ${be(fresh, 'is', 'are')} new. The other ${carried} ${be(carried, 'has', 'have')} a correction from an earlier day that still holds, and it still waited for you.`))
  if (fresh > 0) out.push(numbers([[e.corrected, 'to correct'], [e.confirmed, STATES.kept], [e['taken back'], 'to take back'], [e['left to a person'], 'to leave to a person']], `What the agent proposed for ${fresh === 1 ? 'the new one' : `the ${fresh}`}:`))
  if (d.seconds) out.push(el('p', 'note', `The work took ${d.seconds < 100 ? count(Math.round(d.seconds), 'second') : count(Math.round(d.seconds / 60), 'minute')}.${!here && d.decided?.by_script ? ' The recording script approved the letters of that day. No person read them first.' : ''}`))
  const waited = d.decided?.waiting || 0, twice = d.decided?.tested_again || 0
  if (!here && waited) out.push(el('p', '', `${count(waited, 'card')} still waited for a decision when the pages changed again. ${[waited - twice && `${waited - twice === waited ? 'All' : waited - twice} still held.`, twice && `${waited === twice ? be(twice, 'It', 'All of them') : `The other ${twice}`} ${be(twice, 'was', 'were')} tested once more.`].filter(Boolean).join(' ')}`))
  const runs = story.runs.filter(r => r.day === d.day)
  if (runs.length) out.push(fold('', `What the agent worked on: ${count(runs.length, 'answer')}`, cards(runs.map(r => [r.answer, r.question, `${upper(r.ended || r.status)}${r.refused ? `, refused ${times(r.refused)} on the way` : ''}`]))))
  return out
}
const times = n => n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`
const source = (d, text) => { const p = el('p'); if (d.source) p.append(link(text, d.source)); return p }
const cards = list => { const box = el('div', 'cards'); for (const [id, q, text] of list.slice(0, MOST)) { const b = button('', 'item', () => { dayOpen = ''; drawDays(); pick(id) }); b.append(el('b', '', title(q))); if (text) b.append(el('span', '', text)); box.append(b) } return box }
/* A live copy: what it knows about the version in use, and how to get to the next one */
function liveDay(s) {
  const out = [el('h2', '', s.id === LIVE ? s.name : named(s.id))], at = data.releases.indexOf(s.id), now = data.releases.indexOf(data.release), busy = !!data.work.running
  if (s.id === LIVE) {
    out.push(el('p', '', 'Putright reads the pages at their addresses. If they say something else than its newest copy, they become a new version, and you can test every answer on it.'))
    const go = button('Read the live pages', '', event => readLive([])(event)); go.disabled = busy || data.work.looking; if (!data.looking_only) out.push(go)
    if (data.work.looking) out.push(el('p', 'note', 'Reading them now.'))
    if (look) { const p = el('p', '', look.text); if (look.short?.length) p.append(' ', button('Use what is there now', 'link', readLive(look.short))); out.push(p) }
    if (look?.version) out.push(loader([look.version], busy))
    return out
  }
  if (s.here) {
    const found = every.filter(r => r.after_release === data.release && r.method !== 'none'), broke = total([...found, ...data.pending.filter(p => p.tested_on === data.release)].filter(r => r.verdict === 'broken')), wrong = total(found.filter(r => r.verdict === 'already broken')), all = data.cells.length
    out.push(el('p', '', broke ? data.pages ? `The lines under ${count(broke, 'answer')} ${wrong ? 'that had held before ' : ''}are gone from these pages or have moved.` : `${data.package} ${data.release} broke ${broke} of ${count(all, 'stored answer')}.` : `${count(all, 'answer')} on record.`))
    if (wrong) out.push(el('p', '', `${wrong} of ${count(all, 'stored answer')} ${be(wrong, 'was', 'were')} wrong from the start.`))
    const n = totals(), said = data.pages ? STATES : {...STATES, '': 'still pass their check', unsure: 'could not be checked'}, box = numbers(Object.keys(STATES).map(k => [n[k], said[k]])); box.id = 'legend'; out.push(box)
  } else if (at < now) {
    const then = [...every, ...past].filter((r, i, all) => r.after_release === s.id && all.findIndex(x => x.id === r.id) === i)
    readPast()
    out.push(el('p', '', !wasTested(s.id) ? 'This version was skipped. No answer was tested on it.' : then.length ? 'The answers were tested on this version before. This is what was decided then.' : 'The answers were tested on this version before. No correction was decided on it.'),
      ...(then.length ? [cards(then.map(r => [r.answer, r.question, outcome(r) + '.']))] : []))
  } else out.push(el('p', '', 'Your answers were not tested on this version yet.'), loader(data.releases.slice(now + 1), busy))
  return out
}
function loader(versions, busy) {
  const form = el('form', 'load'), go = el('button', '', 'Load it and test every answer again'), which = el('select')
  which.setAttribute('aria-label', 'Which version'); which.append(...versions.map(v => { const o = el('option', '', named(v)); o.value = v; return o })); which.value = versions[0]
  go.disabled = busy
  form.append(...(versions.length > 1 ? [which] : []), go)
  form.onsubmit = async event => {
    event.preventDefault(); go.disabled = true; $('problem').textContent = ''
    try { await send('/api/release', {version: versions.length > 1 ? which.value : versions[0]}); chosen = ''; pile = ''; shown = ''; dayOpen = ''; tell(); await refresh() } catch (e) { $('problem').textContent = e.message; go.disabled = false }
  }
  return data.looking_only ? el('p', 'note', 'Loading it needs the key of the operator.') : form
}
const readLive = accept => async event => {
  event.target.disabled = true; $('problem').textContent = ''
  try {
    const seen = await send('/api/look', {accept}), kept = Object.keys(seen.kept).filter(f => !seen.short.includes(f)).length
    look = {version: seen.version, short: seen.short, text: [...seen.notes, kept && `${count(kept, 'page')} could not be read, so the last copy is kept.`,
      seen.short.length && `${seen.short.join(' and ')} came back very different. That can be a fault, so the last copy is kept until you say otherwise.`].filter(Boolean).join(' ')}
  } catch (e) { $('problem').textContent = e.message }
  await refresh()
}

/* ---- The piles ---- */
const whoAsked = r => `${r.source === 'live' ? 'Live visitor' : r.person}${r.answers > 1 ? ` and ${r.answers - 1} more with the same answer` : ''}${r.answered ? `, ${day(r.answered)}` : ''}`
function progress(id) {
  const steps = data.work.steps[id]
  return !going(id) ? 'Stopped with no correction' : steps?.length ? `Step ${steps.length}: ${(doing[steps.at(-1).step] || 'Working').toLowerCase()}` : steps ? 'Starting' : 'Waiting for the agent'
}
const WHY = {silent: 'No line speaks of it', disputed: 'The lines can be read in more than one way', unchecked: 'An answer could not be checked', 'no model': 'The AI model could not be reached', language: 'Not in English', jumped: 'A figure on the page changed by a lot', lab: 'The test lab was down', error: 'Something went wrong', '': 'No answer passed the checks'}
const askedFor = q => q.kind === 'objection' ? 'Objects to a correction' : WHY[q.why] || WHY['']
function sort() {
  const wait = data.repairs.filter(r => r.approval === 'waiting' && !r.again), fixed = wait.filter(ready), of = (r, text, more) => ({id: r.answer, q: r.question, who: whoAsked(r), text, r, ...more})
  const kindOf = r => r.blocked ? 'Can only be declined' : r.flags?.length ? 'Look first: ' + cut(r.flags[0].split(/(?<=\.) (?=[A-Z])/)[0], 100) : {'Taken back': 'Takes the old answer back', 'Still true': 'Still true, on other lines'}[did(r)]
  const same = r => (r.changed || '').replace(/^[^:]*: /, '')  // the same change stands together, so that one look serves for several
  const work = [...data.repairs.filter(r => r.again), ...data.pending.map(p => ({...p, answer: p.id}))]
  const wrote = r => ({id: r.answer, q: r.question, who: whoAsked(r)}), reads = data.to_read
  const groups = {
    work: [['', work.filter(r => going(r.answer)).sort((a, b) => !!data.work.steps[b.answer] - !!data.work.steps[a.answer]).map(r => ({...of(r, progress(r.answer)), live: true}))]],
    tell: [['', fixed.filter(told).sort((a, b) => urgent(b) - urgent(a) || same(a).localeCompare(same(b))).map(r => of(r, kindOf(r)))]],
    read: [
      ['The page seems to contradict these.', [...reads.filter(r => r.harm), ...reads.filter(r => r.against && !r.harm)].map(r => ({...wrote(r), text: r.harm ? 'About money, a refund, data or security' : ''}))],
      ['No correction passed the test for these.', [...wait.filter(r => !ready(r)).map(r => of(r, r.method === 'none' ? `${saysSo(r)} that it is wrong` : 'Needs a person'))]],
      ['The work on these stopped before a correction was done.', work.filter(r => !going(r.answer)).map(r => ({...wrote(r), text: ''}))],
      ['No line of the page settles these.', reads.filter(r => !r.harm && !r.against && !r.partly).map(r => ({...wrote(r), text: 'Putright could not settle it'}))],
      ['The page settles only a part of these.', reads.filter(r => !r.harm && !r.against && r.partly).map(r => ({...wrote(r), text: 'Names an amount that no line settles'}))]],
    questions: [
      ['These customers say that a correction is not right.', data.questions.filter(q => q.kind === 'objection')], ['The program had no answer to these.', data.questions.filter(q => q.kind !== 'objection')],
    ].map(([about, list]) => [about, list.map(q => ({id: QUESTION + q.id, q: q.question, who: `${q.person.startsWith('visitor-') && q.person.length > 20 ? 'Live visitor' : q.person}, ${day(q.asked)}`, text: askedFor(q), ask: q}))]),
    quiet: [
      ['Nobody is messaged about these, and nothing stands out.', fixed.filter(r => r.together).map(r => of(r, kindOf(r)))],
      ['These need a look of their own.', fixed.filter(r => !told(r) && !r.together).map(r => of(r, r.status === 'taken back' && !r.blocked && !r.flags?.length ? 'Takes the old answer back, and the bot has none then' : kindOf(r)))]],
    owed: [['Still owed an answer. These people were told that we have no better one.', o => !notTold(o)], ['Still owed an answer. The letter that says so has not been taken along yet.', notTold]]
      .map(([about, which]) => [about, data.owed.filter(which).map(o => ({id: o.answer, q: o.question, who: whoAsked(o), text: toldOn(o)}))]),
    done: [['', data.repairs.filter(r => r.approval !== 'waiting').sort((a, b) => (a.decided_by === 'Putright') - (b.decided_by === 'Putright')).map(r => of(r, outcome(r)))],
      ['You read these and said they are right.', data.cells.filter(c => c.by_hand && !c.decided && !c.same_as && !byAnswer.has(c.id)).map(c => ({id: c.id, q: titles.get(c.id) || 'An answer that you read yourself', who: day(c.answered), text: 'Right, you said', hand: true}))]],
  }
  for (const r of [...reads, ...data.repairs]) titles.set(r.answer, r.question)
  for (const o of data.owed) if (!titles.has(o.answer)) titles.set(o.answer, o.question)
  piles = Object.fromEntries(Object.entries(groups).map(([id, list]) => [id, {groups: list.filter(g => g[1].length), rows: list.flatMap(g => g[1])}]))
}
const NAMES = {tell: 'To send', read: 'To read', questions: 'Questions', quiet: 'Quiet', owed: 'Still owed', done: 'Done', work: 'In work'}, WAITS = ['tell', 'read', 'questions', 'quiet'], PASSING = ['owed', 'work']  // PASSING: only there while something is in it
const notYet = () => data.work.running ? 'Nothing is ready yet. The agent is still at work.' : ''
const EMPTY = {
  tell: () => notYet() || (every.some(r => r.approval === 'approved' && r.sent) ? 'Every letter is decided.' : 'No customer has to hear anything.'),
  read() {
    const n = totals(), yours = n.read || 0
    if (n.waiting) return `${count(n.waiting, 'answer')} ${be(n.waiting, 'was', 'were')} not tested yet, so nobody knows whether you have to read ${be(n.waiting, 'it', 'them')}.`
    return yours ? `Nothing is left for you to read. No page settles ${yours} of the answers. You said ${be(yours, 'it is', 'they are')} right.` : 'Nothing is left for you to read.'
  },
  questions: () => data.recorded ? 'No question is open. One that no page answers would stand here.' : 'No question is open. One that no page answers comes here, and so does a customer who objects to a correction.',
  quiet: () => notYet() || 'No stored answer waits for a correction that nobody is told about.',
  done: () => 'You have not decided anything on this version yet.',  // what was decided before a newer one came is not listed any more
  owed: () => 'Nobody waits for a better answer.',
  work: () => 'The agent has nothing to do.',
}
const where = id => Object.keys(NAMES).find(p => piles[p].rows.some(x => x.id === id))
const queue = () => WAITS.flatMap(p => piles[p].rows)
/* What it opens on: the address, else the customer whom the home page follows, else the run that it shows, else the first */
function opensOn() {
  const there = asked(), list = queue(), known = there.startsWith(QUESTION) ? list.some(x => x.id === there) : data.cells.some(c => c.id === there)
  if (known) return there
  const show = list.find(x => x.id === story?.question?.answer) || list.find(x => x.r && x.r.id === story?.show) || list[0]
  return show?.id || piles.work.rows[0]?.id || piles.owed.rows[0]?.id || piles.done.rows[0]?.id || ''
}
function drawQueue() {
  const looked = finding()
  if (unfilled && piles[pile]?.rows.length) unfilled = false
  if (!chosen && !unfilled && !data.work.running.startsWith('Re-testing')) { chosen = first = opensOn(); if (chosen) pile = ''; if (small() && asked() === chosen && chosen) document.body.classList.add('reading') }
  // The pile of the chosen card is open. The card moves to another pile once it is decided, and then its old pile stays open while anything is left in it.
  if (!pile || PASSING.includes(pile) && !piles[pile].rows.length) pile = where(chosen) || WAITS.find(p => piles[p].rows.length) || 'done'
  only($('piles'), [pile, Object.keys(NAMES).map(p => piles[p].rows.length)], () => Object.keys(NAMES).filter(p => !PASSING.includes(p) || piles[p].rows.length).map(p => {
    const b = button(NAMES[p] + ' ', 'pile', () => { hush(); $('find').value = ''; pile = p; const next = piles[p].rows[0]; if (next && !small()) return pick(next.id, true); if (!next && !small()) { unfilled = true; chosen = '' } drawQueue(); return show() })
    b.dataset.id = p; b.setAttribute('aria-pressed', p === pile); b.append(el('b', '', piles[p].rows.length.toLocaleString('en'))); return b
  }))
  const {groups, rows} = piles[pile]
  if (pile === 'done') for (const x of rows.filter(x => x.hand && !titles.has(x.id)).slice(0, 20)) { titles.set(x.id, ''); get('/api/answer/' + x.id).then(a => { titles.set(x.id, a.question); sort(); drawQueue() }).catch(() => {}) }
  drawBulk()
  $('finding').hidden = queue().length + piles.done.rows.length <= 12 && !looked
  if (pile === 'done') readPast()
  if (looked) return drawFound(looked)
  only($('list'), [pile, EMPTY[pile](), past.length, groups.map(([about, list]) => [about, list.length, list.slice(0, MOST).map(x => [x.id, x.q, x.text, x.live, !!draftsOf(x.id).length])])], () => {
    const before = pile === 'done' && past.length ? [fold('', `Decided on earlier versions: ${num(past.length)}`, ...past.slice(0, MOST).map(r => item({id: r.answer, q: r.question, who: whoAsked(r), text: `${data.pages ? 'The pages of ' : ''}${named(r.after_release)}. ${outcome(r)}`, stay: true})))] : []
    if (!rows.length) return [el('p', 'empty', EMPTY[pile]()), ...before]
    const out = []; let left = MOST
    for (const [about, list] of groups) {
      if (about && left) out.push(el('p', 'note', about))
      for (const x of list.slice(0, left)) out.push(item(x))
      left -= Math.min(left, list.length)
    }
    if (rows.length > MOST) out.push(el('p', 'note', `These are the first ${MOST}. ${(rows.length - MOST).toLocaleString('en')} more ${pile === 'done' ? 'are decided too' : 'come up as you decide'}.`))
    return [...out, ...before]
  })
  markRow()
}
const markRow = () => { for (const n of $('list').querySelectorAll('.item')) if ((n.getAttribute('aria-current') === 'true') !== (n.dataset.id === chosen)) n.setAttribute('aria-current', n.dataset.id === chosen) }
/* The customer who is on the phone: every pile at once, by name or by a word of the question */
const finding = () => $('find').value.trim().toLowerCase()
function drawFound(words) {
  const found = [], seen = new Set()
  for (const p of Object.keys(NAMES)) for (const x of piles[p].rows) if (!seen.has(x.id) && words.split(/\s+/).every(w => `${x.who} ${x.q}`.toLowerCase().includes(w))) { seen.add(x.id); found.push({...x, text: `${NAMES[p]}. ${x.text || ''}`.trim()}) }
  only($('list'), [words, found.map(x => [x.id, x.text])], () => found.length ? found.slice(0, MOST).map(item) : [el('p', 'empty', 'No card fits. An answer that still holds and needed no decision has none.')])
  markRow()
}
/* What was decided before the version in use came. Asked for once for each version, when somebody opens a place that shows it */
let past = [], pastOf = ''
async function readPast() {
  if (pastOf === data.release) return
  pastOf = data.release
  try { past = await get('/api/earlier') } catch { past = []; return }
  if (past.length && data) { drawQueue(); drawDays() }
}
function item(x) {
  const b = button('', 'item', () => { hush(); pick(x.id, x.stay) }); b.dataset.id = x.id
  b.append(el('b', '', title(x.q)), el('span', '', x.who)); if (x.text) b.append(el('span', x.live ? 'going' : '', x.text))
  if (draftsOf(x.id).length) b.append(el('span', 'going', 'You have a draft here'))
  return b
}
/* Above the list: what can be done with the pile as a whole */
function drawBulk() {
  const quick = pile === 'quiet' ? piles.quiet.rows.filter(x => x.r.together) : [], alone = pile === 'quiet' ? piles.quiet.rows.length - quick.length : 0, file = pile === 'done' && data.file && !data.looking_only
  const files = pile === 'done' && !data.looking_only ? data.files : []
  $('bulk').hidden = !quick.length && !file && !files.length && !(pile === 'done' && data.held_back)
  only($('bulk'), [pile, quick.map(x => x.r.id), alone, data.file, data.file_new, data.held_back, files, [...twice]], () => {
    const out = [], problem = alarm()
    if (quick.length) {
      const go = button(quick.length > 1 ? `Approve these ${quick.length} together` : 'Approve this one', 'plain')
      go.onclick = work(go, problem, () => send('/api/approve-quiet', {repairs: quick.map(x => x.r.id), by: me()}), reply => ({text: `${count(reply.approved, 'answer')} approved together. Nobody was messaged. You can undo ${be(reply.approved, 'it', 'each one')} under Done.`}))
      out.push(go, problem)
    }
    if (alone) out.push(el('p', 'note', `${alone} ${be(alone, 'has', 'have')} to be decided alone: something about ${be(alone, 'it needs', 'them needs')} your eyes, or the bot has no answer afterwards.`))
    if (file) {
      const p = el('p'), all = data.file, fresh = data.file_new, file = (text, url) => { const a = el('a', '', text); a.href = url; a.addEventListener('click', () => setTimeout(refresh, 700)); return a }  // what is in the file may have gone out, so the cards have to know
      if (fresh && fresh < all) p.append(file(`Download ${count(fresh, 'new correction')}`, '/api/outbox.csv?new=1'), ', or ', file(`all ${num(all)}`, '/api/outbox.csv'), '. The others were collected before.')
      else p.append(file(all === 1 ? 'Download the approved correction' : `Download the ${num(all)} approved corrections`, '/api/outbox.csv'), fresh ? '' : `. ${be(all, 'It was', 'All of them were')} collected before.`)
      out.push(p)
    }
    if (pile === 'done' && data.held_back) out.push(el('p', 'note', `${count(data.held_back, 'approved correction')} ${be(data.held_back, 'is', 'are')} held back, because the newest pages say something else.`))
    if (files.length) out.push(ofFile(files[0], problem), ...(files.length > 1 ? [fold('', `Earlier files: ${files.length - 1}`, ...files.slice(1).map(f => ofFile(f, problem)))] : []), problem)
    return out
  })
}

/* A file that was downloaded. Only a person knows whether its letters went out from it, and until they say so a bot may send them too. */
const twice = new Map()  // a file, and through which channels some of its letters had gone out before. The program says it once, after the click
function ofFile(f, problem) {
  const box = el('div', 'file'), before = twice.get(f.id) || [], from = `The file downloaded ${when(f.at)}`
  const say = (text, cls, sent) => {
    const b = button(text, cls); b.dataset.id = 'file-' + f.id; let asks = false  // not switched off while it asks, or the focus would be lost
    b.onclick = async () => {
      if (asks) return
      asks = true; problem.textContent = ''
      try { const reply = await send(`/api/file/${f.id}/sent`, {sent, by: me()}); twice.set(f.id, sent ? reply.others.map(o => o.sent_by) : []); await refresh() } catch (e) { problem.textContent = e.message }
      asks = false
    }
    return b
  }
  if (f.letters) box.append(el('p', '', `${from} holds ${count(f.letters, 'letter')}. Once you have sent ${be(f.letters, 'it', 'them')}, say so here, or a bot may send ${be(f.letters, 'it', 'them')} again.`), say('I have sent the letters in this file', 'plain', true))
  else if (f.sent) { const p = el('p', '', `${from}: `); p.append(el('b', '', 'Marked as sent.'), ` No bot sends ${be(f.sent, 'it', 'them')} again. `, say('Undo', 'link', false)); box.append(p) }
  else if (!before.length) box.append(el('p', '', `${from}: its letters have gone out another way already, so do not send them from the file.`))
  if (before.length) box.append(el('p', '', `${count(before.length, 'person', 'people')} may have got the letter twice, because ${several([...new Set(before)].map(x => `“${x}”`))} had sent it before.`))
  return box
}

/* ---- Choosing a card ---- */
const asked = () => { try { return decodeURIComponent(location.hash.slice(1)) } catch { return '' } }  // a card has an address of its own: /desk#its-number
const reading = () => document.body.classList.contains('reading')
async function pick(id, stay) {
  // Whoever runs through the list with the arrow keys leaves one step for the Back button, not twenty.
  // On a phone the list and the card are two screens, and the Back button leads to the list.
  const to = '#' + encodeURIComponent(id)
  if (small()) { history[reading() ? 'replaceState' : 'pushState']({list: true}, '', to); document.body.classList.add('reading') }
  else if (id !== chosen) { history[Date.now() - moved > 800 ? 'pushState' : 'replaceState']({}, '', to); moved = Date.now() }
  await turnTo(id, stay)
}
async function turnTo(id, stay) {
  chosen = id; shown = ''; unfilled = false; if (!stay && where(id)) pile = where(id)
  if (dayOpen) { dayOpen = ''; drawDays() }
  // What stands there still belongs to another card, so nothing on it can be pressed until this one has arrived.
  if (id !== held) { $('panel').inert = true; $('panel').classList.add('stale') }
  drawQueue(); await show(); toTop()
  if (small()) $('panel').focus({preventScroll: true})  // the list with the pressed row is out of sight now
}
const leave = () => { document.body.classList.remove('reading'); $('queue').scrollIntoView(); ($('list').querySelector(`[data-id="${CSS.escape(chosen)}"]`) || $('piles').querySelector('button'))?.focus() }
const toTop = () => { if (small() || $('panel').getBoundingClientRect().top < 0) $(!small() ? 'split' : $('said').textContent ? 'said' : 'panel').scrollIntoView() }  // on a phone the line about the last decision would be out of sight
const reason = e => e.message.replace(' Please check what you typed and try again.', '')  // nobody typed anything here
/* What a card looks like depends on this. If it is another one, somebody has decided something. */
const stamp = id => JSON.stringify(id.startsWith(QUESTION) ? [id, piles.questions.rows.some(x => x.id === id)] : [id, byAnswer.get(id), (data.work.steps[id] || []).length, going(id) && !byAnswer.has(id), data.pending.some(x => x.id === id) && [data.asks_first], data.to_read.some(x => x.answer === id), data.questions.some(q => q.answer === id), data.owed.find(o => o.answer === id)])
async function show() {
  const id = chosen, steps = data.work.steps[id] || [], ask = id.startsWith(QUESTION)
  if (playing) return
  if (!id) return standing()
  const key = stamp(id)
  // A redraw would throw away what the operator is typing.
  if (key === shown || (shown && [...$('panel').querySelectorAll('textarea'), ...$('panel').querySelectorAll('input')].some(t => t.value !== t.defaultValue || t === document.activeElement))) return
  try {
    const found = await get(ask ? '/api/question/' + id.slice(QUESTION.length) : '/api/answer/' + id), of = found.kind === 'objection' && found.answer ? await get('/api/answer/' + found.answer).catch(() => null) : null
    if (id !== chosen || key === shown) return
    $('panel').replaceChildren(...(ask ? drawQuestion(found, of) : draw(found, steps)))
  } catch (e) {
    if (id !== chosen) return
    $('panel').replaceChildren(back(), el('p', 'problem', `This card could not be opened. ${reason(e)}`)); $('panel').inert = false; $('panel').classList.remove('stale')
    held = id; return  // shown stays as it is, so the next look at the desk tries again
  }
  if (held !== id) arrived = Date.now()
  shown = key; held = id; $('panel').inert = false; $('panel').classList.remove('stale', 'writing')
  openBox()
}
/* A box with a draft is open again when its card comes back. box: the one that has to be open, with the cursor in it */
function openBox(box) {
  const all = [...$('panel').querySelectorAll('button')], b = all.find(b => b.box && (box ? b.box === box : `${chosen} ${b.box}` in drafts))
  if (b && (box || b.getAttribute('aria-expanded') !== 'true')) b.open(!!box)
}
/* No card is chosen. If nothing at all waits, a desk that is running shows what it watches over, and what to press to see it at work */
async function standing() {
  const all = data.cells.filter(c => !c.same_as), key = JSON.stringify(['standing', unfilled, data.release, all.length, queue().length])
  if (shown === key) return
  shown = key; held = ''; $('panel').inert = false; $('panel').classList.remove('stale', 'writing'); $('panel').replaceChildren()
  if (queue().length || data.recorded || !all.length || data.work.running) return
  const found = (await Promise.all(all.slice(0, 12).map(c => get('/api/answer/' + c.id).catch(() => null)))).filter(Boolean), next = data.releases[data.releases.indexOf(data.release) + 1]
  if (shown !== key) return
  const box = el('div', 'case'), says = {fine: data.pages ? 'Stands on the page' : 'Still passes its check', unknown: 'No line settles it'}
  box.append(el('h2', '', `${count(all.length, 'answer')} ${be(all.length, 'is', 'are')} watched here`), el('p', '', next ? `Press “${data.pages && next.split('.').length === 3 ? soon(dateOf(next), dateOf(data.release)) : named(next)}” above and load it, to see what the next change does to ${be(all.length, 'it', 'them')}.` : data.live ? `Press “The live pages” above, to see whether a change of the pages does anything to ${be(all.length, 'it', 'them')}.` : 'When a new version comes, each of them is tested again.'))
  $('panel').replaceChildren(back(), box, cards(found.map(a => [a.id, a.question, `${a.person}. ${says[a.results.at(-1)?.verdict] || 'Not tested yet'}`])))
}
function back() {
  const b = button('Back to the list', 'link back')
  b.onclick = () => { if (history.state?.list) return history.back(); history.replaceState({}, '', location.pathname); leave() }
  return b
}

/* ---- One answer ---- */
const galley = (text, margin) => { const row = el('div', margin.length ? 'galley' : 'galley alone'), a = el('div'), b = el('div'); a.append(...text); b.append(...margin); row.append(a, b); return row }
const stage = (r, waits) => waits ? r.blocked ? 'Not approved' : 'Not approved yet' : r.approval === 'approved' ? 'Approved' : 'Declined'
const label = r => ({'Taken back': 'Take-back', 'Still true': 'Still true'})[did(r)] || 'Correction'
/* The letter as the person gets it. The answer stands in sight. What this program wrote around it is one click away, unless there is something in it that this program did not write. */
function letter(r, was, family, waits, sent) {
  const box = slip(r.message, was, family, stage(r, waits), label(r), !sent), text = box.querySelector('.prose'), parts = text ? [...text.children] : [], at = parts.findIndex(p => /^(?:The page, as it stood on |You can look for yourself: )/.test(p.textContent))
  if (at < 1) return box
  const rest = parts.slice(at), own = p => p.tagName === 'BLOCKQUOTE' || p.tagName === 'DETAILS' || /^(?:The page, as it stood on |The page of .* said|Before that, it said|You can look for yourself: )/.test(p.textContent) || CLOSING.test(p.textContent)
  const contact = contactAt(rest.map(p => p.textContent)), fine = rest.every((p, i) => own(p) || contact > 0 && i >= contact), end = fold('rest', (sent || did(r) !== 'Still true' ? 'The letter goes on' : 'Stored with it') + ': the lines of the page, where to look, who read it')
  end.open = !fine; end.append(...rest); text.append(end)
  return box
}
/* The repair that this card is about. One from an earlier version that never got a decision is history. */
const about = a => a.repairs.find(x => x.id === byAnswer.get(a.id)?.id) || a.repairs.findLast(x => x.approval !== 'waiting' && x.approval !== 'overtaken')
function draw(a, live) {
  const speaks = data.cells.find(c => c.id === a.id)?.same_as || a.id, pending = data.pending.some(x => x.id === speaks), last = about(a), r = pending && last?.approval !== 'waiting' ? undefined : last  // what was decided on an earlier version speaks of a page that is gone. It is told as what is stored now
  const fixed = ready(r), again = data.work.again.includes(a.id), waits = r?.approval === 'waiting' && !again, p = r?.proof || {}, there = a.results.filter(x => x.release === r?.after_release)
  const check = (fixed && there.filter(x => x.verdict === 'broken').at(-1)) || there.at(-1) || a.results.at(-1), detail = JSON.parse(check?.detail || '{}'), active = again || (pending && going(a.id))
  const card = byAnswer.get(a.id), letters = card?.letters || 1, sent = r && (r.approval === 'approved' ? !!r.sent : told({...r, source: a.source})), byHand = data.to_read.find(x => x.answer === a.id), owes = !waits && data.owed.find(x => x.answer === a.id)
  titles.set(a.id, a.question)
  const c = {a, r, p, fixed, taken: r?.status === 'taken back', again, waits, check, detail, pending, active, letters, sent, card, byHand, owes, run: story?.runs.find(x => x.repair === r?.id && x.answer === a.id && (!p.trace || !x.trace || x.trace === p.trace)), family: data.package.split('-')[0], pages: a.check_kind === 'pages'}
  const out = [top(c)]
  if (active) return [...out, nowDoing(live), traceOf(a.id)]
  if (waits && r.flags?.length) out.push(first3(r.flags))
  if (owes) out.push(stillOwed(owes))
  out.push(...(c.pages ? oldText(c) : oldCode(c)))
  if (fixed && !again) out.push(newText(c), ...(waits && !r.blocked ? careful(c) : []))
  if (r && !fixed && !pending) out.push(stuck(c))
  if (r && !pending) out.push(...planned(c), ...howItGotThere(c), ...given(p))
  if (pending) out.push(stopped(c))
  const bar = settle(c); if (bar) out.push(bar)
  out.push(...facts(c), traceOf(a.id))
  return out.filter(Boolean)
}
const first3 = flags => { const box = el('div', 'flags'), list = el('ul'); list.append(...flags.map(f => el('li', '', f))); box.append(el('h3', '', 'Look at this first'), list); return box }

const notTold = o => o.told === '', toldOn = o => notTold(o) ? 'Not told yet' : o.told ? `Told on ${day(o.told)}` : 'Told'  // approved, and no bot and no file has taken the letter along
/* This person was told not to rely on an answer, and got no other. The lines that come closest are where a better one may be. */
function stillOwed(owes) {
  const box = el('section', 'why')
  box.append(el('h3', '', 'Still owed an answer'), el('p', '', `${notTold(owes) ? 'The letter that says so has not been taken along yet.' : `${toldOn(owes)} that we have no better answer.`}${owes.people > 1 ? ` ${owes.people} people wait for ${notTold(owes) ? 'a better answer' : 'it'}.` : ''}`))
  if (owes.nearby.length) box.append(el('p', '', 'Closest on the pages:'), quoted(owes.nearby, true))
  return box
}
/* Who asked, how many get it, and where the card stands */
function top({a, r, fixed, again, waits, check, pending, active, letters, sent, card, byHand, owes, run}) {
  const box = el('div', 'case'), line = el('p', 'note'), unlike = a.check_data?.before_the_pages, version = named(check?.release)  // unlike: no page of that day speaks of it, so nobody can say that it was wrong then
  box.append(back(), el('h2', '', title(a.question)))
  line.append(`${a.source === 'live' ? 'A live visitor' : a.person} asked, and was answered on ${day(a.answered)}. `); if (a.url) line.append(link('Open the public thread', a.url), ' ')
  box.append(line)
  const n = (card || byHand || data.pending.find(x => x.id === a.id) || owes)?.answers || 1
  if (n > 1) box.append(everybody(r, n, letters, sent && waits))
  if (a.question.trim().includes('\n')) box.append(fold('', 'Read the whole question', el('p', 'whole', a.question)))
  const say = active ? again ? 'The agent is trying again with your note. Nobody hears anything until you approve.' : check?.verdict === 'already broken' ? unlike ? 'It does not match the page. The agent will correct it soon.' : 'Wrong from the start. The agent will correct it soon.' : 'The agent is correcting this answer now. Nobody hears anything until you approve.'
    : pending ? '' : !r ? byHand ? '' : {fine: a.check_data?.by_hand ? 'Putright could not settle this. You read it and said it is right.' : data.pages ? `The page of ${version} still says this.` : `Still passes its check on ${check?.release}.`, broken: data.pages ? `No longer on the page of ${version}.` : `Stopped working on ${check?.release}.`,
      'already broken': data.pages ? unlike ? 'It does not match the page, and is not corrected yet.' : 'Wrong from the start, and not corrected yet.' : 'Already failing before this release, so it is not repaired here.', unknown: data.pages ? 'Putright could not settle this. A person should read it.' : 'Could not be checked.'}[check?.verdict] || 'Not tested yet.'
    : !waits ? outcome({...r, source: a.source}) + '.' : r.blocked ? `${r.blocked} This one can only be declined.` : ''
  if (say) box.append(el('p', 'verdict', say))
  const last = data.events.find(e => e.answer === a.id)  // the newest first
  if (waits && last?.kind === 'error') box.append(el('p', 'verdict', last.text))
  if (r && !waits && !active) {
    const row = el('div', 'actions'), problem = alarm()
    if (r.approval === 'declined' && r.method !== 'none') box.append(el('p', 'note', `${a.source === 'live' ? 'The visitor' : a.person} still has the old answer${/broken/.test(a.status) ? ', and it stays marked as broken' : ''}.${r.proof?.declined_because ? ` The reason that was given: “${r.proof.declined_because}”` : ''}`))
    const can = r.approval === 'declined' ? r.method !== 'none' && a.repairs.at(-1).id === r.id && !r.blocked && a.check_data?.by_hand !== data.release : r.undo && !r.collected
    if (can && !data.work.running.startsWith('Re-testing')) row.append(undo('/api/undo/' + r.id, a.id, problem, r.proof?.by_person))
    if (r.approval === 'approved' && r.collected) box.append(el('p', 'note', r.unsent || !r.sent ? 'The new answer was collected, so this can no longer be undone.' : `The file with this letter was collected ${when(r.collected)}, so it may have been sent, and this can no longer be undone.`))
    box.append(...unused(a.id))
    if (data.recorded && !data.forgets && sent && r.approval === 'approved') { const see = el('a', '', `Read it as ${a.person}`); see.href = '/read?as=' + encodeURIComponent(a.person); row.append(see) }
    if (r.proof?.owed_done && !data.looking_only) { box.append(el('p', 'note', `Marked as done ${when(r.proof.owed_done)}: nobody waits for a better answer here.`)); const b = undo(...reopened(r.id, a.id, problem)); b.textContent = 'Put it back on the list'; row.append(b) }
    if (row.children.length) { row.className += ' acts'; box.append(row, problem) }
  }
  if (!r && !active && a.check_data?.by_hand === data.release && a.check_data.before_by_hand && !data.looking_only) { const problem = alarm(), row = el('div', 'actions acts'); row.append(undo(`/api/by-hand/${a.id}/undo`, a.id, problem)); box.append(row, problem) }
  return box
}
const when = at => `on ${day(at)} at ${clock(at)}`
/* A colleague decided while somebody was typing here. What they typed is still theirs. */
function unused(card) {
  const left = draftsOf(card).map(k => drafts[k]); if (!left.length) return []
  const box = el('div', 'unused'), away = button('Throw them away', 'link'); away.onclick = () => { drop(card); box.remove(); drawQueue() }
  box.append(el('h3', '', 'Your words, which were not used'), ...left.map(text => el('p', 'print', text)), away); return [box]
}
/* The same answer went to several people. Who they are is asked for only when somebody wants to know. */
function everybody(r, n, letters, tells) {
  const box = fold('twins', tells ? `The letter goes to ${letters === 1 ? '1 person' : letters + ' people'}${n > letters ? `, and corrects ${n} stored answers` : ''}` : `${n} people or conversations got the same answer`), list = el('ul')
  box.append(list)
  if (!r) return el('p', 'note', `${n} answers with the same words. What you decide holds for all of them.`)
  box.ontoggle = async () => {
    if (!box.open || list.children.length) return
    list.replaceChildren(el('li', '', 'Reading the names'))
    try {
      if (!twins.has(r.id)) twins.set(r.id, await get('/api/twins/' + r.id))
      const all = twins.get(r.id)
      list.replaceChildren(...all.slice(0, MOST).map(t => el('li', '', `${t.person}, ${day(t.answered)}${t.action === 'tell' ? '' : '. Not messaged: ' + t.action_reason.replace(/ (The stored answer|It) is (corrected|taken back), and nobody is messaged\./, '')}`)), ...(all.length > MOST ? [el('li', '', `and ${all.length - MOST} more`)] : []))
    } catch (e) { list.replaceChildren(el('li', '', `The names could not be read. ${reason(e)}`)) }
  }
  return box
}
/* What was said before, oldest first: the first answer, and every correction that was approved since */
function earlier(a, r) {
  const before = a.repairs.filter(x => x.approval === 'approved' && x.id !== r?.id && (!r || x.id < r.id)), texts = [{at: a.answered, text: a.original_body && a.original_body !== a.body || before.length ? a.original_body || a.body : a.body, first: true}]
  for (const x of before) if (!x.proof.still_true) texts.push({at: data.pages ? dateOf(x.after_release) : x.at.slice(0, 10), version: x.after_release, text: x.message, taken: x.status === 'taken back'})
  return texts
}
const bare = text => said(text).answer || text
const datedBy = t => data.pages ? `with the pages of ${day(t.at)}` : `on ${day(t.at)}`  // the day of the pages, because an answer may be younger than the version it was tested on
/* Shut, each one says what tells most: a figure at its rate, else another figure, else how it begins. A date alone tells nothing. */
function before(texts) {
  return texts.map(t => {
    const words = bare(t.text), n = figures(words).filter(f => f.rate || !isNaN(f.number) || /unlimited/i.test(f.words)), most = n.find(f => f.rate) || n[0]
    const box = fold('then', `${t.first ? `First answered on ${day(t.at)}` : `${t.taken ? 'Taken back' : 'Corrected'} ${datedBy(t)}`}: ${most ? most.words : `“${cut(words, 50)}”`}`)
    box.append(el('p', 'print', words)); return box
  })
}
function oldText(c) {
  const {a, r, p, fixed, taken, again, check, detail} = c, texts = earlier(a, r), last = texts.pop(), old = bare(last.text), shows = fixed && !again, stood = a.check_data || {}, now = shows && r.message ? bare(r.message) : ''
  const whole = shows && taken && !stood.parts?.length, kept = shows && !taken && p.still_true, lines = (p.lines || []).map(l => l.text).join(' ')
  const spoke = check?.verdict !== 'unknown'  // no page ever spoke of it, so no page can have stopped saying it
  const text = whole ? all(old, 'del') : kept ? all(old, 'span', 'stet') : shows && !taken && spoke ? struck(old, now, lines) : all(old), any = text.querySelectorAll('del').length, margin = []
  if (whole) margin.push(el('p', '', 'Struck out as a whole: the page does not say it any more, and nothing took its place.'))
  else if (kept) margin.push(el('p', '', 'Dotted underneath: let it stand. The page has changed and still says this.'))
  else if (any) margin.push(el('p', '', check?.verdict === 'already broken' ? 'Struck out: what the page does not say.' : 'Struck out: what the page does not say any more.'))
  margin.push(...before(texts))
  if (!shows && check?.verdict === 'unknown' && detail.error && !stood.against?.length) { const why = el('p'); why.append(el('b', '', 'Why it is open. '), plain(detail.error)); margin.push(why) }
  if (check?.verdict === 'fine' && detail.checked) margin.push(el('p', '', detail.checked))
  const head = last.first ? texts.length || r ? `What the bot said on ${day(last.at)}` : 'What the bot said' : r?.approval === 'approved' ? 'What was stored before' : `What is stored now, ${last.taken ? 'taken back' : 'corrected'} ${datedBy(last)}`
  const out = [galley([el('h3', '', head), text], margin)]
  if (!r && stood.against?.length > 1) { const box = el('div', 'against'); box.append(el('h3', '', 'More lines that point the other way'), quoted(stood.against.slice(1))); out.push(box) }  // the first one stands above the buttons
  return out
}
function oldCode({a, r, p, fixed, taken, again, check, detail, family}) {
  const texts = earlier(a, r), last = texts.pop(), was = codeOf(last.text), gone = detail.gone || [], margin = [el('p', '', `Last tested on ${r?.before_release || a.results.filter(x => x.verdict === 'fine').at(-1)?.release || a.release}.`)]
  if (gone.length) { const why = el('p'); why.append(el('b', '', `Does not work in ${check.release}: `), names(gone.map(g => g[1] || g[0]), 'struck'), el('span', '', ` from ${[...new Set(gone.map(g => g[0]))].slice(0, 3).join(', ')}`)); margin.push(why) }
  else if (check?.verdict === 'broken') { const why = el('p'); why.append(el('b', '', `Fails on ${check.release}. `), failed(detail.error || '')); margin.push(why) }
  margin.push(...before(texts).map(x => x))
  return [galley([el('h3', '', last.first ? `What the bot said on ${day(last.at)}` : r?.approval === 'approved' ? 'What was stored before' : 'What is stored now'), codeBox(was, fixed && !taken && !again ? r.code : undefined, 'gone')], margin)]
}
function failed(text) {
  const lines = text.split('\n').map(l => l.trim()).filter(Boolean), at = lines.findIndex(l => l.startsWith('The line that failed'))
  return at > 0 && /\w/.test(lines[at - 1]) ? `${lines[at - 1]} ${lines[at]}` : lines[at] || lines.at(-1) || ''
}
function newText(c) {
  const {a, r, waits, sent, letters, family, pages, taken} = c, last = earlier(a, r).pop().text
  const head = r.approval === 'declined' || r.blocked ? 'What was proposed' : sent ? waits ? letters > 1 ? `The letter to ${letters} people` : `The letter to ${a.source === 'live' ? 'the visitor' : a.person}` : 'The letter that was approved' : r.approval === 'approved' ? 'What is stored now' : 'What is stored if you approve'
  const box = letter(r, pages ? last : codeOf(last), pages ? '-' : family, waits, sent); box.id = 'letter'
  return galley([el('h3', '', head), box], [checks(c), ...since(c)])
}
/* Every check under the name of who made it. They are never added up. */
const JUDGES = {'Future AGI': 'Future AGI', 'Future AGI kit': "Future AGI's kit", Putright: "Putright's own checks"}
const judge = e => e.by || (e.name === 'groundedness' ? 'Future AGI' : e.name === 'faithfulness' ? 'Future AGI kit' : 'Putright')  // an older ledger does not say who judged
const points = e => e.score.toFixed(e.score * 10 % 1 ? 2 : 1), spoken = e => upper(e.name.replaceAll('_', ' '))
function checks(c) {
  const {a, r, p, taken, pages, waits, sent} = c, list = el('ul', 'checks'), m = p.marks, add = (name, ...text) => { const li = el('li'); li.append(el('b', '', name + ' '), ...text); list.append(li); return li }
  if (p.edited) add('A person', `changed the words. The numbers and the quoted lines are as they were. ${taken ? 'Nobody checked the other words.' : 'The checks below read the words before that.'}`)
  if (p.by_person) add('A person', 'wrote this. No program has checked it.')
  else if (taken) p.edited || add('Fixed words.', 'No AI wrote this letter.')
  else if (!pages) {
    add('Our code.', p.level_says || (p.kind === 'ran' ? `Tested on ${p.release} with test data.` : `Checked, not run: the imports exist on ${p.release || r.after_release}.`))
    if (r.method === 'agent') add('A second model', ...opinion(p))
  } else {
    const by_code = p.same_for_them && p.same_by === 'code'  // then no model was asked whether the change matters
    add('Our code', by_code ? 'saw that the pages still say what this person was told, so nobody needs a letter.' : p.same_for_them ? 'compared every number, unit and name with the page and the question.' : p.still_true ? 'compared every amount in it with the page. The words stay as they were, ' + (place(c) === 'in other lines' ? 'on new lines.' : 'on the same lines under another heading.') : 'compared every number, unit and name with the page and the question.')
    if (p.same_for_them && !by_code) add('A second model', 'says that the change does not matter to this person.')
    else if (m) add('A second model', m.supported && m.answers_it !== false ? 'had no objection.' : `objects: ${plain(m.problem || m.contradiction || 'it did not say why')}`)
    else add('A second model', p.still_true ? 'left no opinion here.' : 'gave no reply, so read this one closely.')
  }
  const FOUND = {groundedness: ['found it grounded', 'did not find it grounded'], rightly_taken_back: ['agrees that it had to be taken back', 'does not agree that it had to be taken back']}
  const theirs = (p.evals || []).filter(e => judge(e) === 'Future AGI'), silent = (r.steps || []).findLast(s => s.step === 'cloud check')
  for (const e of theirs) add('Future AGI', `${FOUND[e.name]?.[e.score >= .7 ? 0 : 1] || spoken(e).toLowerCase()}, ${points(e)}.`, ...(e.score < .7 ? [' ' + e.why] : []))
  if (!theirs.length && pages && !p.by_person) add('Future AGI', noVerdict(/no part in this answer|gave no verdict/.test(silent?.about || '') ? silent.about : ''))
  if (p.trace) { const li = add('Trace', ''); li.append(button(p.trace.slice(0, 8) + '…', 'link inline', () => { const box = $('panel').querySelector('.trace'); if (box) { box.open = true; box.scrollIntoView() } })) }
  if (r.approval === 'approved' && r.decided_by && r.decided_by !== 'Putright') add(r.decided_by, 'approved it.')
  if (waits && !sent && !r.blocked) add(quietly(c).split('. ')[0] + '.', quietly(c).split('. ').slice(1).join('. '))
  if (waits && sent && a.source !== 'live') add('Who sends it.', data.recorded ? 'Your helpdesk or your bot, once you approve.' : 'Your helpdesk or your bot collects it, once you approve.')
  if (waits && sent && a.source === 'live') add('It is final.', 'The visitor reads it on their page at once, so it cannot be undone.')
  return list
}
const allScores = p => { const list = (p.evals || []).filter(e => !e.name.startsWith('message_')); if (!list.length) return null  // the program itself writes what those two look for
  const box = fold('', 'All scores, each under the name of who gave it')
  for (const [by, name] of Object.entries(JUDGES)) { const its = list.filter(e => judge(e) === by); if (its.length) { const ul = el('ul'); ul.append(...its.map(e => el('li', '', `${spoken(e)} ${points(e)}. ${e.why ? upper(e.why).replace(/, by comparing words$/, '. This score only compares words') : ''}`.trim().replace(/\.?$/, '.')))); box.append(el('h3', '', `${name}: ${its.filter(e => e.score >= .7).length} of ${its.length} passed`), ul) } }
  return box }
/* Does this text still stand on the live pages? Only a recording knows, and only of the text that it wrote itself: not of one that a person changed, and not of a second try. */
function since({a, r, p: proof, run}) {
  const last = story?.days?.at(-1), now = last?.check && last.answers?.[a.id]
  if (!now || now.repair !== r?.id || !run || proof.edited || proof.by_person) return []
  const p = el('p'), says = now.back ? now.holds ? 'the live pages still did not say it.' : 'a live page said it again.' : !now.holds ? 'Putright found no line for it on the live pages.' : `the live page still said ${now.says ? now.says : 'the same'}.`
  p.append(el('b', '', `On ${day(last.day)} `), says); return [p]
}
/* The other model wrote what a good answer must do before any repair existed, and marked each point afterwards */
function opinion(p) {
  const v = p.review
  if (!v) return ['gave no reply, so read this one closely.']
  const words = {yes: 'thinks this helps the person.', partly: 'thinks this helps, with something still missing.', no: 'thinks this does not help the person.'}[v.does_the_job]
  if (!v.points?.length) return [`${words} ${v.missing || ''}`]
  const list = el('ul', 'marks')
  for (const m of v.points) { const li = el('li', m.met ? 'met' : 'open'); li.append(el('b', '', m.met ? 'Met. ' : 'Not met. '), m.point.replace(/\.?$/, '. '), el('span', '', m.met ? '' : m.seen)); list.append(li) }
  for (const x of [v.wrong, v.swapped, v.fails_in_use]) if (x && v.missing.includes(x)) { const li = el('li', 'open'); li.append(el('b', '', 'Problem. '), x); list.append(li) }
  return [words + (p.need ? ' It wrote this list before the agent began.' : ''), fold('', `${v.points.filter(m => m.met).length} of ${v.points.length} points met`, list)]
}
/* What no test can settle, right above the buttons */
function careful({r, p, pages}) {
  // The end of a letter is always this program's own: where to look, who has read it, how to reach a person, and the signature of the service. The addresses in them are from service.json.
  const parts = (r.message || '').split('\n\n'), end = parts.findLastIndex(x => CLOSING.test(x)), at = parts.findIndex((x, i) => x.startsWith('You can look for yourself: ') && (i === end - 1 || i === parts.length - 1))
  const contact = contactAt(parts), own = parts.filter((_, i) => i !== at && !(contact > 0 && i >= contact)).join('\n\n'), found = pages && own.match(/https?:\/\/\S+|www\.\S+/), out = []
  const warn = (head, ...inside) => { const box = el('div', 'warning'); box.append(el('h3', '', head), ...inside); out.push(box) }
  if (found) warn('Check this link', el('p', '', `The letter holds this address. Open it before you approve: ${found[0]}`))
  if (p.dropped?.length) warn(`The agent dropped ${p.dropped.length === 1 ? 'this test after it' : 'these tests after they'} failed:`, codeBox(p.dropped.join('\n')))
  if (p.unverified?.length) { const text = el('p', '', 'No test can tell whether a provider offers this, and the old answer did not name it: '); text.append(names(p.unverified, 'bring', 20)); warn('Check the name of the AI model', text) }
  return out
}

/* ---- How the agent got there ---- */
const LOOKS = ['search', 'read', 'look up', 'list', 'add']
/* The steps of the ledger in the form of a recorded run: {at, who, what, text, ok} */
function stepsOf(r) {
  return r.steps.map(s => {
    const at = s.at, ok = s.ok, text = s.about || ''
    if (s.step === 'proof') return {at, who: 'code', what: ok ? 'passed' : 'refused', text, ok}
    if (s.step === 'by rule') return {at, who: 'code', what: ok ? 'taken back' : text.startsWith('the page gives another figure') ? 'look again' : text.startsWith('a figure on the page went from ') ? 'held back' : 'disputed', text, ok}
    if (s.step === 'second model') return {at, who: 'second model', what: 'no reply', text, ok}
    if (s.step === 'cloud check') { const silent = /no part in this answer|gave no verdict/.test(text); return {at, who: 'Future AGI', what: silent ? 'not asked' : ok ? 'grounded' : 'not grounded', text, ok: silent ? null : ok} }
    if (s.step === 'give up') return {at, who: 'agent', what: 'gives up', text, ok}
    return {at, who: s.step === 'plan' || LOOKS.includes(s.step) ? 'agent' : 'code', what: {'go on': 'goes on', again: 'starts over'}[s.step] || s.step, text, ok}
  })
}
/* What plain code said, for a reader who does not know its words. The ledger keeps the first 300 letters of it. */
function refusal(text) {
  if (/^refused: an empty/.test(text)) return 'The agent sent no real code.'
  const whole = text.replace(/^refused: /, '').replace(/in `changed`, /g, 'in its note on what changed, ').replace(/`changed`/g, 'its note on what changed'), words = data.pages ? whole.replace(/\bstatement(s?)\b/g, 'line$1') : whole
  return text.length > 290 && !/[.!?")]$/.test(text) ? words.replace(/[\s,;:]+\S*$/, '') + ' …' : words
}
const reasons = text => text.split(/; (?=[a-z"“])/)
const WHO = {page: 'The page', agent: 'The agent', code: 'Plain code', 'second model': 'A second model', 'Future AGI': 'Future AGI', person: 'A person'}
const SAYS = {
  'line gone': t => t ? `lost the line under this answer: “${t}”` : 'lost the line under this answer.', 'says something else': t => `says something else: “${t}”`, draft: t => `“${t}”`, 'gives up': () => 'wanted to give up, before anything had passed.',
  plan: t => t.startsWith('changed ') ? `changed its plan ${t.slice(8)}` : `named what the answer has to settle: ${t}`,
  search: t => `searched for “${t}”`, read: t => `read “${t}”`, 'look up': t => `looked up ${t}`, list: t => `read what is in ${t}`, add: t => `added the package ${t}`,
  passed: t => t && !t.startsWith('every ') ? `let it pass: ${full(t)}` : 'compared every number, unit and name with the page, and let it pass.', 'look again': t => `sent it back to look again. ${plain(t)}`, 'taken back': t => `took the old answer back. ${plain(t)}`, disputed: t => `found two lines that disagree. ${plain(t)}`, 'held back': t => `held this answer back. ${plain(t)}`,
  'left out': t => `left something out. ${plain(t)}`, 'starts over': t => `started over. ${plain(t)}`, calls: t => `compared the calls: ${full(t)}`, 'goes on': t => `went on. ${plain(t)}`,
  'no objection': () => 'had no objection.', objects: t => t ? `objects: ${plain(t)}` : 'objects.', 'no reply': t => t ? full(t.replace(/^it /, '')) : 'gave no reply.', 'still says it': () => 'found the same thing on the page in new words.', 'no longer says it': t => `found that the page no longer says it. ${t ? plain(t) : ''}`, 'it matters': t => `found that this person has to know. ${t ? plain(t) : ''}`, 'it does not matter': t => `found that nothing changes for this person. ${t ? plain(t) : ''}`,
  grounded: () => 'found the answer in the lines of the page.', 'not grounded': t => plain(t || 'did not find the answer in the lines of the page'), 'not asked': noVerdict, 'rightly taken back': () => 'agrees that the old answer had to go.', 'still on the page': t => plain(t || 'found the old answer on the page'),
  waiting: () => 'has to decide now.', approved: () => 'approved it.', declined: () => 'declined it.', needed: () => 'has to answer this one.', overtaken: t => `did not decide before the page changed again${t ? ` on ${t}` : ''}. The answer was tested once more then.`, note: t => `wrote: “${t}”`, question: t => `asked: “${t}”`,
}
const saysNo = s => s.ok === false && ['code', 'second model', 'Future AGI'].includes(s.who) && !['no reply', 'no longer says it', 'not asked', 'starts over', 'goes on'].includes(s.what)
function walkRow(s, long) {
  const no = saysNo(s), li = el('li', no ? 'no' : ''), all = s.what === 'refused' ? reasons(refusal(s.text || '')) : [s.text || ''], text = long || all.length < 2 ? all.join('; ') : `${full(all[0])} And ${count(all.length - 1, 'more reason')}.`
  const words = SAYS[s.what]?.(curly(cut(text, long ? 600 : 230))) ?? plain(text || s.what)
  li.append(el('span', 'time', s.at === undefined || s.at === null ? '' : `${s.at.toFixed(1)} s`), el('span', 'who', WHO[s.who] + (no ? ' says no' : '')), el(s.what === 'draft' ? 'p' : 'span', s.what === 'draft' ? 'print' : '', no && s.what === 'refused' ? plain(words) : words)); return li
}
const walkOf = (steps, long) => { const ol = el('ol', 'steps-of'); ol.append(...steps.map(s => walkRow(s, long))); return ol }
/* A draft was written before it was checked, though both may have the same time. A check that is older belongs to the draft before it */
const inOrder = steps => { const out = [...steps]; out.forEach((s, i) => { if (s.what === 'draft' && i && out[i - 1].who === 'code' && ['passed', 'refused'].includes(out[i - 1].what) && !(s.at - out[i - 1].at >= .2)) [out[i - 1], out[i]] = [s, out[i - 1]] }); return out }
/* What the agent set out to settle before it wrote, and what became of each point. "but" is what plain code has against that. */
function planned({p, fixed, taken}) {
  const points = p.plan?.points || [], box = el('section', 'how'), list = el('ul', 'marks'), judged = fixed && !taken, open = x => !x.by.length || !!x.but, left = judged ? points.filter(open).length : 0
  if (!points.length) return []
  for (const x of points) {
    const li = el('li', !judged || !open(x) ? 'met' : 'open'), lines = x.by.map(t => `“${cut(t, 160)}”`).join(' and ')
    if (judged) li.append(el('b', '', !open(x) ? 'Settled. ' : x.open || x.but ? 'Open. ' : 'The agent did not say what settles this. '))
    li.append(curly(full(x.point)), ' ', el('span', '', judged ? [lines, x.open && `The agent says: ${plain(x.open)}`, x.but].filter(Boolean).join(' ') : '')); list.append(li)
  }
  box.append(el('h3', '', `What the answer had to settle${left ? `: ${count(left, 'point')} of ${points.length} ${left === 1 ? 'is' : 'are'} open` : ''}`), list)
  if (left < points.length && judged) box.append(el('p', 'note', 'Where a point is settled, the agent named the line. Plain code only checked that the answer cites it, and that it holds a number or a day if the point asks for one.'))
  for (const x of p.plan.changes || []) box.append(el('p', '', `The agent changed this plan${x.why ? `: ${plain(x.why)}` : ' and gave no reason.'} Before that it asked: ${curly(x.points.join(' '))}`))
  return [box]
}
/* Every refusal is in sight. What it searched and read is one click away. */
function howItGotThere(c) {
  const {r, p, run, fixed, taken} = c
  if (r.method === 'none' || r.method === 'person' || p.by_person) return []
  const steps = inOrder(run?.steps?.length ? run.steps.filter(s => s.who !== 'person') : stepsOf(r)), no = steps.filter(saysNo), n = no.length, box = el('section', 'how'), seconds = run?.seconds || p.seconds
  const by = r.method === 'lookup' ? 'A lookup of where the import went. No AI was used' : !steps.some(s => s.who === 'agent') && p.still_true ? `Without the agent: the page says the same ${place(c)}` : 'How the agent got there'
  const end = n ? `: refused ${times(n)}, ${fixed ? taken ? 'then the old answer was taken back' : 'then it passed' : 'and nothing passed'}` : by.startsWith('How') ? fixed ? ': nothing was refused' : '' : ''
  box.append(el('h3', '', by + end))
  const sight = []
  for (const s of no.slice(-2)) { const at = steps.indexOf(s), draft = steps.slice(0, at).findLast(x => x.what === 'draft'); if (draft && !sight.includes(draft)) sight.push(draft); sight.push(s) }
  if (sight.length) box.append(walkOf(sight))
  if (steps.length > sight.length) box.append(fold('', `Everything it did: ${count(steps.length, 'step')}${seconds ? ` in ${count(Math.max(1, Math.round(seconds)), 'second')}` : ''}`, walkOf(steps, true)))
  if (p.tried) box.append(fold('', 'A second try with your note found nothing that passed, so this one stands again', el('p', '', plain(p.tried.reason || 'It gave no reason.')), walkOf(stepsOf({steps: p.tried.steps}), true)))
  return [box]
}
/* Earlier decisions of people that the agent was given for this answer */
const LEARNT = {declined: 'declined an answer', reworded: 'changed the words of an answer', 'sent back': 'sent an answer back', 'called wrong': 'called an answer wrong', written: 'wrote the answer to a question like this'}
const lesson = x => { const p = el('p'); p.append(el('b', '', `${x.by || 'A person'} ${LEARNT[x.kind] || x.kind}${x.at ? ` on ${day(x.at)}` : ''}: `), `“${x.said || x.given}”`); return p }
const given = p => { if (!p.lessons?.length) return []; const box = el('section', 'how'); box.append(el('h3', '', `The agent was given ${count(p.lessons.length, 'earlier decision')} of this desk`), ...p.lessons.map(lesson)); return [box] }
function nowDoing(live) {
  const box = el('section', 'how'); box.append(el('h3', '', live.length ? 'What the agent is doing' : 'The agent has not started yet'), walkOf(stepsOf({steps: live})))
  const li = el('li', 'going'); li.append(el('span', 'time', ''), el('span', 'who', 'The agent'), el('span', '', live.length ? 'is working on the next step.' : 'waits for its turn.')); box.querySelector('ol').append(li); return box
}
/* Who called an answer wrong: the person at the desk, or the customer who reported it */
const saysSo = r => r.action_reason === 'You said that this answer is wrong.' ? 'You say' : 'The customer says'
/* No correction: why, and what a person can do now */
function stuck({r, a}) {
  const box = el('section', 'why'), two = r.proof?.why === 'disputed' ? disagree(r) : []
  box.append(el('h3', '', r.method === 'none' ? `${saysSo(r)} that this answer is wrong` : r.proof?.why === 'disputed' ? 'The pages disagree, so the agent did not choose' : 'No correction passed the test'), el('p', '', plain(r.reason || 'No reason was kept.')))
  if (a.url) { const p = el('p', 'note', 'You can also answer in the '); p.append(link('public thread', a.url), '. Putright never posts there.'); box.append(p) }
  if (two.length) box.append(quoted(two))
  return box
}
/* The two lines that do not agree, as the step of plain code names them. If the first holds no figure that the second lacks, nobody sees what they disagree about. Then the line that the agent was sent back to stands between them, if it has one */
function disagree(r) {
  const said = r.steps.filter(s => s.step === 'by rule' && !s.ok).map(s => s.about), figures = text => text.match(/\d+(?:[.,]\d+)*/g) || []
  const two = said.flatMap(text => [...text.matchAll(/the page "([^"]+)" says "([^"]+)"/g)].map(([, page, text]) => ({page, text}))).slice(0, 2)
  const another = text => figures(text).some(n => !figures(two[1].text).includes(n))
  if (two.length < 2 || another(two[0].text)) return two
  const line = said.map(text => /^the page gives another figure for the same thing[^"]*"(.+)"$/.exec(text)?.[1]).find(text => text && another(text))
  return line ? [two[0], {page: 'Also on these pages', text: line}, two[1]] : two
}
function stopped({a}) {
  const last = a.repairs.findLast(x => x.reason)?.reason, box = el('section', 'why'), ask = data.asks_first
  if (ask) box.append(el('h3', '', 'The agent asks you before it goes on'), el('p', '', `It has worked on ${count(ask.done, 'different answer')} for this version, and this one is not done yet. Nobody was messaged.`))
  else box.append(el('h3', '', 'The work on this answer stopped'), el('p', '', last ? plain(last) : 'It stopped before a correction was done. Nobody was messaged.'))
  return box
}

/* ---- Deciding ---- */
/* The line that decides it. The program chose the lines that the letter quotes; of several, the one that shares most figures with the new answer. Of the lines that are gone, the shortest is easiest to read. */
const FROM_TABLE = /^(?:From a table|[^:]*, from a table): /  // how older letters begin the quote of a row. The desk says it in its own words
const firstCell = l => l.row && /^[^:.;…]{1,40}: (.+?)\.(?: |$)/.exec(l.text)?.[1]  // a letter quotes a row by its cells, without the names of the columns that say nothing. The first cell names the row
function deciding({r, p, taken, detail, a, byHand}) {
  if (!r || r.method === 'none' || !ready(r) && r.proof?.why === 'disputed') {
    const near = byHand && a.check_data?.against?.[0]
    return near ? {about: byHand.harm || !/ That does not settle it\./.test(detail.error || '') ? 'The page seems to say something else:' : 'The nearest line on the page does not settle it:', ...near} : null
  }
  const lost = taken || !ready(r), lines = lost ? detail.lines?.length ? detail.lines : p.was || [] : p.lines || [], letter = r.message || '', from = letter.indexOf('The page, as it stood on ')
  if (!lines.length) return null
  const has = new Set(figures(bare(lost ? a.body : letter)).map(f => f.number)), score = l => figures(l.text).filter(f => has.has(f.number)).length
  const quotes = lost || from < 0 ? [] : letter.slice(from).split('\n').filter(l => l.startsWith('> ')).map(l => l.slice(2)).map(quote => {
    const text = quote.replace(FROM_TABLE, ''), l = lines.find(l => text.includes(l.text) || text.split('…').some(x => x.trim().length > 20 && l.text.includes(x.trim()))) || lines.find(l => firstCell(l) && text.includes(firstCell(l))) || lines.find(l => quote.startsWith(l.page)) || lines[0]
    return {text, page: l.page, row: l.row || text !== quote}
  })
  const best = (quotes.length ? quotes : lines).reduce((x, y) => score(y) > score(x) || lost && score(y) === score(x) && y.text.length < x.text.length ? y : x)
  return {about: lost ? 'This line is gone:' : 'The line that decides it:', page: best.page, row: best.row, text: withFigure(best.text, has)}
}
/* A long line, from the sentence on that holds the figure. What was left out in front is shown as such. */
function withFigure(text, has, most = 260) {
  if (text.length <= most) return text
  const f = figures(text).find(f => has.has(f.number)), from = f ? Math.max(0, ...[...text.slice(0, f.at).matchAll(/[.!?:] (?=\S)/g)].map(m => m.index + 2)) : 0
  return (from ? '… ' : '') + cut(text.slice(from && f.at - from > most - 60 ? f.at - 100 : from), most)
}
/* Headers, commands and other lines that are no sentence are read more easily one below the other */
const PARAMETERS = /(?:^|\s)(?=[a-z][\w-]*-[\w-]+: \S)/g
function codeLine(text) {
  const parts = text.split(PARAMETERS).map(x => x.trim()).filter(Boolean); if (parts.length < 3) return null
  const box = el('div'), pre = el('pre'), first = /^[a-z][\w-]*: /.test(parts[0]) ? '' : parts.shift(); pre.append(el('code', '', parts.join('\n'))); if (first) box.append(el('p', '', first)); box.append(pre); return box
}
function settle(c) {
  const {a, r, waits, pending, byHand, owes, active} = c, line = owes ? null : deciding(c), bar = el('div', 'settle'), objects = data.questions.find(q => q.kind === 'objection' && q.answer === a.id)
  if (active || !waits && !pending && !byHand && !objects && !owes) return null
  if (line) {
    const p = el('p', 'line'), url = data.addresses[line.page], code = codeLine(line.text)
    p.append(`${line.about} `, ...(code ? [] : [inTable(line) ? 'from a table on the page, ' : '', el('b', '', line.text)])); if (url) p.append(' ', link('Open the page', url)); bar.append(p); if (code) bar.append(code)
  }
  if (data.looking_only) return line ? bar : null
  const row = el('div', 'actions acts'), room = el('div', 'room'), problem = alarm(), put = (...b) => row.append(...b)
  const boxes = {problem, room, row, open: null}
  const wrote = objects && button('Read what the customer wrote', 'link', () => pick(QUESTION + objects.id))
  if (owes && !pending) put(mine(c, boxes, 'first'), markDone(c, boxes), ...(wrote ? [wrote] : []))
  else if (objects && !waits && !pending && !byHand) put(mine(c, boxes, 'first'), wrote)
  else if (pending && !waits) put(...(data.asks_first ? [button(onward(data.asks_first), '', e => carryOn(e.target, true))] : data.can_carry_on ? [button('Carry on', '', e => carryOn(e.target))] : []), mine(c, boxes))
  else if (byHand && !waits) put(...judged(c, boxes))
  else if (ready(r)) {
    if (!r.blocked) put(approve(c, boxes))
    put(decline(c, boxes))
    if (!r.blocked) put(reword(c, boxes), ...(r.method === 'person' || r.proof?.by_person ? [] : [sendBack(c, boxes)]), mine(c, boxes))
  } else {
    put(mine(c, boxes, 'first'))
    if (!r.blocked && r.method !== 'none') put(sendBack(c, boxes))
    put(plainDecline(c, boxes))
  }
  bar.append(row, ...(ready(r) && waits ? hears(c, boxes) : []), room, problem)
  if (byHand && !waits) bar.append(el('p', 'note', 'If you say that it is right, it stays as it is until the pages say something new about it. You can undo that until the next version is loaded.'))
  return bar
}
/* One box at a time is open under the buttons. The button that opened it closes it, and so does Escape. */
function opener(text, boxes, make, cls = 'link', name = '') {
  const b = button(text, cls); b.setAttribute('aria-expanded', false); b.box = name
  const shut = () => { boxes.open = null; b.setAttribute('aria-expanded', false); boxes.room.replaceChildren(); boxes.problem.textContent = ''; b.undo?.() }
  b.open = cursor => {
    boxes.open?.shut(); boxes.open = {button: b, shut}; b.setAttribute('aria-expanded', true)
    const [box, focus] = make(shut); boxes.room.replaceChildren(box); if (cursor) focus?.focus()
  }
  b.onclick = () => { if (boxes.open?.button !== b) return b.open(true); shut(); b.focus() }
  return b
}
/* What every decision has in common: it is sent once, the next card opens, and one line says what happened */
function work(pressed, problem, ask, say) {
  return async event => {
    event?.preventDefault?.(); if (pressed.disabled || event?.detail > 1) return  // the second press of a double click was meant for the card before
    pressed.disabled = true; problem.textContent = ''
    const owing = pile === 'owed', rest = () => [...(owing ? piles.owed.rows : []), ...queue()].map(x => x.id), list = rest(), at = list.indexOf(chosen), was = chosen
    try {
      const reply = await ask(), after = say(reply) || {}
      if (!after.stay) drop(was)
      if (after.gone) chosen = [...list.slice(at + 1), ...list.slice(0, Math.max(0, at))][0] || ''  // there is no card any more that could be drawn once more
      tell(after); shown = ''; await refresh()  // a desk with thousands of answers takes a few seconds to come back, and the decision is made already
      if (!after.stay) {
        const left = rest(), next = [...list.slice(at + 1), ...list.slice(0, Math.max(0, at))].find(id => id !== was && left.includes(id)) || left.find(id => id !== was)
        if (after.back) { pile = ''; await pick(after.back) } else if (next) { pile = ''; if (after.gone) chosen = ''; await pick(next) } else await show()
      } else await follow(was)
      if (working !== after.until) working = after.until || ''
      toTop(); $('panel').focus({preventScroll: true})
    } catch (e) {
      const before = shown
      if ([400, 409].includes(e.status) && !e.warnings) await refresh().catch(() => {})
      if (chosen === was && (e.decided || before && stamp(was) !== before)) {  // a colleague was faster, and the card says what they decided or chose
        tell({text: e.message.replace(' Load the card again.', '')}); shown = ''; pile = ''; drawQueue(); await show(); if (!e.decided) await follow(was); toTop()
      } else { problem.textContent = e.message; pressed.disabled = undoing.has(pressed.undoes); pressed.focus?.() }
    }
    pressed.disabled = undoing.has(pressed.undoes)
  }
}
/* One card stands for everybody with the same answer, and it is the one of somebody who gets a letter. After a choice about the letters that may be another person, so the card and what was typed on it go there. */
async function follow(was) {
  const now = data.cells.find(c => c.id === was)?.same_as; if (!now || now === was) return
  for (const k of draftsOf(was)) { drafts[now + k.slice(was.length)] = drafts[k]; delete drafts[k] }
  keepDrafts(); pile = ''; await pick(now)
}
/* One line about the last decision, with a way back. until: the card that the agent works on, after which the line is no longer true. */
let working = ''
function tell({text = '', undo: url, answer, read, own, until = '', takeBack} = {}) {
  const line = $('said'); line.replaceChildren(...(text ? [text + ' '] : [])); working = until
  if (url || takeBack) line.append(undo(...(takeBack || [url, answer, $('problem'), own])), ' ')
  if (read) { const a = el('a', '', `Read it as ${read}`); a.href = '/read?as=' + encodeURIComponent(read); line.append(a) }
}
/* One address takes back the approval first and the choice about the letter after it, and two buttons may stand for it. So after a press none of them works until the desk has been read again. */
const undoing = new Map()  // an address, and whether a reply has come or the connection was lost
const undos = () => [$('said'), $('panel')].flatMap(box => [...box.querySelectorAll('.undo')])
const undone = b => every.some(r => b.undoes === '/api/undo/' + r.id && r.approval === 'waiting')  // the card itself is drawn a moment later than the list
const lock = () => { for (const b of undos()) b.disabled = undoing.has(b.undoes) || undone(b) }
function unlock(read) {  // read: the addresses that had their reply before this look at the desk
  for (const url of read) undoing.delete(url)
  const line = undos().find(b => b.parentNode === $('said') && read.includes(b.undoes) && undone(b))
  lock(); if (line) tell({text: line.says})  // the reply was lost, and it has been undone all the same
}
/* own: the text is the person's own. A recording has no state for a card that holds it */
function undo(url, card, problem, own, body = {}, says = 'Undone. The card waits for you again.') {
  const b = button('Undo', 'link undo'); b.undoes = url; b.says = says; b.disabled = undoing.has(url)
  const ask = async () => { undoing.set(url, false); lock(); try { return await send(url, {...body, by: me()}) } finally { undoing.set(url, true) } }
  b.onclick = work(b, problem, ask, () => ({text: `${says}${own && data.recorded ? ' In a running copy it would still hold your text.' : ''}`, back: card}))
  return b
}
const hush = () => { if (!working) tell() }  // whoever opens another card has read the line. One about work in hand stays until the work is done.
const KEPT = 'The new try found nothing that passed the checks, so the first correction stands again.'
function isBack() {
  if (!working || going(working)) return
  const id = working, last = data.events.find(e => e.answer === id)?.kind
  tell({text: last === 'error' ? 'The agent could not finish.' : last === 'kept' ? KEPT : 'The agent is done with your note.'})
  if (id !== chosen) $('said').append(button('Open the card', 'link', () => { pile = ''; pick(id) }))
}
const whom = ({letters, a}) => letters > 1 ? `${letters} people` : a.source === 'live' ? 'the visitor' : '1 person'
function approve(c, boxes) {
  const {a, r, sent} = c, words = sent ? `Approve this letter to ${whom(c)}` : 'Approve quietly', b = button(words, 'yes'); b.dataset.words = words
  b.careful = sent && a.source === 'live' || !!r.flags?.length || careful(c).length > 0
  b.onclick = work(b, boxes.problem, () => { const own = $('message'); return send('/api/approve/' + r.id, {message: own ? own.value : null, letters: c.card?.letters, by: me()}) }, () => ({
    text: !sent ? `Approved. ${{'Taken back': 'The old answer is taken back', 'Still true': 'The old answer stays'}[did(r)] || 'The stored answer is corrected'}, and nobody is messaged.` : a.source === 'live' ? 'Approved. The visitor can read it now.' : `Approved. ${c.letters > 1 ? whom(c) : a.person} ${data.recorded ? 'would now get this letter' : c.letters > 1 ? 'get this letter as soon as your helpdesk or your bot sends it' : 'gets this letter as soon as your helpdesk or your bot sends it'}.`,
    undo: sent && a.source === 'live' ? '' : '/api/undo/' + r.id, answer: a.id, read: data.recorded && !data.forgets && sent ? a.person : ''}))
  return b
}
/* Who hears about it is for the rules to say, and a person may say otherwise until the approval. Then the letter may be another one, so the words that somebody typed over the old one go. What else they typed stays. */
function hears(c, boxes) {
  const {r, card} = c, may = card?.may || [], chose = card?.chosen
  if (!may.length && !chose) return []
  const p = el('p', 'note hears'), other = (text, ask, say) => {
    const b = button(text, 'link'); b.onclick = work(b, boxes.problem, ask, reply => { delete drafts[`${c.a.id} words ${r.id}`]; keepDrafts(); twins.delete(r.id); pile = ''; return {text: say(reply), stay: true} }); p.append(b)
  }
  const now = reply => reply.letters ? `Nothing is sent yet. ${count(reply.letters, 'person', 'people')} will get the letter once you approve.` : 'Nobody will be messaged once you approve.'
  p.append((chose ? chose === 'tell' ? 'A person chose to tell them.' : 'A person chose to send no letter.' : r.action !== 'tell' ? 'By the rule nobody is messaged.' : card.letters < card.people ? `By the rule ${card.letters} of ${card.people} people ${be(card.letters, 'gets', 'get')} a letter.` : 'By the rule they get a letter.') + ' ')
  if (!chose || (card.answers || 1) > 1) {  // for one person the other way is the rule itself
    if (may.includes('tell')) other(card.letters ? `Tell all ${card.people} anyway` : 'Tell them anyway', () => send('/api/who/' + r.id, {tell: true, by: me()}), now)
    if (may.includes('quiet')) other('Correct it without a letter', () => send('/api/who/' + r.id, {tell: false, by: me()}), now)
  }
  if (chose) other('Go back to the rule', () => send('/api/undo/' + r.id, {by: me()}), () => 'The rule says again who hears about it.')
  return [p]
}
const nothing = ({a, card}) => { const more = (card?.letters || 1) - 1; return `${a.source === 'live' ? 'The visitor' : a.person}${more ? ` and ${more} more keep` : ' keeps'} the old answer.` }
const declined = (c, reason) => ({text: `${c.r.method === 'none' ? 'Closed' : 'Declined'}. ${nothing(c)}${reason && data.learns ? data.recorded ? ' In a running copy the agent would read your reason next time.' : ' The agent is given your reason next time.' : ''}`, undo: c.r.method === 'none' ? '' : '/api/undo/' + c.r.id, answer: c.a.id})
function decline(c, boxes) {
  return opener('Decline', boxes, () => {
    const form = el('form', 'one-line'), why = el('input'), go = el('button', '', 'Decline it'), id = 'why-' + c.r.id, name = el('label', '', 'Why? You can leave this empty.')
    why.id = id; why.maxLength = 600; why.autocomplete = 'off'; name.htmlFor = id
    remembers(why, 'why'); form.append(name, why, go, el('p', 'note', data.learns ? data.recorded ? 'In a running copy the agent would read your reason before it answers something like this again.' : 'If you give a reason, the agent reads it before it answers something like this again.' : 'The reason is kept with the correction.'))
    form.onsubmit = work(go, boxes.problem, () => send('/api/decline/' + c.r.id, {reason: why.value.trim(), by: me()}), () => declined(c, why.value.trim()))
    return [form, why]
  }, 'plain no', 'why')
}
function plainDecline(c, boxes) {
  const b = button(c.r.method === 'none' ? 'Close it, nothing has to change' : 'Leave it without a correction', 'plain no')
  b.careful = true; b.onclick = work(b, boxes.problem, () => send('/api/decline/' + c.r.id, {by: me()}), () => declined(c))
  return b
}
/* The words may be changed. What was checked may not. */
function reword(c, boxes) {
  const b = opener('Change the words', boxes, () => {
    const area = el('textarea'), slip = $('letter'), box = el('div', 'own'), yes = boxes.row.querySelector('.yes')
    area.id = 'message'; remembers(area, 'words ' + c.r.id, c.r.message); area.rows = c.pages ? 14 : 20; area.setAttribute('aria-label', 'The letter'); slip.hidden = true; slip.before(area)
    if (yes) yes.textContent = c.sent ? `Approve my letter to ${whom(c)}` : 'Approve my words quietly'
    $('panel').classList.add('writing')  // the buttons stand below the letter then, not over it
    box.append(el('p', '', c.pages ? 'Change any words in the letter above. The numbers and the quoted lines have to stay as they are.' : 'Change any words in the letter above. The code has to stay exactly as it was tested.'),
      el('p', 'note', 'Numbers, units and names are compared, and words like “not”. Whether a sentence still means the same is for you to read.'))
    return [box, area]
  }, 'link', 'words ' + c.r.id)
  b.undo = () => { $('panel').classList.remove('writing'); const slip = $('letter'), yes = boxes.row.querySelector('.yes'); $('message')?.remove(); if (slip) slip.hidden = false; if (yes) yes.textContent = yes.dataset.words }
  return b
}
const noteBox = (hint, submit) => {
  const form = el('form', 'own'), note = el('textarea'), go = el('button', '', submit)
  note.rows = 2; note.required = true; note.minLength = 3; note.maxLength = 600; note.placeholder = hint; note.setAttribute('aria-label', 'Your note to the agent'); form.append(note, go); return {form, note, go}
}
/* In a recording only the notes that it was recorded with can be played back. A person chooses one, and sees what the agent did with it. */
function prepared(list, boxes, url, body, nothingThere) {
  const box = el('div', 'own')
  if (!list?.length) { box.append(el('p', '', nothingThere)); return [box] }
  box.append(el('p', '', list.length > 1 ? 'Choose a note. The agent had each of them when this was recorded.' : 'The agent had this note when this was recorded.'))
  const all = list.map(x => { const b = button(`“${x.note}”`, 'plain choice'); b.onclick = playBack(b, boxes, () => send(url, {...body, note: x.note, by: me()}), x); box.append(b); return b })
  box.append(el('p', 'note', 'In a running copy you write any note you like.'))
  return [box, all[0]]
}
function sendBack(c, boxes) {
  return opener('Send back with a note', boxes, () => {
    if (data.recorded) return prepared(story?.prepared?.notes?.[c.a.id], boxes, '/api/again/' + c.r.id, {}, 'No second try was recorded for this card. In a running copy you write what should be different, and the agent tries again under the same checks.')
    const {form, note, go} = noteBox(c.pages ? 'For example: say that it is per account, not per computer.' : 'For example: run the agent instead of calling the tool yourself.', 'Send it back')
    remembers(note, 'note'); form.append(el('p', 'note', 'The agent tries again, and the new answer goes through the same checks. If it finds none that passes, this letter stays. Nobody is messaged before you approve.'))
    form.onsubmit = work(go, boxes.problem, () => send('/api/again/' + c.r.id, {note: note.value, by: me()}), () => ({text: 'Sent back. The agent works on it now, and the new answer comes back to this desk.', until: c.a.id}))
    return [form, note]
  }, 'link', 'note')
}
/* An answer in the person's own words. The program warns, and does not forbid: a person may know what no page says. */
const anyway = e => e.status === 409 && e.warnings?.length || /send it anyway\.?$/.test(e.message)
function writer(boxes, url, hint, submit, say, more = []) {
  const {form, note, go} = noteBox(hint, submit); note.rows = 4; note.maxLength = 8000; note.setAttribute('aria-label', 'Your answer'); let sure = false
  const doubt = el('div', 'doubt'), force = el('button', 'plain', 'Send it anyway'); doubt.hidden = true; doubt.setAttribute('role', 'alert'); force.type = 'button'; form.append(doubt, ...more)
  const post = () => send(url, {text: note.value.trim(), anyway: sure, by: me()}).catch(e => {
    if (sure || !anyway(e)) throw e
    const list = el('ul'); list.append(...(e.warnings?.length ? e.warnings : [e.message.replace(/^Please look at this once more: /, '').replace(/ If you know that it is right, send it anyway\.$/, '')]).map(x => el('li', '', plain(x))))
    doubt.replaceChildren(el('b', '', 'Look at this once more'), list, el('p', '', 'If you know that it is right, you can send it.'), force); doubt.hidden = false
    throw new Error('')
  })
  note.oninput = () => { doubt.hidden = true; sure = false }
  remembers(note, 'answer')
  form.onsubmit = work(go, boxes.problem, post, say)
  force.onclick = event => { sure = true; return work(force, boxes.problem, post, say)(event) }
  return [form, note]
}
function mine(c, boxes, first) {
  return opener(c.owes ? 'Write the answer' : 'Answer it myself', boxes, () => {
    const n = c.owes?.people || c.card?.letters || c.byHand?.answers || 1, who = n > 1 ? `${n} people` : c.a.source === 'live' ? 'the visitor' : c.a.person, quiet = c.a.own?.action && c.a.own.action !== 'tell', only = data.questions.some(q => q.kind === 'objection' && q.answer === c.a.id)
    return writer(boxes, '/api/write/' + c.a.id, 'Write the answer as the customer should read it.', quiet ? 'Store my answer' : `Send my answer to ${who}`, found => ({text: `Your answer is approved.${found.action === 'tell' ? '' : ' It is stored, and nobody is messaged.'}`, undo: found.action === 'tell' && c.a.source === 'live' ? '' : '/api/undo/' + found.repair, own: true, answer: c.a.id, read: data.recorded && !data.forgets && found.action === 'tell' ? c.a.person : ''}),
      [el('p', 'note', quiet ? `Nobody is messaged. ${c.a.own.reason} The bot can use your answer from then on.` : `It goes out as you write it. The customer is told that a person wrote it.${c.a.source === 'live' ? ' The visitor reads it at once, so it cannot be undone.' : ''}${only ? ` Only ${who} gets it.` : ''}`)])
  }, first ? '' : 'link', 'answer')
}
/* Nothing more is to do about it, for example because somebody has called them */
const reopened = (repair, card, problem) => [`/api/owed/${repair}/done`, card, problem, false, {done: false}, 'It is on the list again.']
function markDone(c, boxes) {
  const b = button('Mark as done', 'plain'), repair = c.owes.repair
  b.onclick = work(b, boxes.problem, () => send(`/api/owed/${repair}/done`, {by: me()}), () => ({text: 'Marked as done. It is off the list.', takeBack: reopened(repair, c.a.id, $('problem'))}))
  return b
}
/* No line settles it, so a person says whether it is right */
function judged(c, boxes) {
  const {a, byHand} = c, harm = byHand.harm || byHand.against, n = byHand.answers, right = button('It is right', harm ? 'plain' : '')
  right.onclick = work(right, boxes.problem, () => send('/api/by-hand/' + a.id, {right: true, by: me()}), () => ({text: `You said it is right. It stays as it is${n > 1 ? ` for all ${n}` : ''} until the pages say something new about it.`, undo: `/api/by-hand/${a.id}/undo`, answer: a.id}))
  const wrong = opener('It is wrong', boxes, () => {
    if (data.recorded) return prepared(story?.prepared?.wrong?.[a.id], boxes, '/api/by-hand/' + a.id, {right: false}, 'No second try was recorded for this answer. In a running copy you write what is wrong, and the agent looks once more. You can answer it yourself here.')
    const {form, note, go} = noteBox('What is wrong with it?', 'Give it to the agent'); note.setAttribute('aria-label', 'What is wrong with it'); remembers(note, 'note')
    form.append(el('p', 'note', 'The agent looks once more with your note. Nobody is told anything before you approve.'))
    form.onsubmit = work(go, boxes.problem, () => send('/api/by-hand/' + a.id, {right: false, note: note.value, by: me()}), () => ({text: 'Given to the agent. Its answer comes back to this desk.', until: a.id}))
    return [form, note]
  }, harm ? '' : 'plain', 'note')
  return harm ? [wrong, right, mine(c, boxes)] : [right, wrong, mine(c, boxes)]
}

/* What the agent did with a note, played back. Its real time is always named. */
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches
function playBack(pressed, boxes, ask, x) {
  return async () => {
    pressed.disabled = true; boxes.problem.textContent = ''; const card = chosen
    try {
      const reply = await ask(), seconds = reply.seconds ?? x.seconds; shown = ''; playing = true; tell()
      await refresh()
      const now = await get('/api/answer/' + card).catch(() => null), r = now && now.repairs.at(-1), steps = inOrder((x.steps?.length ? x.steps : r ? stepsOf(r) : []).filter(s => s.who !== 'person')), fast = Math.min(4000, (seconds || 4) * 1000)
      const box = el('section', 'how playing'), ol = el('ol', 'steps-of'), skip = button('Show the result', 'plain'); let stop = calm() || !steps.length
      skip.onclick = () => { stop = true }
      box.append(el('h3', '', `The agent tries again with your note: “${x.note}”`), el('p', 'note', seconds ? `It took ${seconds.toFixed(1)} seconds when this was recorded. Here it is played back${fast < seconds * 1000 ? ' faster' : ''}.` : 'This is played back.'), ol, skip)
      const head = el('div', 'case'); head.append(back(), el('h2', '', title(now?.question || '')))
      $('panel').replaceChildren(head, box); toTop(); skip.focus({preventScroll: true})
      const end = steps.at(-1)?.at || 1; let at = 0
      for (const s of steps) {
        const wait = Math.max(0, (s.at - at) / end * fast); at = s.at
        for (let t = 0; t < wait && !stop; t += 60) await new Promise(done => setTimeout(done, 60))
        ol.append(walkRow(s))
      }
      if (!stop) await new Promise(done => setTimeout(done, 900))
      playing = false; pile = ''; shown = ''; if (chosen === card) { drawQueue(); await show() }
      tell({text: `The agent tried again with your note${seconds ? ` and took ${seconds.toFixed(1)} seconds` : ''}. ${r?.proof?.tried ? KEPT : 'This is its new card.'}`}); toTop(); $('panel').focus({preventScroll: true})
    } catch (e) { playing = false; boxes.problem.textContent = e.message; pressed.disabled = false }
  }
}

/* ---- What stands below the buttons ---- */
function facts({a, r, p, fixed, taken, again, check, detail, pages, byHand}) {
  const list = el('dl', 'facts'), stood = a.check_data || {}, gone = detail.lines || [], out = [], shows = fixed && !again, always = check?.verdict === 'already broken'
  const quote = lines => { const box = el('blockquote'); lines.filter((l, i) => lines.findIndex(o => o.text === l.text) === i).forEach(l => box.append(el('p', '', (inTable(l) ? 'From a table on the page: ' : l.under && l.under !== l.page ? l.under + ': ' : '') + l.text)))
    const at = [...new Set(lines.map(l => data.addresses[l.page]).filter(Boolean))]; if (at.length) { const p = el('p', 'where', 'Look at the page today: '); at.forEach((url, i) => p.append(i ? ', ' : '', link(url.replace(/^https?:\/\//, '').replace(/\/$/, ''), url))); box.append(p) } return box }
  const open = a.repairs.find(x => x.method === 'none' && x.approval === 'waiting' && x.id !== r?.id)  // it comes back into the queue once this one is decided
  if (open) fact(list, 'Also waiting', open.reason)
  if (r?.action_reason && shows) fact(list, r.action === 'tell' ? 'Why they hear about it' : 'Why nobody is messaged', r.action_reason.replace(/ (The stored answer|It) is (corrected|taken back), and nobody is messaged\./, '') + (r.action === 'tell' && a.source === 'history' ? ' This person is from public history, and nothing is posted to GitHub.' : ''))
  if (p.jump) fact(list, 'A figure that jumped', `${p.jump.from ?? p.jump[0] ?? ''} to ${p.jump.to ?? p.jump[1] ?? ''}. Look whether the page is right.`)
  if (pages) {
    if (stood.parts?.length) {
      const print = el('blockquote', 'print'); stood.parts.forEach(x => print.append(el('p', '', x.said))); fact(list, 'The part the page speaks of', print)
      if (stood.unchecked?.length && !stood.by_hand) fact(list, 'Look at this yourself', `The answer also says ${stood.unchecked.join(', ')}. No line speaks of that.`)
      if (stood.rest) fact(list, 'Not checked', full(upper(stood.rest)))
    }
    if (check?.verdict === 'fine' && !r && stood.lines?.length) fact(list, 'What it stands on', quote(stood.lines))
    const newer = shows && !taken ? p.lines || [] : [], lost = gone.filter(l => !newer.some(n => n.text === l.text))
    if (gone.length && !lost.length && newer.length) fact(list, 'What changed on the page', 'The lines themselves are the same. What stands above or around them is not.')
    if (lost.length) fact(list, always ? stood.before_the_pages ? 'What the page says' : 'What the page said all along' : 'What the page no longer says', quote(lost))
    if (detail.error && !(check?.verdict === 'unknown' && !stood.against?.length)) fact(list, check.verdict === 'unknown' ? 'Why it is open' : 'What is wrong with it', plain(detail.error.replace(/^The page points the other way: ".*?" (?:That does not settle it\. )?(?=[A-Z])/, '')))
    if (taken && !again) fact(list, 'What it says now', `The agent looked ${count(r.steps.filter(s => LOOKS.includes(s.step)).length, 'time')} and found nothing that passed the checks. ${r.reason ? `It says: ${plain(r.reason)}` : ''}`)
    if (shows && !taken && p.lines?.length) fact(list, 'What the page says now', quote(p.lines))
  } else if (shows) {
    if (p.need) fact(list, 'What they need', p.need.wants)
    const unnamed = (p.left_out || []).filter(name => !(r.message || '').includes('`' + name + '`'))  // the letter names the first three settings that had a plain value
    if (unnamed.length) fact(list, unnamed.length < p.left_out.length ? 'Also not carried over' : 'Not carried over', `The old answer or the person’s own code had ${be(unnamed.length, 'this, and the new code does not. The letter does not name it', 'these, and the new code does not. The letter does not name them')}: `, names(unnamed, 'bring', 20))
    if (taken) fact(list, 'What is offered instead', `The agent looked ${count(r.steps.filter(s => LOOKS.includes(s.step)).length, 'time')} and found nothing that passed the checks. ${r.reason ? `It says: ${plain(r.reason)}` : ''}`)
    if (p.by_person) fact(list, 'Written by', 'A person. No program has checked it.')
  }
  if (list.children.length) out.push(list)
  const scores = allScores(p); if (shows && scores) out.push(scores)
  if (shows && p.kind === 'ran') out.push(tests(p))
  return out
}
/* What the lab checked, and what was not real while it did */
function tests(p) {
  const list = el('ul'), add = (text, names_) => { const li = el('li', '', text); if (names_) li.append(names(names_, 'bring', 20)); list.append(li) }
  add(!p.model_calls ? 'The AI model: the code made no calls to it.' : p.real_replies ? `The AI model: the code ran with a stand-in, then again with ${count(p.real_replies, 'reply', 'replies')} from ${p.real_model || 'a real model'}. The lab has no network, so the replies were played back.` : `The AI model: ${count(p.model_calls, 'call')} went to a stand-in, not to a real model.`)
  if (p.expects?.length) add('What the person must bring: ', p.expects)
  if (p.files?.length) add('Made up for the test, and named in the letter: ', p.files)
  if (p.added?.length) add('Installed beside the release, because this moved to a package of its own: ', p.added)
  if (p.not_run?.length) add('Not reached by the test: ', p.not_run)
  const box = fold('', 'How the code was tested'), inside = el('div', 'tests')
  inside.append(el('p', 'note', 'The code ran, and then these had to be true.'), p.check ? codeBox(p.check) : el('p', '', 'No checks were kept.'), el('h3', '', 'What was stood in for'), list)
  if (p.printed) inside.append(el('h3', '', 'What it printed'), codeBox(p.printed))
  if (p.setup) inside.append(el('p', 'note', 'Set up for the test only. The person does not get this part.'), codeBox(p.setup))
  box.append(inside); return box
}
/* Every model call, tool call and score of the runs behind this answer, fetched only when somebody opens it */
const KIND = {LLM: 'model', TOOL: 'tool', GUARDRAIL: 'gate', EVALUATOR: 'judge', AGENT: 'run', CHAIN: 'run'}, KINDS = {model: 'Model call', tool: 'Tool call', gate: 'Gate, no model', judge: 'Second model', evals: 'Scores', run: 'The whole run'}
function traceOf(id) {
  const body = el('div'), box = fold('trace', "The trace, recorded with Future AGI's tracer", body); let asked = false
  box.ontoggle = async () => {
    if (!box.open || asked) return
    asked = true; body.replaceChildren(el('p', 'note', 'Reading the trace'))
    try { const runs = await get('/api/trace/' + id); body.replaceChildren(...(runs.length ? runs.toReversed().map(oneRun) : [el('p', 'note', 'No trace is kept for this answer.')])) } catch (e) { asked = false; body.replaceChildren(el('p', 'problem', `The trace could not be read. ${reason(e)}`)) }
  }
  return box
}
function oneRun(run) {
  const box = el('section', 'run'), ol = el('ol'), whole = Math.max(run.seconds, .01), used = new Set()
  box.append(el('h3', '', upper(run.steps[0].name)), el('p', 'note', `${data.recorded ? 'Recorded on ' : ''}${dayAndHour(run.began)}. ${run.seconds} s, ${count(run.model_calls, 'model call')}, ${run.tokens.toLocaleString('en')} tokens. Trace ${run.id}.`))
  for (const s of run.steps) {
    const kind = /^(score |eval\.)/i.test(s.name) ? 'evals' : KIND[s.kind] || 'run', li = el('li', s.ok ? '' : 'bad'), row = el('details'), head = el('summary'), track = el('span', 'track'), bar = el('i', kind), name = el('span', 'step', s.name)
    used.add(kind); bar.style.left = `${Math.min(99.2, s.at / whole * 100)}%`; bar.style.width = `${Math.max(.8, Math.min(100 - s.at / whole * 100, s.seconds / whole * 100))}%`; track.append(bar); name.style.paddingLeft = `${s.depth * 14}px`
    head.append(name, track, el('span', 'took', s.seconds < .05 ? '0 s' : `${s.seconds.toFixed(1)} s`), el('span', 'used', s.tokens ? `${s.tokens.toLocaleString('en')} tokens` : ''))
    row.append(head, el('p', 'about', `${s.model ? s.model + ': ' : ''}${(s.about || 'Nothing was recorded.').replace(RESTS, '')}`)); li.append(row)
    for (const e of s.scores) li.append(el('p', 'score ' + (e.passed ? 'pass' : 'fail'), `${e.passed ? 'Passed' : 'Failed'}: ${e.name.replaceAll('_', ' ')}. ${e.why}`))
    ol.append(li)
  }
  const legend = el('ul', 'legend')
  for (const k of Object.keys(KINDS)) if (used.has(k)) { const li = el('li'); li.append(el('i', k), KINDS[k]); legend.append(li) }
  box.append(legend, ol); return box
}

/* ---- One question ---- */
function drawQuestion(q, of) {
  const head = el('div', 'case'), objection = q.kind === 'objection', open = q.state === 'open', jump = q.why === 'jumped' && q.jump?.line ? q.jump : null, who = q.person.startsWith('visitor-') && q.person.length > 20 ? 'A live visitor' : q.person
  head.append(back(), el('h2', '', title(q.question)), el('p', 'note', `${who} ${objection ? 'objected on' : 'asked on'} ${day(q.asked)}.`))
  if (q.question.trim().includes('\n')) head.append(fold('', 'Read the whole question', el('p', 'whole', q.question)))
  const out = [head]
  if (objection) {
    const box = el('section', 'why'), see = button('Open the answer it is about', 'link', () => pick(q.answer))
    const r = of?.repairs.find(x => x.id === q.repair) || of?.repairs.findLast(x => x.approval === 'approved'), lines = r?.proof?.lines || []
    box.append(el('h3', '', 'What the customer wrote'), el('p', 'print', q.reason))
    if (r) box.append(el('h3', '', r.status === 'taken back' ? 'The letter that took the answer back' : 'The correction it is about'), data.pages ? el('p', 'print', bare(r.message)) : codeBox(r.code || ''))
    if (r && r.approval !== 'approved') box.append(el('p', 'note', 'You have taken this letter back since.'))
    if (r && lines.length) box.append(el('h3', '', 'What the page says'), quoted(lines.slice(0, 2)))
    box.append(see); out.push(box)
  } else {
    const box = el('section', 'why'), steps = stepsOf({steps: q.steps || []}); box.append(el('h3', '', WHY[q.why] || WHY['']))
    if (jump) {
      const held = q.reason.match(/ so this answer was not sent: "([\s\S]+)"$/)
      box.append(el('p', '', `It was ${jump.from}, and it is ${jump.to} now. Is the page right?`)); if (held) box.append(el('h3', '', 'The answer that was held back'), el('p', 'print', held[1]))
    } else if (q.reason) box.append(el('p', '', plain(q.reason)))
    box.append(steps.length ? fold('', `What the agent read: ${count(steps.length, 'step')}`, walkOf(steps, true)) : el('p', 'note', 'The agent read nothing for this one.'), el('p', 'note', 'The customer was told that a person looks at it.')); out.push(box)
  }
  if (!open) out.push(el('p', 'verdict', q.reply ? 'A person has answered this.' : 'This is closed.'), ...(q.reply ? [el('p', 'print', q.reply)] : []))
  else if (!data.looking_only) {
    const bar = el('div', 'settle'), boxes = {problem: alarm(), room: el('div', 'room'), row: el('div', 'actions acts'), open: null}, done = text => ({text, undo: data.recorded ? '/api/undo/' + q.id : '', answer: QUESTION + q.id}), final = data.recorded ? '' : ' It is sent at once, so it cannot be undone.'
    const [form, note] = writer(boxes, '/api/reply/' + q.id, objection ? 'A few words to this customer.' : 'Write the answer as the customer should read it.', objection ? 'Send my reply' : 'Send my answer', () => done('Sent. The customer reads it on their page, and that a person wrote it.'),
      [el('p', 'note', `Its figures and names are compared with the pages first, and you are told if something does not fit.${objection ? ' It does not change the correction. To change that, write a new answer.' : ''}${final}`)])
    const close = button(objection ? 'The correction stays, close it' : 'Close it without an answer', 'plain')
    close.careful = true; close.onclick = work(close, boxes.problem, () => send('/api/close/' + q.id, {by: me()}), () => done('Closed. The customer reads that a person has seen it.'))
    if (jump && !data.recorded) {
      const p = el('p', 'line'), url = data.addresses[jump.line.page], right = button('The page is right')
      p.append(`The page says now: ${inTable(jump.line) ? 'from a table, ' : ''}`, el('b', '', jump.line.text)); if (url) p.append(' ', link('Open the page', url))
      right.onclick = work(right, boxes.problem, () => send('/api/page-right/' + q.id, {by: me()}), reply => ({text: reply.asked > 1 ? `You said the page is right. The agent now answers the ${reply.asked} questions that waited for this.` : 'You said the page is right. The agent now answers the question.', gone: true}))
      boxes.row.append(right, close, opener('Answer it myself', boxes, () => [form, note], 'link', 'answer'))
      bar.append(p, boxes.row, el('p', 'note', 'If the page is right, the agent answers this question now, and later ones by the same line.'), boxes.room, boxes.problem); out.push(bar); return out
    }
    boxes.row.append(close); if (objection) boxes.row.append(button('Write a new answer', 'link', async () => { await pick(q.answer); openBox('answer') }))
    bar.append(form, boxes.row, boxes.problem); out.push(bar)
  }
  return out
}

/* ---- Below: what it learnt, and the log ---- */
let learnt = null
async function drawLessons() {
  const box = $('lessons'); box.hidden = !data.learns || data.looking_only
  if (!box.open) return
  const body = box.lastElementChild, events = data.events[0]?.id
  if (learnt === events) return
  learnt = events
  try {
    const list = await get('/api/lessons')
    body.replaceChildren(el('p', 'note', `What you decide is given to the agent when a question is alike${data.recorded ? ', in a running copy' : ''}. It says how to answer. What is true still comes from the page.`), ...(list.length ? list.slice(0, MOST).map(x => {
      const row = lesson(x), b = button('Forget it', 'link'); row.className = 'lesson'; row.append(' ', b)
      b.onclick = async () => { b.disabled = true; try { await send(`/api/lessons/${x.id}/forget`); row.remove(); if (!body.querySelectorAll('.lesson').length) { learnt = null; drawLessons() } } catch (e) { b.disabled = false; row.append(el('span', 'problem', ' ' + e.message)) } }
      return row
    }) : [el('p', '', 'Nothing yet. It starts with your first reason, note or answer.')]))
  } catch (e) { learnt = null; body.replaceChildren(el('p', '', `The list could not be read. ${reason(e)}`)) }
}
/* The program notes what it did in a few words of its own. Here they are whole sentences. Who asked, and what, stands behind them and opens the card. */
const FOUND = {fine: ['still holds', 'still hold'], broken: ['does not hold any more', 'do not hold any more'], 'still broken': ['still does not hold', 'still do not hold'], 'already broken': ['was wrong from the start', 'were wrong from the start'], unknown: ['is settled by no line', 'are settled by no line']}
const counted = text => { const all = [...text.matchAll(/(\d+) ([a-z ]+?)(?=,|\.|$)/g)].map(([, n, what]) => FOUND[what] ? `${n} ${FOUND[what][+n === 1 ? 0 : 1]}` : `${n} ${what}`); return all.length ? several(all, 9) : '' }
const WROTE = {repaired: {tell: 'wrote a corrected answer and a letter.', '': 'wrote a corrected answer.'}, 'taken back': {tell: 'found nothing that replaces the answer, and wrote a letter that takes it back.', '': 'found nothing that replaces the answer, and took it back.'}}
const LEFT = /^(?:still true by |repaired by \w+; [^:]+: The pages still say what was checked in the )/  // the old answer was left as it is. An older ledger calls that repaired
function sentence(e) {
  const dates = text => data.pages ? text.replace(/\b(\d{4}\.\d{1,2}\.\d{1,2})\b/g, (_, v) => dated(v)) : text, on = version => data.pages ? `the pages of ${dated(version)}` : version
  let m
  if (e.kind === 'repair' && (m = e.text.match(/^(repaired|still true|taken back|needs a person) by (\w+); ([^:]+): ([\s\S]*)$/))) {
    if (LEFT.test(e.text)) return `Putright found that the old answer still holds. ${dates(full(m[4]))}`
    const who = {agent: 'The agent', lookup: 'A lookup', person: 'A person'}[m[2]] || 'Putright'
    return `${who} ${WROTE[m[1]]?.[m[3] === 'tell' ? 'tell' : ''] || 'found no answer that passes the checks, and left this one to a person.'} ${dates(full(m[4]))}`
  }
  if (e.kind === 'retested' && (m = e.text.match(/^Re-tested (\d+) answers? on (\S+?): ?(.*)$/))) return +m[1] ? `Tested ${count(+m[1], 'answer')} against ${on(m[2])}. ${full(counted(m[3]))}` : `Loaded ${on(m[2])}. There was no answer to test.`
  if (e.kind === 'checked' && (m = e.text.match(/^(.+?): ([\d].*)$/))) return `${dates(m[1])}. ${full(counted(m[2]))}`
  if (e.kind === 'release' && (m = e.text.match(/^Release (\S+) arrived/))) return data.pages ? `The pages of ${dated(m[1])} were loaded.` : e.text
  if (e.kind === 'overtaken' && (m = e.text.match(/^(\d+) .* when (\S+) came/))) return `${count(+m[1], 'correction')} still waited for a decision, and ${on(m[2])} did not agree with ${be(+m[1], 'it', 'them')}. ${be(+m[1], 'Its answer was', 'Their answers were')} tested once more.`
  if (e.kind === 'tracing') return /nowhere/.test(e.text) ? 'No trace is sent or kept.' : e.text
  return dates(e.text.replace(/\brepair(s?)\b/g, 'correction$1').replace(/\bThe operator\b/g, 'A person at the desk'))
}
let old = [], oldest = false  // the lines before the newest twelve, fetched only if somebody asks for them
function drawLog() {
  $('journal').hidden = !data.events.length
  const from = data.events.at(-1)?.id, all = [...data.events, ...old.filter(e => e.id < from)], confirmed = new Set()
  only($('journal').lastElementChild, [data.events[0]?.id ?? '', all.length, oldest, data.pages], () => {
    const lines = all.map(e => {
      if (e.kind === 'confirmed') confirmed.add(e.answer)
      else if (e.kind === 'repair' && confirmed.delete(e.answer) && /^(?:repaired|still true)/.test(e.text)) return null  // newest first: the line about letting it stand says this already
      const p = el('p', e.kind === 'error' ? 'problem' : ''), name = title(e.question || ''); p.append(el('span', 'time', dayAndHour(e.at)), ` ${sentence(e)}${e.by ? ` (${e.by})` : ''} `)
      const words = [e.person && (e.person.startsWith('visitor-') && e.person.length > 20 ? 'Live visitor' : e.person), e.question && `“${cut(name, 90)}”`].filter(Boolean).join(': '), card = data.cells.some(c => c.id === e.answer)
      if (words) p.append(card ? button(words, 'link', () => { scrollTo({top: 0}); pick(e.answer) }) : words); return p
    }).filter(Boolean)
    if (!oldest && from > 1) lines.push(button('Show older lines', 'link', async event => { event.target.disabled = true; try { const more = await get('/api/log?before=' + (all.at(-1).id)); old = [...old.filter(e => e.id < from), ...more]; oldest = more.length < 50; drawLog() } catch (e) { event.target.disabled = false; $('problem').textContent = e.message } }))
    if (!data.recorded) { const p = el('p'), a = el('a', '', 'Download the whole log'); a.href = '/api/log.csv'; p.append(a); lines.push(p) }
    return lines
  })
}

/* ---- The loop ---- */
// One at a time, so an older reply can never draw over a decision that was just made.
let turn = Promise.resolve(), asleep = 0
const refresh = () => turn = turn.catch(() => {}).then(update)
async function update() {
  const read = [...undoing.keys()].filter(url => undoing.get(url)), now = await get('/api/desk')
  if (now.recorded && now.day && !story) story = await get('/api/story').catch(() => null)  // a live copy and an older recording have none, so they are not asked for one
  data = now
  for (const n of [$('problem'), ...$('panel').querySelectorAll('.problem')]) if (/^The connection was lost/.test(n.textContent)) n.textContent = ''
  data.questions ||= []; data.owed ||= []; data.files ||= []; data.day ||= story?.days?.findLast(d => !d.check)?.day
  for (const r of data.repairs) r.again = data.work.again.includes(r.answer)
  every = data.repairs; byAnswer = new Map()
  const rank = r => !r ? 0 : undecided(r) ? 3 : r.approval === 'waiting' ? 2 : 1  // the last one, but what waits is never hidden behind what is decided, nor a finished repair behind a report
  for (const r of every) if (rank(r) >= rank(byAnswer.get(r.answer))) byAnswer.set(r.answer, r)
  data.repairs = [...byAnswer.values()]
  sort(); drawTop(); drawQueue(); drawDays(); drawLog(); drawLessons(); unlock(read)
  await show()
  isBack()
}
let took = 0  // how long the last look took. A slow one is not repeated at once.
const pace = () => !data ? 1000 : Math.max(took * 3, often())
const often = () => data.recorded ? 60000 : data.work.running || data.work.looking || data.work.again.length || Object.keys(data.work.steps).length ? 1000 : 3000
async function keepUp() {
  const began = Date.now()
  try { await refresh(); took = Date.now() - began; document.body.classList.remove('offline') } catch (error) {
    document.body.classList.add('offline')
    if (!data) { $('headline').textContent = 'The desk could not be opened'; $('under').textContent = `${reason(error)} This page tries again by itself.` }
  }
  setTimeout(keepUp, pace())
}

/* ---- Keys and buttons that are always there ---- */
$('again').querySelector('button').onclick = async () => { try { await send('/api/start-over'); drafts = {}; keepDrafts(); location.hash = ''; location.reload() } catch (e) { $('problem').textContent = e.message } }
$('lessons').ontoggle = () => { learnt = null; if (data) drawLessons() }
try { $('by').value = localStorage.getItem('putright name') || '' } catch {}  // some browsers keep nothing
$('by').oninput = () => { try { localStorage.setItem('putright name', me()) } catch {} }
$('find').oninput = () => { if (data) drawQueue() }
roam($('list'), '.item', false, node => small() || node.click())
$('list').addEventListener('keydown', e => { if (e.key === 'Enter' && !small()) setTimeout(() => $('panel').focus({preventScroll: true})) })
$('panel').addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    const open = [...$('panel').querySelectorAll('button')].find(b => b.getAttribute('aria-expanded') === 'true')
    e.preventDefault(); if (open) return open.click()
    const row = $('list').querySelector(`[data-id="${CSS.escape(chosen)}"]`); return small() ? leave() : row?.focus()
  }
  if (e.repeat || e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return
  const b = {a: '.yes', d: '.no'}[e.key]
  const pressed = b && $('panel').querySelector(b); if (!pressed) return
  e.preventDefault()
  if (Date.now() - arrived < 1000) return  // whoever presses twice meant the card before this one
  pressed.careful && document.activeElement !== pressed ? pressed.focus() : pressed.click()  // what needs a look, or is final, takes a second press
})
addEventListener('popstate', () => {
  const id = asked(), known = data && (id.startsWith(QUESTION) || data.cells.some(c => c.id === id))
  if (small() && !known) return leave()
  if (small()) document.body.classList.add('reading')
  const to = known ? id : first; if (to && to !== chosen) turnTo(to)
})
globalThis.pick = pick; globalThis.openDay = openDay
keepUp()
})()
