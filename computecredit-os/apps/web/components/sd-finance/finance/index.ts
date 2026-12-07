/*
 * The finance platform, published as `@mehtama1234/signal-desk-ui/finance`: the decision brief with its scope beside
 * the action, claim words for evidence, changed-evidence interrupts, receipts that tell sent from done, and pictures
 * drawn to scale. It has its own entry so pages that do not handle money do not load it.
 */
export { FINANCE, CLAIM_WORDS, CLAIM_ORDER, RECORD_STATES } from '../content/finance-words';
export type { ClaimStatus, RecordState } from '../content/finance-words';
export { ClaimMark, ClaimKey, CheckList, RoleStrip, SplitBar, LimitBar, ChangedEvidence, ReceiptTrail, PressedChoices } from './parts';
export type {
  ClaimMarkProps, ClaimKeyProps, CheckLine, CheckListProps, RoleStep, SplitPart, SplitBarProps, LimitBarProps, ChangedRow, ChangedEvidenceProps,
  ReceiptState, ReceiptStep, ReceiptTrailProps, PressedChoicesProps,
} from './parts';
export { ScopeApproval } from './Approve';
export type { ScopeFact, ScopeApprovalProps } from './Approve';
export { SourceTiles, ListAnswerKey, DueWeek, InboxGroup, InboxRow, WaitRow, ConfirmedRow, NothingNeedsYou } from './Queue';
export type { ListAnswer, InboxSource, SourceTilesProps, DueDay, InboxRecord } from './Queue';
export { KindMark } from './glyphs';
export type { KindGlyph } from './glyphs';
export { StepRail, StateBanner, StateAllows, VersionStrip, AssistantFinding, CommandList, RecordGap, RecordLoading } from './Case';
export type { RailStep, StateBannerProps, StateAllowRow, VersionMark, AssistantFindingProps, RecordCommand } from './Case';
export { CloseFlow, MatchTable, FigureRow, CauseBar, AreaControls, SignOffLadder, EvidencePacket, AREA_CONTROL_WORDS } from './Close';
export type { FlowStage, MatchDoc, MatchRow, Figure, Cause, AreaControl, CloseArea, LadderStep, EvidencePacketProps } from './Close';
export { RuleSheet, NeverList, SourceDisagreement, ExampleRuns, ReleaseDiff, ReleaseGates, AgentGoal, AgentLoad, AgentSteer } from './Studio';
export type { SheetRow, NeverItem, ExampleRun, ReleaseDiffRow, ReleaseGate, AgentGoalProps, AgentWeek, AgentSteerProps } from './Studio';
