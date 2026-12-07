import type { ReactNode } from 'react';
import { FinGlyph, KindMark, cx } from './glyphs';
import './finance.css';
import { ScrollFrame } from '../components/ScrollFrame';

/* ---------- Rules in business words ---------- */

export interface SheetRow { k: string; v: string }

/**
 * A short sheet of labelled lines: a rule's condition, behavior, owner, evidence and forbidden shortcut, or an
 * agent goal's task, first step and stop condition.
 * @board FnStudio
 */
export function RuleSheet({ rows, label, compact = false, className }: { rows: SheetRow[]; label: string; compact?: boolean; className?: string }) {
  return (
    <dl className={cx('sd-fnsheet', compact && 'sd-fnsheet--compact', className)} aria-label={label}>
      {rows.map((r) => <div key={r.k}><dt>{r.k}</dt><dd>{r.v}</dd></div>)}
    </dl>
  );
}

export interface NeverItem { what: string; instead: string }

/**
 * What must never happen, each with what to do instead, in a hold-edged box.
 * @board FnStudio
 */
export function NeverList({ items, note, className }: { items: NeverItem[]; note?: string; className?: string }) {
  return (
    <div className={cx('sd-never', className)}>
      <ul className="sd-never__list">
        {items.map((n) => (
          <li key={n.what}><span className="sd-never__what"><FinGlyph name="close" size={14} strokeWidth={2.4} /><b>{n.what}</b></span><span className="sd-never__instead">Instead: {n.instead}</span></li>
        ))}
      </ul>
      {note && <p className="sd-fin__note">{note}</p>}
    </div>
  );
}

/**
 * Two sources that describe the same step differently, side by side, with neither treated as policy.
 * @board FnStudio
 */
export function SourceDisagreement({ topic, a, b, className }: { topic: string; a: { label: string; text: string }; b: { label: string; text: string }; className?: string }) {
  return (
    <div className={cx('sd-disagree', className)}>
      <b>{topic}</b>
      <span><span className="sd-fin__note">{a.label}</span>{a.text}</span>
      <span><span className="sd-fin__note">{b.label}</span>{b.text}</span>
    </div>
  );
}

/* ---------- Example cases and release ---------- */

export interface ExampleRun { name: string; input: string; expected: string; observed: string; ok: boolean }

/**
 * Example cases with their input, the expected result and what was observed. A miss sits on a hold wash with a
 * cross and says what happened.
 * @board FnStudio
 */
