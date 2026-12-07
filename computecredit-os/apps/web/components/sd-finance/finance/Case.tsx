import type { ReactNode } from 'react';
import { ScrollFrame } from '../components/ScrollFrame';
import { KindMark, cx } from './glyphs';
import './finance.css';

/* ---------- Where the case stands ---------- */

export interface RailStep {
  /** "Done", "Now", "Next", "Then". */
  when: string;
  what: string;
  state?: 'done' | 'now';
}

/**
 * Where a case stands, left to right: done, now, next, then. The current step is shaded with a rust edge and
 * carries aria-current.
 * @board FnCase
 */
export function StepRail({ steps, label, className }: { steps: RailStep[]; label: string; className?: string }) {
  return (
    <ol className={cx('sd-strip', className)} aria-label={label}>
      {steps.map((s) => (
        <li key={s.what} className={cx('sd-strip__s', s.state === 'now' && 'is-now')} aria-current={s.state === 'now' ? 'step' : undefined}>
          <span className="sd-strip__l">{s.when}</span><b>{s.what}</b>
        </li>
      ))}
    </ol>
  );
}

/* ---------- The state of a record ---------- */

export interface StateBannerProps {
  /** The state's name and what it allows ("Newer version", "Commands blocked pending a fresh authoritative read."). */
  label: string;
  meaning: string;
  head: string;
  line: string;
  /** calm for a working or business state, hold for a newer version, ink for access removed. */
  tone?: 'calm' | 'hold' | 'ink';
  action?: { label: string; onClick: () => void };
  className?: string;
}

/**
 * What state the record is in, what that state allows, and the one thing to do about it. A newer version and access
 * removed are alerts; the others are status.
 * @board FnCase
 */
export function StateBanner({ label, meaning, head, line, tone = 'calm', action, className }: StateBannerProps) {
  return (
    <div className={cx('sd-sbanner', `sd-sbanner--${tone}`, className)} role={tone === 'calm' ? 'status' : 'alert'}>
      <div className="sd-sbanner__top">
        <span className="sd-sbanner__words"><span className="sd-sbanner__label">{label} · {meaning}</span><b>{head}</b></span>
        {action && <button type="button" className="sd-btn sd-btn--primary sd-fin-b" onClick={action.onClick}>{action.label}</button>}
      </div>
      <p className="sd-sbanner__line">{line}</p>
    </div>
  );
}

export interface StateAllowRow {
  label: string;
  record: string;
  finding: string;
  commands: string;
  means: string;
  current?: boolean;
}

const NONE = /^(None|Off|Cleared|Not yet)/;

/**
 * What each state allows, as a table: the record, the finding and the commands, with the picked state shaded. A
 * none, off or cleared cell is muted, and says so in words.
 * @board FnCase
 */
