import type { ReactNode } from 'react';
import { ScrollFrame } from '../components/ScrollFrame';
import { cx } from './glyphs';
import './finance.css';

/* ---------- The flow ---------- */

export interface FlowStage {
  name: string;
  what: string;
  /** Where it stands, in words. */
  word: string;
  tone?: 'open' | 'bad' | 'good';
}

/**
 * Match, reconcile, close checklist, evidence packet: the flow as numbered boxes joined by arrows, each saying where
 * it stands. A blocked stage has a hold edge; a done one an ink edge.
 * @board FnClose
 */
export function CloseFlow({ stages, label, className }: { stages: FlowStage[]; label: string; className?: string }) {
  return (
    <ol className={cx('sd-cflow', className)} aria-label={label}>
      {stages.map((g, i) => (
        <li key={g.name} className={cx('sd-ftile', g.tone === 'bad' && 'is-bad', g.tone === 'good' && 'is-good')}>
          <span className="sd-fsec__k">{i + 1}</span><b>{g.name}</b><span>{g.what}</span><span className="sd-ftile__w">{g.word}</span>
        </li>
      ))}
    </ol>
  );
}

/* ---------- Match ---------- */

export interface MatchDoc { kind: string; ref: string }
export interface MatchRow {
  row: string;
  /** One value per document, in the documents' order. */
  values: string[];
  result: string;
  /** The row does not agree. */
  differs?: boolean;
  /** Draw the values as figures (monospace). */
  figures?: boolean;
}

/**
 * The documents side by side, one column each with its reference, and a result per row. Rows that do not agree sit
 * on a peach wash and their result is in rust.
 * @board FnClose
 */
