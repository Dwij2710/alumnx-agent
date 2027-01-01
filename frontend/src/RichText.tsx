import type { ReactNode } from 'react'

// WhatsApp-style text: *bold*, "- " lists, links, emails and phone numbers. Built as React nodes, never as raw HTML.
const INLINE =
  /\*([^*\n]+)\*|(https?:\/\/[^\s)]+)|([\w.+-]+@[\w-]+(?:\.[\w-]+)+)|((?:[\w-]+\.)+(?:com|in|org|io|ai|dev|net)\b(?:\/[^\s),]*)?)|(\+\d[\d\s-]{8,}\d)/g

function link(href: string, text: string, key: number) {
  const outside = href.startsWith('http')
  return (
    <a key={key} href={href} {...(outside ? { target: '_blank', rel: 'noreferrer' } : {})}>
      {text}
    </a>
  )
}

function inline(text: string): ReactNode[] {
  const nodes: ReactNode[] = []
  let end = 0
  for (const match of text.matchAll(INLINE)) {
    const [whole, bold, url, email, domain, phone] = match
    nodes.push(text.slice(end, match.index))
    end = match.index + whole.length
    if (bold) nodes.push(<strong key={end}>{inline(bold)}</strong>)
    else if (email) nodes.push(link(`mailto:${email}`, email, end))
    else if (phone) nodes.push(link(`tel:${phone.replace(/[^\d+]/g, '')}`, phone, end))
    else {
      const shown = (url ?? domain).replace(/[.,;:!?]+$/, '')
      end -= whole.length - shown.length
      nodes.push(link(url ? shown : `https://${shown}`, shown, end))
    }
  }
  nodes.push(text.slice(end))
  return nodes
}

export function RichText({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let items: string[] = []
  const closeList = () => {
    if (items.length) blocks.push(<ul key={blocks.length}>{items.map((item, i) => <li key={i}>{inline(item)}</li>)}</ul>)
    items = []
  }
  for (const line of text.split('\n')) {
    const item = line.match(/^\s*(?:[-•]|\*(?=\s))\s+(.*)$/)
    if (item) items.push(item[1])
    else {
      closeList()
      if (line.trim()) blocks.push(<p key={blocks.length}>{inline(line)}</p>)
    }
  }
  closeList()
  return <>{blocks}</>
}
