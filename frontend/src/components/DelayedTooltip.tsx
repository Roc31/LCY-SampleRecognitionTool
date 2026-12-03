import {useEffect, useId, useLayoutEffect, useRef, useState} from 'react';
import type {ReactNode} from 'react';
import {createPortal} from 'react-dom';

export const NAME_TOOLTIP_DELAY = 400;

export function DelayedTooltip({text, className, children}: {
  text: string; className?: string; children: ReactNode;
}) {
  const anchor = useRef<HTMLSpanElement>(null), bubble = useRef<HTMLDivElement>(null);
  const [hovered, setHovered] = useState(false), [open, setOpen] = useState(false);
  const [position, setPosition] = useState({left: 12, top: 12});
  const id = useId();
  const hide = () => {setHovered(false); setOpen(false);};

  useEffect(() => {
    setOpen(false);
    if (!hovered || !text.trim()) return;
    const timer = window.setTimeout(() => setOpen(true), NAME_TOOLTIP_DELAY);
    const dismiss = () => {setHovered(false); setOpen(false);};
    const key = (event: KeyboardEvent) => {if (event.key === 'Escape') dismiss();};
    window.addEventListener('scroll', dismiss, true);
    window.addEventListener('resize', dismiss);
    window.addEventListener('keydown', key);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('scroll', dismiss, true);
      window.removeEventListener('resize', dismiss);
      window.removeEventListener('keydown', key);
    };
  }, [hovered, text]);

  useLayoutEffect(() => {
    if (!open || !anchor.current || !bubble.current) return;
    const rect = anchor.current.getBoundingClientRect(), tip = bubble.current.getBoundingClientRect();
    const left = Math.max(12, Math.min(rect.left, window.innerWidth - tip.width - 12));
    const below = rect.bottom + 8;
    const top = below + tip.height <= window.innerHeight - 12 ? below
      : Math.max(12, rect.top - tip.height - 8);
    setPosition({left, top});
  }, [open, text]);

  return <span ref={anchor} className={className} aria-describedby={open ? id : undefined}
    onPointerEnter={() => setHovered(true)} onPointerLeave={hide} onPointerDown={hide}
    onDragStartCapture={hide}>
    {children}
    {open && createPortal(<div ref={bubble} id={id} role="tooltip" className="name-tooltip"
      style={position}>{text}</div>, document.body)}
  </span>;
}
