import type { ReactNode } from 'react';
import { ScrollFrame } from '../components/ScrollFrame';
import { CLAIM_ORDER, CLAIM_WORDS, FINANCE } from '../content/finance-words';
import type { ClaimStatus } from '../content/finance-words';
import { FinGlyph, cx } from './glyphs';
import type { Glyph } from './glyphs';
import './finance.css';

/* ---------- Claim marks ---------- */

const CLAIM_ICON: Record<ClaimStatus, Glyph> = {
  VERIFIED: 'check', OBSERVED: 'notChecked', CONFLICTING: 'warning', ABSTAINED: 'minus', UNSUPPORTED: 'close', REDACTED: 'locked',
};
const CLAIM_TONE: Record<ClaimStatus, string> = {
  VERIFIED: 'ok', OBSERVED: 'open', CONFLICTING: 'gap', ABSTAINED: 'open', UNSUPPORTED: 'gap', REDACTED: 'muted',
};

export interface ClaimMarkProps {
  /** The platform's claim status (evidence-claim.v1). */
  claim: ClaimStatus;
  /** Override the words. */
  children?: ReactNode;
  className?: string;
}

/**
 * One claim status as an icon and its words: Confirmed, Not checked, Don't agree, Not recorded, No evidence, Not shown
 * to you. The words carry the meaning; the icon and tone repeat it.
 * @board FnApprove, FnCase, FnClose
 */
export function ClaimMark({ claim, children, className }: ClaimMarkProps) {
  return (
    <span className={cx('sd-fclaim', `sd-fclaim--${CLAIM_TONE[claim]}`, className)}>
      <FinGlyph name={CLAIM_ICON[claim]} />
      {children ?? CLAIM_WORDS[claim].mark}
    </span>
  );
}

export interface ClaimKeyProps {
  title?: string;
  note?: string;
  /** Show the platform's own code beside each meaning. */
  codes?: boolean;
  className?: string;
}

/**
 * The six claim words with what each means, and the platform code each one stands for.
 * @board FnApprove
 */
export function ClaimKey({ title = FINANCE.claimKeyTitle, note = FINANCE.claimKeyNote, codes = true, className }: ClaimKeyProps) {
  return (
    <section className={cx('sd-fin-card', 'sd-fclaimkey', className)} aria-label={title}>
      <p className="sd-fin__lab sd-fin__lab--ink">{title}</p>
      <dl className="sd-fclaimkey__list">
        {CLAIM_ORDER.map((c) => (
          <div className="sd-fclaimkey__row" key={c}>
            <dt><ClaimMark claim={c} /></dt>
            <dd>{CLAIM_WORDS[c].means}{codes && <> <code>{c}</code></>}</dd>
          </div>
        ))}
      </dl>
      <p className="sd-fin__note">{note}</p>
    </section>
  );
}

/* ---------- Checked-for-you list ---------- */

export interface CheckLine {
  claim: ClaimStatus;
  what: string;
  detail: string;
  /** Where it was checked ("Invoice capture"). */
  src: string;
}

export interface CheckListProps {
  title: string;
  /** The status tag beside the title (usually Our reading: the assistant found these). */
  tag?: ReactNode;
  aside?: string;
  checks: CheckLine[];
  /** Leave out the heading row (a picture above already titles the list). */
  bare?: boolean;
  className?: string;
}

/**
 * What has been checked, one line each: the claim word first, then what and the detail, then where. Lines that do not
 * agree, or have nothing to go on, sit on a peach wash.
 * @board FnApprove, FnCase, FnClose
 */