export function ExampleRuns({ runs, caption, className }: { runs: ExampleRun[]; caption: string; className?: string }) {
  return (
    <ScrollFrame label={`${caption}, scrolls sideways`} className="sd-frame--flat">
      <table className={cx('sd-ft', className)}>
        <caption className="sd-vh">{caption}</caption>
        <thead><tr><th scope="col">Example</th><th scope="col">Input</th><th scope="col">Expected</th><th scope="col">Observed</th></tr></thead>
        <tbody>
          {runs.map((e) => (
            <tr key={e.name} className={cx(!e.ok && 'is-bad')}>
              <th scope="row">{e.name}</th><td className="is-mute">{e.input}</td><td>{e.expected}</td>
              <td><span className={cx('sd-fruns__res', !e.ok && 'is-no')}><FinGlyph name={e.ok ? 'check' : 'close'} size={14} strokeWidth={2.4} />{e.observed}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollFrame>
  );
}

export interface ReleaseDiffRow { situation: string; before: string; after: string; changed?: boolean }

/**
 * What changes for people if a draft is released: each situation, the live behavior and the draft's, with changed
 * cells shaded.
 * @board FnStudio
 */
export function ReleaseDiff({ rows, beforeLabel, afterLabel, caption, className }: { rows: ReleaseDiffRow[]; beforeLabel: string; afterLabel: string; caption: string; className?: string }) {
  return (
    <table className={cx('sd-ft', className)}>
      <caption className="sd-vh">{caption}</caption>
      <thead><tr><th scope="col">Situation</th><th scope="col">{beforeLabel}</th><th scope="col">{afterLabel}</th></tr></thead>
      <tbody>{rows.map((r) => <tr key={r.situation}><th scope="row">{r.situation}</th><td>{r.before}</td><td className={cx(r.changed && 'is-hl')}>{r.after}</td></tr>)}</tbody>
    </table>
  );
}

export interface ReleaseGate { check: string; state: string; result: 'pass' | 'open' | 'fail' }

/**
 * The checks a release must clear, each with its state in words and a mark: a tick passes, a ring is proposed, a
 * cross blocks.
 * @board FnStudio
 */
export function ReleaseGates({ gates, label, className }: { gates: ReleaseGate[]; label: string; className?: string }) {
  return (
    <ul className={cx('sd-gates', className)} aria-label={label}>
      {gates.map((g) => (
        <li key={g.check} className={`is-${g.result}`}><FinGlyph name={g.result === 'pass' ? 'check' : g.result === 'open' ? 'notChecked' : 'close'} size={16} strokeWidth={2.4} /><b>{g.check}</b><span>{g.state}</span></li>
      ))}
    </ul>
  );
}

/* ---------- Agents ---------- */

export interface AgentGoalProps {
  title: string;
  status: string;
  rows: SheetRow[];
  actions: ReactNode;
  note: string;
  className?: string;
}

/**
 * An agent goal: its task, one bounded first step, when it is done, when it stops and what it never does, with
 * start and cancel.
 * @board FnStudio
 */
export function AgentGoal({ title, status, rows, actions, note, className }: AgentGoalProps) {
  return (
    <section className={cx('sd-fin-card', 'sd-goal', className)} aria-label={title}>
      <div className="sd-asst__top"><span className="sd-asst__disc"><KindMark kind="goal" size={16} /></span><b>{title}</b><span className="sd-fin-chip sd-fin__push">{status}</span></div>
      <RuleSheet compact label={title} rows={rows} />
      <div className="sd-fin__acts">{actions}</div>
      <p className="sd-fin__note">{note}</p>
    </section>
  );
}

export interface AgentWeek { name: string; job: string; status: string; cases: number; accepted: number; turnedDown: number; askedFirst: number }

/**
 * Agents over a week, each a stacked bar to scale: accepted, turned down, stopped to ask. Each bar is an image with
 * all four counts in its name.
 * @board FnStudio
 */
export function AgentLoad({ agents, per, title, scaleNote, keys, note, className }: { agents: AgentWeek[]; per: number; title: string; scaleNote: string; keys: [string, string, string]; note: string; className?: string }) {
  return (
    <section className={cx('sd-fin-card', 'sd-agents', className)} aria-label={title}>
      <div className="sd-fin__head"><b className="sd-cmds__h">{title}</b><span className="sd-fin__note sd-fin__push">{scaleNote}</span></div>
      <ul className="sd-agents__list">
        {agents.map((a) => {
          const wa = Math.round(a.accepted / per); const wd = Math.max(1, Math.round(a.turnedDown / per)); const ws = Math.max(2, Math.round(a.askedFirst / per));
          return (
            <li key={a.name}>
              <span className="sd-agents__who"><span className="sd-agents__top"><b>{a.name}</b><span className={cx('sd-fin-chip', a.status === 'Paused' && 'sd-fin-chip--rust')}>{a.status}</span></span><span className="sd-agents__job">{a.job}</span></span>
              <span className="sd-agents__pic">
                <svg width={wa + wd + ws} height={12} viewBox={`0 0 ${wa + wd + ws} 12`} role="img" aria-label={`${a.name}: ${a.cases} cases, ${a.accepted} accepted, ${a.turnedDown} turned down, ${a.askedFirst} stopped to ask.`}>
                  <rect x="0" y="0" width={wa} height="12" className="sd-agents__a" /><rect x={wa} y="0" width={wd} height="12" className="sd-agents__d" /><rect x={wa + wd + 0.65} y="0.65" width={ws - 1.3} height="10.7" className="sd-agents__s" />
                </svg>
                <span className="sd-fin__note">{a.accepted} of {a.cases} accepted</span>
              </span>
            </li>
          );
        })}
      </ul>
      <p className="sd-agents__key sd-fin__note"><span><span className="sd-agents__k sd-agents__k--a" />{keys[0]}</span><span><span className="sd-agents__k sd-agents__k--d" />{keys[1]}</span><span><span className="sd-agents__k sd-agents__k--s" />{keys[2]}</span></p>
      <p className="sd-fin__note">{note}</p>
    </section>
  );
}

export interface AgentSteerProps {
  head: string;
  by: string;
  story: string;
  value: string;
  options: Array<{ value: string; label: string }>;
  onChange: (v: string) => void;
  line: string;
  /** What no agent can do, in one sentence. */
  limits: string;
  className?: string;
}

/**
 * A paused agent on espresso: what happened, the choices (keep paused, go back, resume) as pressed buttons, what the
 * picked one does, and what no agent can do.
 * @board FnStudio
 */
export function AgentSteer({ head, by, story, value, options, onChange, line, limits, className }: AgentSteerProps) {
  return (
    <section className={cx('sd-steer', className)} aria-label={head}>
      <p className="sd-steer__top"><b>{head}</b><span>{by}</span></p>
      <p className="sd-steer__story">{story}</p>
      <div className="sd-steer__acts" role="group" aria-label="What to do with the invoice checker">
        {options.map((o) => <button key={o.value} type="button" className="sd-steer__b" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>{o.label}</button>)}
      </div>
      <p className="sd-steer__line">{line}</p>
      <p className="sd-steer__limits"><b>What no agent can do:</b> {limits}</p>
    </section>
  );
}
