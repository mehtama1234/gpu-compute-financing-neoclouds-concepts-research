/* The shared words of one area, kept in their own module and re-exported from words.ts, so only the entries that use them carry them (WORDS.md). */

/* ---------- Finance platform: decision brief, exceptions inbox, versioned record, close, studio ---------- */

/**
 * The platform's six claim statuses (evidence-claim.v1), each said in plain words. Two match kit words exactly:
 * OBSERVED is "Not checked" (a value exists; nobody has verified it) and ABSTAINED is "Not recorded" (no value to go
 * on). The rest have their own plain words. A claim is never drawn as a confirmed fact.
 */
export type ClaimStatus = 'VERIFIED' | 'OBSERVED' | 'CONFLICTING' | 'ABSTAINED' | 'UNSUPPORTED' | 'REDACTED';

export const CLAIM_WORDS: Record<ClaimStatus, { mark: string; means: string }> = {
  VERIFIED: { mark: 'Confirmed', means: 'Checked against the source record.' },
  OBSERVED: { mark: 'Not checked', means: 'Seen, not yet checked.' },
  CONFLICTING: { mark: "Don't agree", means: 'Two sources differ.' },
  ABSTAINED: { mark: 'Not recorded', means: 'Nothing to go on; the assistant said so.' },
  UNSUPPORTED: { mark: 'No evidence', means: 'Said, but nothing on file backs it.' },
  REDACTED: { mark: 'Not shown to you', means: "No access; whether it exists isn't shown." },
};

/** The order the claim statuses are listed in a key. */
export const CLAIM_ORDER: ClaimStatus[] = ['VERIFIED', 'OBSERVED', 'CONFLICTING', 'ABSTAINED', 'UNSUPPORTED', 'REDACTED'];

/** The screen states every record view covers (the platform's state contract), with what each one allows. */
export type RecordState = 'normal' | 'domain-exception' | 'missing' | 'stale' | 'restricted' | 'loading' | 'empty' | 'error';

export const RECORD_STATES: Record<RecordState, { label: string; meaning: string }> = {
  normal: { label: 'Working view', meaning: 'The current record; it does not mean it is ready to pay or post.' },
  'domain-exception': { label: 'Business exception', meaning: 'What went wrong in business terms, and the safe next step.' },
  missing: { label: 'Missing evidence', meaning: 'Required evidence unavailable; no consequential request.' },
  stale: { label: 'Newer version', meaning: 'Commands blocked pending a fresh authoritative read.' },
  restricted: { label: 'Access removed', meaning: 'Protected records and unsaved local drafts cleared; no commands.' },
  loading: { label: 'Loading', meaning: 'No conclusions or commands while reading.' },
  empty: { label: 'No matching work', meaning: 'No invented records; adjust selection or go back.' },
  error: { label: 'Source unavailable', meaning: 'The last record seen is not shown as current; retry only the read.' },
};

export const FINANCE = {
  example: 'Example',
  claimKeyTitle: 'Claim words · what each check can say',
  claimKeyNote: 'Words, not colours, carry the meaning. A claim is never drawn as a confirmed fact.',
  drawnToScale: (unit: string) => `Drawn to scale · 1 px = ${unit}`,
  /* the decision brief */
  approvingExactly: "You're approving exactly this",
  ifApprove: 'If you approve',
  ifDecline: 'If you decline',
  decline: 'Decline',
  reasonRequired: 'reason required',
  declineWhy: 'Why decline? The case worker reads this.',
  declineWhyError: 'Write a few words on why. The reason is kept with the decision.',
  declineWithReason: 'Decline with this reason',
  checkRecorded: 'Check it was recorded',
  startAgain: 'Start the example again',
  serverControlled: 'Financial authority, current versions and duplicate safety remain server-controlled.',
  evidenceChanged: 'Evidence changed. The decision brief no longer matches the current evidence version.',
  evidenceChangedNext: 'Refresh and review the changed facts; do not submit the old brief.',
  whatChanged: 'What changed',
  makerIsChecker: "You prepared this brief, so you can't approve it.",
  makerIsCheckerLine: 'The maker is never the checker. A different financial approver decides; you can still read everything here and answer their questions.',
  /* receipts: sent is not done */
  receiptTitle: 'Receipt · sent is not the same as done',
  receiptSteps: { sent: 'Sent', acknowledged: 'Acknowledged', readBack: 'Read back' },
  pendingAck: 'Pending until an authoritative service acknowledges the request.',
  sameRequest: (id: string) => `Request ${id} keeps its identity, so sending again can never pay twice.`,
  /* the exceptions inbox */
  listAnswers: { read: 'Read', notServed: 'Not served yet', failed: "Couldn't read" },
  readCount: (n: number) => `Read · ${n} in exception`,
  retryRead: 'Retry the read',
  needsYou: 'Needs you',
  needsYouNote: 'Your role holds the command for these',
  checkThrough: 'Check if it went through',
  checkThroughNote: 'Looks up the original request first. You can send again only if the ERP shows it never happened.',
  notConfirmed: 'Not confirmed',
  waitingOnOthers: 'Waiting on others',
  nothingToDo: '· nothing for you to do',
  waitingOn: 'Waiting on',
  confirmedToday: 'Confirmed today',
  orderedBy: "Ordered by due date, then age. There's no urgency score yet.",
  noMadeUpWork: "We don't make up work to fill the space.",
  open: 'Open ›',
  openRecord: (id: string) => `Open ${id}`,
  step: 'Step',
  due: 'Due',
} as const;