export function CheckList({ title, tag, aside, checks, bare = false, className }: CheckListProps) {
  return (
    <section className={cx('sd-checks', className)} aria-label={title}>
      {!bare && <div className="sd-fin__head"><h3 className="sd-fin__h">{title}</h3>{tag}{aside && <span className="sd-fin__note sd-fin__push">{aside}</span>}</div>}
      <ul className="sd-checks__list">
        {checks.map((c) => (
          <li key={`${c.claim}-${c.what}`} className={cx('sd-checks__row', (c.claim === 'CONFLICTING' || c.claim === 'ABSTAINED') && 'is-warn')}>
            <ClaimMark claim={c.claim} />
            <span><b>{c.what}</b> · {c.detail}</span>
            <span className="sd-checks__src">{c.src}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/* ---------- Who acts ---------- */

export interface RoleStep {
  /** "Asked for it", "Decides · now". */
  label: string;
  /** The role, in bold ("Case worker"). Leave out for a plain line. */
  role?: string;
  /** The rest of the line ("· accounts payable"). */
  line: string;
  now?: boolean;
}

/**
 * Who acts on a case, left to right: who asked, who prepared it, who decides now, what happens then. The maker and
 * the checker are always two cells.
 * @board FnApprove
 */
export function RoleStrip({ steps, label, className }: { steps: RoleStep[]; label: string; className?: string }) {
  return (
    <ol className={cx('sd-strip', className)} aria-label={label}>
      {steps.map((s) => (
        <li key={s.label} className={cx('sd-strip__s', s.now && 'is-now')} aria-current={s.now ? 'step' : undefined}>
          <span className="sd-strip__l">{s.label}</span>
          <span>{s.role && <b>{s.role}</b>}{s.role ? ' ' : ''}{s.line}</span>
        </li>
      ))}
    </ol>
  );
}

/* ---------- Pictures to scale ---------- */

export interface SplitPart {
  /** Its value, in the bar's unit. */
  value: number;
  kind: 'solid' | 'hatch' | 'gap';
  /** Words drawn inside the part, when it is wide enough. */
  label?: string;
}

export interface SplitBarProps {
  parts: SplitPart[];
  /** How many units one pixel stands for. */
  per: number;
  /** Ruler marks, in the bar's unit, with their words. */
  ticks?: Array<[number, string]>;
  /** The whole picture in words. */
  label: string;
  className?: string;
}

/**
 * A bar drawn to scale: each part's width is its value divided by `per`, so 480,000 at 1,000 a pixel is 480 px. Solid
 * for what is supported, hatched for what is asked, dashed for what is not established. An SVG with its words as its
 * name.
 * @board FnApprove, FnCase, FnClose
 */
export function SplitBar({ parts, per, ticks = [], label, className }: SplitBarProps) {
  const w = Math.round(parts.reduce((t, p) => t + p.value, 0) / per);
  const h = ticks.length ? 52 : 34;
  let x = 0;
  return (
    <ScrollFrame label={`${label}, scrolls sideways`} className="sd-frame--flat">
    <svg className={cx('sd-fsplit', className)} width={w + 40} height={h} viewBox={`0 0 ${w + 40} ${h}`} role="img" aria-label={label}>
      <defs>
        <pattern id="sd-fsplit-hatch" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="10" height="10" className="sd-fsplit__h1" /><rect width="5" height="10" className="sd-fsplit__h2" />
        </pattern>
      </defs>
      <rect x="1" y="1" width={w + 2} height="32" rx="3" className="sd-fsplit__frame" />
      {parts.map((p, i) => {
        const pw = Math.round(p.value / per);
        const at = x + 2; x += pw;
        return (
          <g key={i}>
            <rect x={at} y="2" width={pw} height="30" className={`sd-fsplit__${p.kind}`} />
            {i > 0 && <line x1={at} x2={at} y1="2" y2="32" className={`sd-fsplit__cut sd-fsplit__cut--${p.kind}`} />}
            {p.label && <text x={at + 8} y="21" className="sd-fsplit__txt">{p.label}</text>}
          </g>
        );
      })}
      {ticks.map(([v, t], i) => (
        <text key={t} x={Math.round(v / per) + 2} y="48" textAnchor={i === 0 ? 'start' : 'middle'} className="sd-fsplit__tick" aria-hidden="true">{t}</text>
      ))}
    </svg>
    </ScrollFrame>
  );
}

export interface LimitBarProps {
  /** What is asked, in the bar's unit; leave out when it is not established. */
  ask?: number;
  limit: number;
  per: number;
  label: string;
  className?: string;
}

/**
 * An ask against a limit, to scale: the ask as a filled bar, the limit as an upright line.
 * @board FnApprove
 */
export function LimitBar({ ask, limit, per, label, className }: LimitBarProps) {
  const lw = Math.round(limit / per);
  return (
    <svg className={cx('sd-limit', className)} width={lw + 20} height={22} viewBox={`0 0 ${lw + 20} 22`} role="img" aria-label={label}>
      {ask !== undefined && <rect x="0.75" y="5.75" width={Math.round(ask / per) - 1.5} height="10.5" rx="2" className="sd-limit__ask" />}
      <line x1={lw} x2={lw} y1="0" y2="22" className="sd-limit__cap" />
    </svg>
  );
}

/* ---------- Changed evidence ---------- */

export interface ChangedRow { label: string; was: string; now: string }

export interface ChangedEvidenceProps {
  head?: string;
  wasLabel: string;
  nowLabel: string;
  rows: ChangedRow[];
  /** What it means and the safe next step. */
  children?: ReactNode;
  className?: string;
}

/**
 * Changed evidence interrupts: what changed, old struck through beside new, and what to do instead of submitting the
 * old brief. An alert, so a screen reader hears it at once.
 * @board FnApprove
 */
export function ChangedEvidence({ head = FINANCE.evidenceChanged, wasLabel, nowLabel, rows, children, className }: ChangedEvidenceProps) {
  return (
    <div className={cx('sd-changed', className)} role="alert">
      <p className="sd-changed__head"><FinGlyph name="warning" size={20} strokeWidth={2} />{head}</p>
      <table className="sd-ft">
        <thead><tr><th scope="col">{FINANCE.whatChanged}</th><th scope="col">{wasLabel}</th><th scope="col">{nowLabel}</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}><th scope="row">{r.label}</th><td><s>{r.was}</s></td><td><span aria-hidden="true">→ </span>{r.now}</td></tr>
          ))}
        </tbody>
      </table>
      {children && <p className="sd-changed__line">{children}</p>}
    </div>
  );
}

/* ---------- Receipts ---------- */

export type ReceiptState = 'done' | 'pending' | 'todo';
export interface ReceiptStep { step: string; line: string; state: ReceiptState }

export interface ReceiptTrailProps {
  steps: ReceiptStep[];
  title?: string;
  note?: ReactNode;
  /** Actions under the steps, such as "Check if it went through". */
  children?: ReactNode;
  className?: string;
}

/**
 * Sent, acknowledged, read back: three steps, because sent is not the same as done. A dashed ring is pending; a
 * filled dot is done. The last step is the readback from the system of record.
 * @board FnApprove, FnCase
 */
export function ReceiptTrail({ steps, title = FINANCE.receiptTitle, note, children, className }: ReceiptTrailProps) {
  return (
    <section className={cx('sd-fin-card', 'sd-freceipt', className)} aria-label={title}>
      <p className="sd-fin__lab sd-fin__lab--ink">{title}</p>
      <ol className="sd-freceipt__list">
        {steps.map((s) => (
          <li key={s.step} className={`sd-freceipt__step is-${s.state}`}>
            <span className="sd-freceipt__dot" aria-hidden="true" />
            <span className="sd-freceipt__words"><b>{s.step}</b><span>{s.line}</span></span>
          </li>
        ))}
      </ol>
      {children}
      {note && <p className="sd-fin__note">{note}</p>}
    </section>
  );
}

/* ---------- Pressed choices ---------- */

export interface PressedChoicesProps<T extends string> {
  label: string;
  value: T;
  options: Array<{ value: T; label: string }>;
  onChange: (v: T) => void;
  className?: string;
}

/**
 * A row of toggle buttons where one is pressed: the view or state a board shows.
 * @board FnApprove, FnQueue, FnCase, FnClose, FnStudio
 */
export function PressedChoices<T extends string>({ label, value, options, onChange, className }: PressedChoicesProps<T>) {
  return (
    <div className={cx('sd-pressed', className)} role="group" aria-label={label}>
      <span className="sd-pressed__label" aria-hidden="true">{label}</span>
      {options.map((o) => (
        <button key={o.value} type="button" className="sd-btn sd-btn--secondary sd-fin-b" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}
