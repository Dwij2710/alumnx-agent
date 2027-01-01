const icon = { viewBox: '0 0 24 24', 'aria-hidden': true, focusable: false } as const

export const SendIcon = () => (
  <svg {...icon} width="24" height="24" fill="currentColor"><path d="M3.4 20.4 21 12.9a1 1 0 0 0 0-1.8L3.4 3.6a.7.7 0 0 0-1 .8L4.3 11l9.2 1-9.2 1-1.9 6.6a.7.7 0 0 0 1 .8Z" /></svg>
)
export const NewChatIcon = () => (
  <svg {...icon} width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
    <path d="M20 12.5V17a3 3 0 0 1-3 3H7l-4 2.5V7a3 3 0 0 1 3-3h6" /><path d="M18.5 2.5v6M15.5 5.5h6" />
  </svg>
)
export const Ticks = ({ read }: { read: boolean }) => (
  <svg viewBox="0 0 18 11" width="17" height="11" className={read ? 'ticks read' : 'ticks'} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" role="img" aria-label={read ? 'Read' : 'Sent'}>
    <path d="m1 6 3.2 3.4L11.4 1.4" />{read && <path d="m7.6 8.6.8.8 7.4-8" />}
  </svg>
)
export const BookIcon = () => (
  <svg {...icon} width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M4 5a2 2 0 0 1 2-2h14v15H6a2 2 0 0 0-2 2z" /><path d="M4 20a2 2 0 0 0 2 2h14" />
  </svg>
)
export const BackIcon = () => (
  <svg {...icon} width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round"><path d="M20 12H4.5M11 5l-7 7 7 7" /></svg>
)
export const DeleteIcon = () => (
  <svg {...icon} width="21" height="21" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round"><path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l.8 12.5h9.4L17.5 7M10.3 11v5M13.7 11v5" /></svg>
)
export const AttachIcon = () => (
  <svg {...icon} width="23" height="23" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round"><path d="m20 11.5-8.3 8.2a5.2 5.2 0 0 1-7.4-7.3l8.6-8.6a3.5 3.5 0 0 1 5 4.9l-8.6 8.6a1.8 1.8 0 0 1-2.5-2.5l7.6-7.6" /></svg>
)
export const JobIcon = () => (
  <svg {...icon} width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="7.5" width="18" height="12.5" rx="2" /><path d="M8.5 7.5V5.2A1.7 1.7 0 0 1 10.200 3.500h3.600a1.700 1.700 0 0 1 1.700 1.700v2.300M3 13h18" /></svg>
)
export const ArrowIcon = () => (
  <svg {...icon} width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M6 18 18 6M8.500 6H18v9.500" /></svg>
)
