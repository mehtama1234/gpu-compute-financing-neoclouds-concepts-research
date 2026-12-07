import { useState } from 'react';
import type { ReactNode } from 'react';
import { FINANCE } from '../content/finance-words';
import { cx, useFinId } from './glyphs';
import './finance.css';

export interface ScopeFact {
  label: string;
  value: ReactNode;
}

export interface ScopeApprovalProps {
  /** "You're approving exactly this". */
  title?: string;
  /** Which version the brief was prepared on, and when. */
  asOf: string;
  /** Amount first, then entity, scope, case and policy: what the decision binds to. */
  facts: ScopeFact[];
  /** The approve button's words, which name the amount ("Approve 45,000.00 SC"). */
  approveLabel: string;
  /** Why approving is off (changed evidence, or you prepared it); an empty string turns it off with no line under it. Leave out when it is on. */
  approveOff?: string;
  onApprove?: () => void;
  /** The ask button: its words and the small words after them ("keeps it waiting"). */
  askLabel: string;
  askSmall: string;
  /** Make the ask the main action (when approving is off because the evidence changed). */
  askFirst?: boolean;
  onAsk?: () => void;
  /** Turn decline off (when you prepared it). */
  declineOff?: boolean;
  /** Called with the reason once it has a few words. */
  onDecline?: (reason: string) => void;
  declinePlaceholder?: string;
  /** After a choice: what happened, and its next action. Replaces the buttons. */
  done?: { head: string; line: string; actions?: ReactNode };
  /** What approving and declining will do, in words. */
  ifApprove: string;
  ifDecline: string;
  boundary?: string;
  className?: string;
}

/**
 * The scope beside the action: the exact amount, entity, scope and version an approval binds to, then buttons that
 * say what they do, then what approving and declining will do. Decline needs a reason of a few words. Approving off
 * says why, in words under the button.
 * @board FnApprove
 */
export function ScopeApproval({
  title = FINANCE.approvingExactly, asOf, facts, approveLabel, approveOff, onApprove, askLabel, askSmall, askFirst = false, onAsk, declineOff = false,
  onDecline, declinePlaceholder, done, ifApprove, ifDecline, boundary = FINANCE.serverControlled, className,
}: ScopeApprovalProps) {
  const id = useFinId();
  const [reasoning, setReasoning] = useState(false);
  const [why, setWhy] = useState('');
  const [tried, setTried] = useState(false);
  const whyOk = why.trim().split(/\s+/).filter(Boolean).length >= 3;
  const bad = tried && !whyOk;
  return (
    <section className={cx('sd-fin-card', 'sd-fapprove', className)} aria-labelledby={`${id}-h`}>
      <div className="sd-fapprove__top"><h3 className="sd-fapprove__h" id={`${id}-h`}>{title}</h3><span className="sd-fin__note">{asOf}</span></div>
      <dl className="sd-fapprove__facts">
        {facts.map((f) => <div key={f.label}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}
      </dl>
      {!done && (
        <div className="sd-fapprove__acts">
          <button type="button" className={cx('sd-btn', 'sd-fin-b', 'sd-fin-b--w', approveOff === undefined ? 'sd-btn--primary' : 'sd-btn--secondary')} aria-disabled={approveOff !== undefined ? 'true' : 'false'} aria-describedby={approveOff ? `${id}-off` : undefined} onClick={() => { if (approveOff === undefined) onApprove?.(); }}>{approveLabel}</button>
          {approveOff && <p className="sd-fin__note sd-fin__note--ink" id={`${id}-off`}>{approveOff}</p>}
          <button type="button" className={cx('sd-btn', 'sd-fin-b', 'sd-fin-b--w', askFirst ? 'sd-btn--primary' : 'sd-btn--secondary')} onClick={() => { setReasoning(false); onAsk?.(); }}>{askLabel} <small>· {askSmall}</small></button>
          <button type="button" className="sd-btn sd-btn--secondary sd-fin-b sd-fin-b--w" aria-disabled={declineOff ? 'true' : 'false'} aria-expanded={reasoning} onClick={() => { if (!declineOff) setReasoning(true); }}>{FINANCE.decline} <small>· {FINANCE.reasonRequired}</small></button>
          {reasoning && (
            <div className="sd-fapprove__why">
              <label className="sd-fin__note sd-fin__note--ink" htmlFor={`${id}-why`}>{FINANCE.declineWhy}</label>
              <textarea id={`${id}-why`} className={cx('sd-fin-field', bad && 'is-error')} rows={2} value={why} placeholder={declinePlaceholder} aria-invalid={bad || undefined} aria-describedby={bad ? `${id}-e` : undefined} onChange={(e) => setWhy(e.target.value)} />
              {bad && <p className="sd-fin__err" id={`${id}-e`}>{FINANCE.declineWhyError}</p>}
              <button type="button" className="sd-btn sd-btn--primary sd-fin-b sd-fin-b--w" onClick={() => { if (!whyOk) { setTried(true); return; } setReasoning(false); onDecline?.(why.trim()); }}>{FINANCE.declineWithReason}</button>
            </div>
          )}
        </div>
      )}
      {done && (
        <div className="sd-fapprove__done" role="status">
          <b>{done.head}</b>
          <span>{done.line}</span>
          {done.actions && <div className="sd-fin__acts">{done.actions}</div>}
        </div>
      )}
      {!reasoning && (
      <div className="sd-fapprove__cq">
        <div><p className="sd-fin__lab sd-fin__lab--ink">{FINANCE.ifApprove}</p><p>{ifApprove}</p></div>
        <div><p className="sd-fin__lab sd-fin__lab--ink">{FINANCE.ifDecline}</p><p>{ifDecline}</p></div>
      </div>
      )}
      <p className="sd-fin__note">{boundary}</p>
    </section>
  );
}
