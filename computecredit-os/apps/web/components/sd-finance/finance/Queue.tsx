import type { ReactNode } from 'react';
import { ScrollFrame } from '../components/ScrollFrame';
import { FINANCE } from '../content/finance-words';
import { KindMark, cx } from './glyphs';
import type { KindGlyph } from './glyphs';
import './finance.css';

/* ---------- Lists the inbox reads ---------- */

const TILE: Record<string, string> = { read: '', notServed: 'is-dash', failed: 'is-bad' };

/** How a record list answered: read, not served yet (404, 405 or 501), or a read that failed. */
export type ListAnswer = 'read' | 'notServed' | 'failed';

export interface InboxSource {
  kind: string;
  glyph: KindGlyph;
  /** The exception statuses that bring its records into the inbox, in words ("Exception, not observed"). */
  statuses: string;
  answer: ListAnswer;
  /** Records in exception, when read. */
  count?: number;
}

export interface SourceTilesProps {
  label: string;
  /** The one-line tally beside the label. */
  line: string;
  sources: InboxSource[];
  onRetry?: (kind: string) => void;
  note?: ReactNode;
  className?: string;
}

/**
 * One tile per record list the inbox reads. Solid: read, with its count. Dashed: not served yet, left out of the
 * count. Hold red: the read failed, with "Retry the read" (the read only, never a command).
 * @board FnQueue
 */
export function SourceTiles({ label, line, sources, onRetry, note, className }: SourceTilesProps) {
  return (
    <section className={cx('sd-srcs', className)} aria-label={label}>
      <div className="sd-fin__head"><h3 className="sd-fin__h">{label}</h3><span className="sd-fin__note sd-fin__push">{line}</span></div>
      <ul className="sd-srcs__tiles">
        {sources.map((t) => (
          <li key={t.kind} className={cx('sd-ftile', TILE[t.answer])}>
            <KindMark kind={t.glyph} />
            <b>{t.kind}</b>
            <span>{t.statuses}</span>
            <span className="sd-ftile__w">{t.answer === 'read' ? FINANCE.readCount(t.count ?? 0) : FINANCE.listAnswers[t.answer]}</span>
            {t.answer === 'failed' && onRetry && <button type="button" className="sd-btn sd-btn--secondary sd-fin-b sd-srcs__retry" onClick={() => onRetry(t.kind)}>{FINANCE.retryRead}</button>}
          </li>
        ))}
      </ul>
      {note && <p className="sd-fin__note">{note}</p>}
    </section>
  );
}

/**
 * The three ways a list can answer, as a key: the tile style beside what it means.
 * @board FnQueue
 */
export function ListAnswerKey({ title, lines, className }: { title: string; lines: Record<ListAnswer, string>; className?: string }) {
  return (
    <section className={cx('sd-fin-card', className)} aria-label={title}>
      <p className="sd-fin__lab sd-fin__lab--ink">{title}</p>
      <dl className="sd-srcs__key">
        {(['read', 'notServed', 'failed'] as ListAnswer[]).map((a) => (
          <div key={a}><dt className={cx('sd-ftile', 'sd-ftile--key', TILE[a])}><b>{FINANCE.listAnswers[a]}</b></dt><dd>{lines[a]}</dd></div>
        ))}
      </dl>
    </section>
  );
}

/* ---------- Due this week ---------- */

export interface DueDay {
  label: string;
  today?: boolean;
  /** Records that need you, and records waiting on others, due that day. */
  need: number;
  wait: number;
}

/**
 * Due this week, to scale: one block per record, stacked per day; filled blocks need you, dashed ones wait on
 * others. One image with the counts in its name.
 * @board FnQueue
 */
export function DueWeek({ days, title, scaleNote, keyNeed, keyWait, className }: { days: DueDay[]; title: string; scaleNote: string; keyNeed: string; keyWait: string; className?: string }) {
  const say = `${days.map((d) => `${d.label}: ${d.need + d.wait} ${d.need + d.wait === 1 ? 'record' : 'records'}`).join('; ')}.`;
  return (
    <section className={cx('sd-due', className)} aria-label={title}>
      <div className="sd-due__pic">
        <div className="sd-fin__head"><h3 className="sd-fin__h">{title}</h3><span className="sd-fin__note sd-fin__push">{scaleNote}</span></div>
        <ScrollFrame label={`${title}, scrolls sideways`} className="sd-frame--flat">
          <svg className="sd-fsplit" width={days.length * 100} height="74" viewBox={`0 0 ${days.length * 100} 74`} role="img" aria-label={say}>
            {days.map((d, i) => (
              <g key={d.label}>
                {Array.from({ length: d.need + d.wait }, (_, k) => (
                  <rect key={k} x={i * 100 + 35} y={38 - k * 19} width="30" height="16" rx="2" className={k < d.need ? 'sd-agents__a' : 'sd-agents__s'} />
                ))}
                <text x={i * 100 + 50} y="70" textAnchor="middle" className={cx('sd-fsplit__tick', d.today && 'sd-fin__today')}>{d.label}</text>
              </g>
            ))}
          </svg>
        </ScrollFrame>
      </div>
      <p className="sd-agents__key sd-fin__note"><span><span className="sd-agents__k" />{keyNeed}</span><span><span className="sd-agents__k sd-agents__k--s" />{keyWait}</span></p>
    </section>
  );
}

