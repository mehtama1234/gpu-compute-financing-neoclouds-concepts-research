import { useId as useReactId } from 'react';
import type { ReactElement } from 'react';

/* The finance entry's own few glyphs and helpers. They draw the same shapes as the kit's icons (check, notChecked,
   warning, minus, close, locked), kept here so the entry does not split the shared icon and utility code into chunks
   of their own (README, "Size budget"). */

export type Glyph = 'check' | 'notChecked' | 'warning' | 'minus' | 'close' | 'locked';

const SHAPES: Record<Glyph, ReactElement> = {
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  notChecked: <circle cx="12" cy="12" r="9" strokeDasharray="3 3" />,
  warning: <><path d="M12 3 2 20h20L12 3z" /><path d="M12 10v4M12 17v.5" /></>,
  minus: <path d="M5 12h14" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  locked: <><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4M12 15v2" /></>,
};

/** One glyph, hidden from assistive tech: the words beside it carry the meaning. */
export function FinGlyph({ name, size = 15, strokeWidth = 2.2 }: { name: Glyph; size?: number; strokeWidth?: number }) {
  return (
    <svg className="sd-icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {SHAPES[name]}
    </svg>
  );
}

/** Joins class names, leaving out empty ones. */
export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ');
}

/** A stable id for labels and descriptions. */
export function useFinId(): string {
  return `sd-fin-${useReactId().replace(/:/g, '')}`;
}

/** Small drawings for record kinds, used on inbox tiles and rows. */
export type KindGlyph = 'reconciliation' | 'tax' | 'cash' | 'advance' | 'expense' | 'refund' | 'goal' | 'invoice' | 'order' | 'receipt' | 'bank' | 'rule' | 'agent';

const KIND_PATHS: Record<KindGlyph, string> = {
  reconciliation: 'M4 8h13l-3-3M20 16H7l3 3',
  tax: 'M6 3h9l3 3v15H6zM9 16l6-6M9.5 10.5h.01M14.5 15.5h.01',
  cash: 'M5 7c0-1.7 3.1-3 7-3s7 1.3 7 3-3.1 3-7 3-7-1.3-7-3zM5 7v5c0 1.7 3.1 3 7 3s7-1.3 7-3V7M5 12v5c0 1.7 3.1 3 7 3s7-1.3 7-3v-5',
  advance: 'M3 7h18v10H3zM12 9.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5',
  expense: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6',
  refund: 'M9 14 4 9l5-5M4 9h11a5 5 0 0 1 0 10h-3',
  goal: 'M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8M12 11.5v1',
  invoice: 'M6 3h12v18H6zM9 8h6M9 12h6M9 16h3',
  order: 'M4 5h2l2 11h10l2-8H7M10 20h.01M17 20h.01',
  receipt: 'M3 9l9-5 9 5v10H3zM3 9l9 5 9-5M12 14v5',
  bank: 'M3 10h18L12 4zM5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18',
  rule: 'M5 4h14v16H5zM8 9h8M8 13h8M8 17h5',
  agent: 'M7 8h10v10H7zM12 4v4M9.5 12.5h.01M14.5 12.5h.01M10 15.5h4M4 12h3M17 12h3',
};

/**
 * One record-kind drawing, hidden from assistive tech.
 * @board FnQueue, FnStudio
 */
export function KindMark({ kind, size = 22 }: { kind: KindGlyph; size?: number }) {
  return (
    <svg className="sd-icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={KIND_PATHS[kind]} />
    </svg>
  );
}
