// Everything from people, models and GitHub is placed as text, never as HTML.
function el(tag, cls, text) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text !== undefined) node.textContent = text
  return node
}
async function call(url, options) {
  const reply = await fetch(url, options)
  const body = await reply.json().catch(() => ({}))
  if (!reply.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'That did not work. Please check what you typed and try again.')
  return body
}
const get = url => call(url)
const send = (url, body) => call(url, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body || {})})
async function loop(work, every) {
  try { await work(); document.body.classList.remove('offline') } catch (error) { console.error(error); document.body.classList.add('offline') }
  setTimeout(() => loop(work, every), every)
}
function inline(node, text) {
  text.split(/(`[^`]+`)/).forEach(part => node.append(part.startsWith('`') && part.length > 2 ? el('code', '', part.slice(1, -1)) : part))
  return node
}
function prose(text) {
  const box = el('div', 'prose')
  text.split(/```(?:python|py)?[^\n]*\n([\s\S]*?)```/).forEach((part, i) => {
    if (i % 2) {
      const pre = el('pre'), copy = el('button', 'copy', 'Copy')
      copy.type = 'button'
      copy.onclick = async () => { await navigator.clipboard.writeText(part.trimEnd()); copy.textContent = 'Copied'; setTimeout(() => copy.textContent = 'Copy', 1500) }
      pre.append(el('code', '', part.trimEnd()))
      const wrap = el('div', 'code'); wrap.append(pre, copy); box.append(wrap)
      return
    }
    for (const block of part.split(/\n{2,}/)) {
      const lines = block.split('\n').filter(l => l.trim())
      if (!lines.length) continue
      const items = lines.filter(l => /^\s*[-*] /.test(l))
      const text = lines.filter(l => !/^\s*[-*] /.test(l))
      if (text.length) box.append(inline(el('p'), text.join(' ')))
      if (items.length) { const list = el('ul'); items.forEach(l => list.append(inline(el('li'), l.replace(/^\s*[-*] /, '')))); box.append(list) }
    }
  })
  return box
}