export function StateAllows({ rows, title, note, className }: { rows: StateAllowRow[]; title: string; note?: string; className?: string }) {
  return (
    <section className={cx('sd-allows', className)} aria-label={title}>
      <div className="sd-fin__head"><h3 className="sd-fin__h">{title}</h3>{note && <span className="sd-fin__note sd-fin__push">{note}</span>}</div>
      <div className="sd-allows__scroll">
        <table className="sd-ft">
          <thead><tr><th scope="col">State</th><th scope="col">Record</th><th scope="col">Finding</th><th scope="col">Commands</th><th scope="col" className="sd-allows__means">Means</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label} className={cx(r.current && 'is-hl')} aria-current={r.current ? 'true' : undefined}>
                <th scope="row">{r.label}</th>
                {[r.record, r.finding, r.commands].map((c, i) => <td key={i} className={cx(NONE.test(c) && 'is-mute')}>{c}</td>)}
                <td className="sd-allows__means is-mute">{r.means}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/* ---------- Versions ---------- */

export interface VersionMark {
  n: string;
  what: string;
  state?: 'current' | 'new';
}

/**
 * Every version of a record on one line: past versions filled, the one you read in rust, a newer one not yet read
 * as a dashed ring.
 * @board FnCase
 */
export function VersionStrip({ versions, title, note, className }: { versions: VersionMark[]; title: string; note?: string; className?: string }) {
  return (
    <section className={cx('sd-vers', className)} aria-label={title}>
      <div className="sd-fin__head"><h3 className="sd-fin__h">{title}</h3>{note && <span className="sd-fin__note sd-fin__push">{note}</span>}</div>
      <ScrollFrame label={`${title}, scrolls sideways`} className="sd-frame--flat">
        <svg className="sd-fsplit" width={versions.length * 150} height="74" viewBox={`0 0 ${versions.length * 150} 74`} role="img" aria-label={versions.map((v) => `${v.n}: ${v.what}${v.state === 'current' ? ' (the version you read)' : v.state === 'new' ? ' (newer, not read)' : ''}`).join('; ')}>
          <line x1="75" x2={versions.length * 150 - 75} y1="9" y2="9" className="sd-fin__track" />
          {versions.map((v, i) => {
            const [a, b] = v.what.split(' · ');
            return (
              <g key={v.n}>
                <circle cx={i * 150 + 75} cy="9" r="7" className={v.state === 'current' ? 'sd-fin__cur' : v.state === 'new' ? 'sd-fcause__part' : 'sd-agents__a'} />
                <text x={i * 150 + 75} y="34" textAnchor="middle" className="sd-fcause__txt">{v.n}</text>
                <text x={i * 150 + 75} y="52" textAnchor="middle" className="sd-fsplit__tick">{a}</text>
                {b && <text x={i * 150 + 75} y="68" textAnchor="middle" className="sd-fsplit__tick">{b}</text>}
              </g>
            );
          })}
        </svg>
      </ScrollFrame>
    </section>
  );
}

/* ---------- The assistant, commands and gaps ---------- */

export interface AssistantFindingProps {
  title: string;
  /** The status tag (Our reading: it is the assistant's interpretation). */
  tag?: ReactNode;
  finding: string;
  nextCheck?: string;
  /** Interventions a person can ask for ("Correct finding", "Request takeover"). */
  actions?: Array<{ label: string; onClick: () => void }>;
  /** What the assistant may not do. */
  boundary: string;
  className?: string;
}

/**
 * The assistant's finding and next check, tagged as a reading, with the interventions a person can ask for and
 * what the assistant may not do.
 * @board FnCase
 */
export function AssistantFinding({ title, tag, finding, nextCheck, actions = [], boundary, className }: AssistantFindingProps) {
  return (
    <section className={cx('sd-fin-card', 'sd-asst', className)} aria-label={title}>
      <div className="sd-asst__top"><span className="sd-asst__disc"><KindMark kind="agent" size={16} /></span><b>{title}</b>{tag && <span className="sd-fin__push">{tag}</span>}</div>
      <p className="sd-asst__finding">{finding}</p>
      {nextCheck && <p className="sd-fin__words"><b className="sd-asst__nc">Next check:</b> {nextCheck}</p>}
      {actions.length > 0 && <div className="sd-fin__acts">{actions.map((a) => <button key={a.label} type="button" className="sd-btn sd-btn--secondary sd-fin-b" onClick={a.onClick}>{a.label}</button>)}</div>}
      <p className="sd-fin__note">{boundary}</p>
    </section>
  );
}

export interface RecordCommand {
  label: string;
  /** Why it is off; leave out when it can run. */
  off?: string;
  primary?: boolean;
  onRun?: () => void;
}

/**
 * The record's own commands on the version shown. A command that cannot run is aria-disabled and says why under it;
 * with none at all, one line says why.
 * @board FnCase
 */
export function CommandList({ title, commands, empty, note, className }: { title: string; commands: RecordCommand[]; empty?: string; note?: string; className?: string }) {
  return (
    <section className={cx('sd-fin-card', 'sd-cmds', className)} aria-label={title}>
      <b className="sd-cmds__h">{title}</b>
      {commands.map((c) => (
        <div className="sd-cmds__c" key={c.label}>
          <button type="button" className={cx('sd-btn', 'sd-fin-b', 'sd-fin-b--w', c.primary && !c.off ? 'sd-btn--primary' : 'sd-btn--secondary')} aria-disabled={c.off ? 'true' : 'false'} onClick={() => { if (!c.off) c.onRun?.(); }}>{c.label}</button>
          {c.off && <span className="sd-cmds__why">{c.off}</span>}
        </div>
      ))}
      {commands.length === 0 && empty && <p className="sd-fin__words">{empty}</p>}
      {note && <p className="sd-fin__note">{note}</p>}
    </section>
  );
}

/**
 * A record that cannot be shown: hidden after access was removed, or no record at all. Says which, in words, and
 * never draws a likely value in its place.
 * @board FnCase
 */
export function RecordGap({ kind, head, children, className }: { kind: 'hidden' | 'none'; head?: string; children: ReactNode; className?: string }) {
  return (
    <div className={cx('sd-fgap', `sd-fgap--${kind}`, className)}>
      {kind === 'hidden' ? (
        <svg className="sd-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" focusable="false"><path d="M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3" /></svg>
      ) : (
        <svg className="sd-nothing__pic" width="72" height="56" viewBox="0 0 72 56" fill="none" aria-hidden="true" focusable="false">
          <path d="M6 30h18l4 8h16l4-8h18v20H6z" className="sd-nothing__tray" /><path d="M6 30 16 10h40l10 20" className="sd-nothing__line" /><path d="M30 20l12 12M42 20 30 32" className="sd-nothing__tick" />
        </svg>
      )}
      <span className="sd-fgap__words">{head && <b>{head}</b>}<span>{children}</span></span>
    </div>
  );
}

/**
 * While reading: the kit's static skeleton shapes (sd-skel) where the record will be, aria-busy, and no conclusions or commands.
 * @board FnCase
 */
export function RecordLoading({ label, className }: { label: string; className?: string }) {
  return (
    <div className={cx('sd-skel', className)} aria-busy="true">
      <span className="sd-vh" role="status">{label}</span>
      {[[62, 88], [48, 94], [70, 80], [55, 90]].map(([a, b], i) => (
        <div className="sd-skel__card" aria-hidden="true" key={i}>
          <svg className="sd-skel__lines" width="100%" height="35" focusable="false"><rect className="sd-skel__bit" x="0" y="0" width={`${a}%`} height="13" rx="4" /><rect className="sd-skel__bit" x="0" y="19" width={`${b}%`} height="16" rx="4" /></svg>
        </div>
      ))}
    </div>
  );
}