export function MatchTable({ docs, rows, caption, className }: { docs: MatchDoc[]; rows: MatchRow[]; caption: string; className?: string }) {
  return (
    <div className={cx('sd-match', className)} role="region" aria-label={caption} tabIndex={0}>
      <table className="sd-ft sd-match__t">
        <caption className="sd-vh">{caption}</caption>
        <thead><tr><td />{docs.map((d) => <th scope="col" key={d.ref}>{d.kind}<span>{d.ref}</span></th>)}<th scope="col">Result</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.row} className={cx(r.differs && 'is-hl')}>
              <th scope="row">{r.row}</th>
              {r.values.map((v, i) => <td key={i} className={cx(r.figures && 'is-fig')}>{v}</td>)}
              <td className="sd-match__res">{r.result}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------- Reconcile ---------- */

export interface Figure { label: string; value: string; hold?: boolean }

/**
 * A row of labelled figures: ledger balance, bank statement, items matched, difference.
 * @board FnClose
 */
export function FigureRow({ figures, className }: { figures: Figure[]; className?: string }) {
  return (
    <dl className={cx('sd-figrow', className)}>
      {figures.map((f) => <div key={f.label}><dt>{f.label}</dt><dd className={cx(f.hold && 'is-hold')}>{f.value}</dd></div>)}
    </dl>
  );
}

export interface Cause { value: number; label: string }

/**
 * A difference split into its possible causes, to scale. Dashed while the causes are not confirmed; solid once they
 * are. One image with every cause in its name.
 * @board FnClose
 */
export function CauseBar({ causes, per, confirmed = false, label, className }: { causes: Cause[]; per: number; confirmed?: boolean; label: string; className?: string }) {
  const w = Math.round(causes.reduce((t, c) => t + c.value, 0) / per);
  let x = 0;
  return (
    <ScrollFrame label={`${label}, scrolls sideways`} className="sd-frame--flat">
    <svg className={cx('sd-cause', confirmed && 'is-confirmed', className)} width={w + 4} height={34} viewBox={`0 0 ${w + 4} 34`} role="img" aria-label={label}>
      {causes.map((c, i) => {
        const cw = Math.round(c.value / per); const at = x + 2; x += cw;
        return (
          <g key={c.label}>
            <rect x={at} y="2" width={cw} height="30" className={cx('sd-cause__part', i === 0 && 'is-first')} />
            <text x={at + 6} y="21" className="sd-cause__txt">{c.label}</text>
          </g>
        );
      })}
    </svg>
    </ScrollFrame>
  );
}

/* ---------- Close checklist ---------- */

/** The close service's control word for one area. */
export type AreaControl = 'BLOCKED' | 'READY' | 'NOT_IN_SCOPE';
export const AREA_CONTROL_WORDS: Record<AreaControl, string> = { BLOCKED: 'Blocked', READY: 'Ready', NOT_IN_SCOPE: 'Not in scope' };

export interface CloseArea { area: string; line: string; control: AreaControl }

/**
 * One tile per close area with its control word: Blocked (hold edge), Ready (ink edge), Not in scope (dashed).
 * @board FnClose
 */
export function AreaControls({ areas, label, className }: { areas: CloseArea[]; label: string; className?: string }) {
  return (
    <ul className={cx('sd-areas', className)} aria-label={label}>
      {areas.map((a) => (
        <li key={a.area} className={cx('sd-ftile', a.control === 'BLOCKED' ? 'is-bad' : a.control === 'READY' ? 'is-good' : 'is-dash')}>
          <b>{a.area}</b><span>{a.line}</span><span className="sd-ftile__w">{AREA_CONTROL_WORDS[a.control]}</span>
        </li>
      ))}
    </ul>
  );
}

export interface LadderStep { step: string; what: string; state?: 'done' | 'now' }

/**
 * Prepared, reviewed, ready, signed off: four steps, each by a different hand, the current one shaded.
 * @board FnClose
 */
export function SignOffLadder({ steps, label, className }: { steps: LadderStep[]; label: string; className?: string }) {
  return (
    <ol className={cx('sd-ladder', className)} aria-label={label}>
      {steps.map((l) => <li key={l.step} className={cx(l.state && `is-${l.state}`)} aria-current={l.state === 'now' ? 'step' : undefined}><b>{l.step}</b><span>{l.what}</span></li>)}
    </ol>
  );
}

/* ---------- The evidence packet ---------- */

export interface EvidencePacketProps {
  /** "Close evidence packet · CLOSE-UX-09". */
  title: string;
  period: string;
  /** CLOSED or BLOCKED, as the packet says it. */
  closeStatus: 'CLOSED' | 'BLOCKED';
  /** The packet's own check (its status is always VERIFIED): words and code. */
  checked: ReactNode;
  facts: Array<{ label: string; value: ReactNode }>;
  counts: Array<{ n: string; what: string }>;
  digest: string;
  note: string;
  className?: string;
}

/**
 * The close evidence packet: CLOSED or BLOCKED in large type, the packet's own check, period, blocking reasons,
 * that it has no financial authority and writes nothing, what it holds, and its digest.
 * @board FnClose
 */
export function EvidencePacket({ title, period, closeStatus, checked, facts, counts, digest, note, className }: EvidencePacketProps) {
  return (
    <section className={cx('sd-packet', className)} aria-label="Close evidence packet">
      <div className="sd-packet__top">
        <span className="sd-packet__title">{title}</span>
        <b className="sd-packet__period">{period}</b>
        <span className={cx('sd-packet__status', `is-${closeStatus.toLowerCase()}`)}>{closeStatus}</span>
      </div>
      <dl className="sd-packet__facts">
        <div><dt>Packet checked</dt><dd>{checked}</dd></div>
        {facts.map((f) => <div key={f.label}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}
      </dl>
      <ul className="sd-packet__counts" aria-label="What the packet holds">
        {counts.map((c) => <li key={c.what}><b>{c.n}</b>{c.what}</li>)}
      </ul>
      <div className="sd-packet__foot"><code>Evidence digest {digest}</code><p className="sd-fin__note">{note}</p></div>
    </section>
  );
}
