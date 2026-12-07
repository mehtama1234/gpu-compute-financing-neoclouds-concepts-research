import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { cx } from '../utils';
import './ScrollFrame.css';

/* ---------- ScrollFrame ---------- */

export interface ScrollFrameProps {
  /** The region's name, read aloud ("Boundary chain, scrolls sideways"). */
  label: string;
  children: ReactNode;
  hint?: ReactNode;
  /** Run edge to edge on phones (no side borders). */
  bleed?: boolean;
  /** The hint once scrolled to the end; it stays in place so the frame never jumps. */
  endHint?: ReactNode;
  /** Open scrolled to the end (a doc page showing that state). */
  startAtEnd?: boolean;
  /** Draw the keyboard focus ring, for a page that documents the states. */
  force?: 'focus';
  className?: string;
}

/**
 * A figure wider than the column keeps its scale and scrolls inside this frame; it is never squeezed.
 * The hint and the edge shade say there is more. The frame takes keyboard focus so arrow keys scroll it.
 * @board RpFrame
 */
export function ScrollFrame({ label, children, hint = 'Scroll sideways to see all of it →', bleed, endHint, startAtEnd, force, className }: ScrollFrameProps) {
  const sc = useRef<HTMLDivElement>(null);
  const [edges, setEdges] = useState({ overflow: false, left: false, right: false });
  const measure = useCallback(() => {
    const el = sc.current;
    if (!el) return;
    const overflow = el.scrollWidth > el.clientWidth + 1;
    setEdges({ overflow, left: overflow && el.scrollLeft > 1, right: overflow && el.scrollLeft + el.clientWidth < el.scrollWidth - 1 });
  }, []);
  useEffect(() => {
    if (startAtEnd && sc.current) sc.current.scrollLeft = sc.current.scrollWidth;
    measure();
    const el = sc.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [measure]);
  return (
    <figure className={cx('sd-frame', bleed && 'sd-frame--bleed', edges.left && 'has-left', edges.right && 'has-right', className)}>
      <div ref={sc} className="sd-frame__scroll" tabIndex={0} role="region" aria-label={label} onScroll={measure} data-force={force}>
        {children}
      </div>
      <span className="sd-frame__edge sd-frame__edge--l" aria-hidden="true" />
      <span className="sd-frame__edge sd-frame__edge--r" aria-hidden="true" />
      {edges.overflow && <p className="sd-frame__hint">{endHint && !edges.right ? endHint : hint}</p>}
    </figure>
  );
}
