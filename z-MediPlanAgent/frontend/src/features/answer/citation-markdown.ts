type MarkdownNode = {
  type: string
  value?: string
  url?: string
  children?: MarkdownNode[]
}

const opening = '{{cite:'
// Streamdown's URL hardening preserves path-relative references.
const fragment = '/#mediplan-reference='
const literalNodes = new Set(['link', 'linkReference', 'image', 'imageReference', 'inlineCode', 'code', 'html', 'math', 'inlineMath'])

function citationIds(value: string) {
  return [...new Set(value.split(',').map(id => id.trim()).filter(id => /^[a-zA-Z0-9_-]+$/.test(id)))]
}

export function referenceIds(href: string | undefined) {
  if (!href?.startsWith(fragment)) return
  return citationIds(href.slice(fragment.length))
}

function replaceText(node: MarkdownNode): MarkdownNode[] {
  const text = node.value ?? ''
  const pieces: MarkdownNode[] = []
  let offset = 0
  const addText = (value: string) => { if (value) pieces.push({ type: 'text', value }) }
  for (const match of text.matchAll(/\{\{cite:([^{}\r\n]*)\}\}/g)) {
    const index = match.index ?? offset
    addText(text.slice(offset, index))
    pieces.push({ type: 'link', url: fragment + citationIds(match[1]).join(','),
      children: [{ type: 'text', value: '引用' }] })
    offset = index + match[0].length
  }
  const tail = text.slice(offset)
  const tokenStart = tail.lastIndexOf('{{')
  const token = tokenStart < 0 ? '' : tail.slice(tokenStart)
  const unfinished = token && (opening.startsWith(token) ||
    (token.startsWith(opening) && !token.includes('}}') && !/[\r\n]/.test(token)))
  if (!offset && !unfinished) return [node]
  addText(unfinished ? tail.slice(0, tokenStart) : tail)
  return pieces
}

export function remarkAnswerCitations() {
  return (tree: MarkdownNode) => {
    function visit(node: MarkdownNode): MarkdownNode[] {
      if (node.type === 'text') return replaceText(node)
      if (node.children && !literalNodes.has(node.type)) node.children = node.children.flatMap(visit)
      return [node]
    }
    visit(tree)
  }
}