/* ---------- Groups and rows ---------- */

/**
 * A group of the inbox: its title, how many, and a note on why they are here.
 * @board FnQueue
 */
export function InboxGroup({ title, count, note, noteEnd = false, children, className }: { title: string; count: number; note?: string; noteEnd?: boolean; children: ReactNode; className?: string }) {
  return (
    <section className={cx('sd-igrp', className)} aria-label={`${title} ${count}`}>
      <h3 className="sd-igrp__h"><b>{title}</b><span className="sd-igrp__n">{count}</span>{note && <span className={cx('sd-fin__note', noteEnd && 'sd-fin__push')}>{note}</span>}</h3>
      {children}
    </section>
  );
}

export interface InboxRecord {
  id: string;
  kind: string;
  glyph: KindGlyph;
  /** The exception status, in words ("Exception", "Failed"). */
  status: string;
  title: string;
  line: string;
  step: string;
  due: string;
  /** The role that holds the command for it in this status. */
  holder: string;
  /** A mark for records that just arrived ("New since 09:16"), until opened. */
  mark?: string;
}

/**
 * A record that needs you: drawing, title with kind and status, what is wrong, the step, the due date, and Open.
 * @board FnQueue
 */
export function InboxRow({ record, onOpen }: { record: InboxRecord; onOpen?: (r: InboxRecord) => void }) {
  const r = record;
  return (
    <div className="sd-irow">
      <span className="sd-irow__glyph"><KindMark kind={r.glyph} size={16} /></span>
      <span className="sd-irow__what"><span className="sd-irow__top"><b>{r.title}</b><span className="sd-fin-chip">{r.kind} · {r.status}</span>{r.mark && <span className="sd-fin-chip sd-fin-chip--rust">{r.mark}</span>}</span><span className="sd-irow__line">{r.line}</span></span>
      <span className="sd-irow__meta"><span className="sd-fin__note">{FINANCE.step}</span>{r.step}</span>
      <span className="sd-irow__meta"><span className="sd-fin__note">{FINANCE.due}</span>{r.due}</span>
      <button type="button" className="sd-btn sd-btn--secondary sd-fin-b" aria-label={FINANCE.openRecord(r.id)} onClick={() => onOpen?.(r)}>{FINANCE.open}</button>
    </div>
  );
}

/**
 * A record waiting on another role: what, the role it waits on, when it is due.
 * @board FnQueue
 */
export function WaitRow({ record }: { record: InboxRecord }) {
  return (
    <div className="sd-wrow">
      <span><b>{record.title}</b> · {record.kind} · {record.status}{record.mark && <> <span className="sd-fin-chip sd-fin-chip--rust">{record.mark}</span></>}</span>
      <span className="sd-wrow__on"><span className="sd-fin__note">{FINANCE.waitingOn} </span>{record.holder}</span>
      <span className="sd-wrow__due">{record.due}</span>
    </div>
  );
}

/**
 * Something the system of record shows happened today, with where it shows.
 * @board FnQueue
 */
export function ConfirmedRow({ what, where }: { what: string; where: string }) {
  return <div className="sd-okrow"><span>{what}</span><b>✓ {where}</b></div>;
}

/**
 * Nothing needs you: a small drawing of an empty tray with a tick, what was checked and when, and that no work is
 * made up to fill the space.
 * @board FnQueue
 */
export function NothingNeedsYou({ head, children, className }: { head: string; children: ReactNode; className?: string }) {
  return (
    <div className={cx('sd-nothing', className)}>
      <svg className="sd-nothing__pic" width="72" height="56" viewBox="0 0 72 56" fill="none" aria-hidden="true" focusable="false">
        <path d="M6 30h18l4 8h16l4-8h18v20H6z" className="sd-nothing__tray" />
        <path d="M6 30 16 10h40l10 20" className="sd-nothing__line" />
        <path d="M27 21l6 6 12-12" className="sd-nothing__tick" />
      </svg>
      <span className="sd-nothing__words"><b>{head}</b><span>{children}</span></span>
    </div>
  );
}
