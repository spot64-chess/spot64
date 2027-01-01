/**
 * The client's names for the server's transport types. Each one is an alias of a type generated from the
 * server's schema (`schema.gen.ts`, regenerated with `pnpm run gen:api`), so it cannot drift from the server.
 * Only types the server doesn't describe are written here by hand.
 */
import type { components, paths } from './schema.gen';

type Schemas = components['schemas'];

/** A presentation command the server sends (SPEC.md section 5): one variant per `command`, with its own fields. */
export type BoardCommand = Schemas['PositionInsight']['visualizations'][number];

/** A mark the client builds itself: square highlights or piece rings on several squares at once, which may pulse. */
export type ClientMark = Omit<Schemas['HighlightRegionCommand'], 'command'> & {
  command: 'highlight_square' | 'highlight_piece';
  /** The mark pulses briefly when it appears, unless reduced motion is on. */
  pulse?: boolean;
};

/** A mark the board draws: a server command or one of the client's own. */
export type Visualization = BoardCommand | ClientMark |
  (Extract<BoardCommand, { command: 'draw_arrow' }> & { intent: 'played' | 'better' });

export type PositionInsightRequest = Schemas['PositionInsightRequest'];

/** A variant's UCI name (`spot64.chess.variants.VariantName`); `chess` is standard. */
export type VariantName = Schemas['VariantPositionRead']['variant'];

/** POST /v1/variants/position: the position after `moves` under the variant's rules. */
export type VariantPositionRequest = Schemas['VariantPositionRequest'];

export type VariantPositionRead = Schemas['VariantPositionRead'];

export type PositionAnalysisRequest = Schemas['PositionAnalysisRequest'];

export type PositionAnalysisMove = Schemas['PositionAnalysisMove'];

export type PositionAnalysisLine = Schemas['PositionAnalysisLine'];

export type PositionAnalysisRead = Schemas['PositionAnalysisRead'];

/** Analysis Board line explanation request; budgets may only narrow the analysis limits. */
export type PositionExplanationRequest = Schemas['AnalysisExplanationRequest'];

export type PositionExplanationLine = Schemas['AnalysisExplanationLine'];

export type SentenceEvidence = Schemas['SentenceEvidence'];

/** One grounded claim; `moves` is the UCI prefix of the linked line that it cites. */
export type PositionExplanationClaim = Schemas['AnalysisExplanationClaim'];

export type PositionExplanationRead = Schemas['AnalysisExplanationRead'];

export type PositionInsight = Schemas['PositionInsight'];

/** The server's three-step hint union, shared with position hints. */
export type InsightStep = Schemas['NudgeInsight'] | Schemas['IdeaInsight'] | Schemas['PositionInsight'];


export type PlayerOnboardingRead = Schemas['OnboardingRead'];


export type BotResultsSample = Schemas['ResultsWindow'];

export type StrengthRead = Schemas['StrengthRead'];

export type PuzzleDailyRead = Schemas['PuzzleDailyRead'];

export type PuzzleMode = Schemas['PuzzleRunRead']['mode'];
export type PuzzleStreakRead = Schemas['PuzzleStreakRead'];
export type PuzzleModesRead = Schemas['PuzzleModesRead'];
export type PuzzleLibraryRead = Schemas['PuzzleLibraryRead'];
export type PuzzleRunCreate = Schemas['PuzzleStartCreate'];
export type PuzzleMistakesRead = Schemas['PuzzleMistakesRead'];
export type PuzzleMistakeStartRead = Schemas['PuzzleMistakeStartRead'];

export type PuzzleRunRead = Schemas['PuzzleRunRead'];

export type PuzzleReviewRead = Schemas['PuzzleReviewRead'];

export type PuzzleMoveExplanationRead = Schemas['PuzzleMoveExplanationRead'];

export type ProgressResetRead = Schemas['ProgressResetRead'];

export type GameDeletionRead = Schemas['GameDeleteRead'];

export type PuzzleStartRead = Schemas['PuzzleStartRead'];
export type PuzzleOpeningRead = Schemas['PuzzleOpeningRead'];
export type PuzzlePreviewRead = Schemas['PuzzlePreviewRead'];

export type Hint = Schemas['Hint'];

export type AcceptedMove = Schemas['AcceptedMove'];

export type Interaction = Schemas['Interaction'];

export type Diagnosis = Schemas['Diagnosis'];

export type Source = Schemas['Source'];

export type Objective = Schemas['Objective'];

export type Explanation = Schemas['Explanation'];

export type Verification = Schemas['Verification'];

export type MasteryImpact = Schemas['MasteryImpact'];

export type LessonSpec = Schemas['LessonSpec'];

export type TrainingMode = NonNullable<NonNullable<paths['/v1/learning/session']['get']['parameters']['query']>['mode']>;

export type SafeOrBlunderChoice = Schemas['SafeOrBlunderChoice'];

/** Where a game lesson comes from: the owned game, the ply of the move and what was played. */
export type LessonContext = Schemas['LessonContext'];

export type LessonExplanationRead = Pick<Schemas['CriticalInterruptionRead'], 'explanation_outcome' | 'explanation_sentences'>;

export type TrainingSessionRead = Schemas['TrainingSessionRead'];

export type GameLearningSessionRead = Schemas['GameLearningSessionRead'];

export type ReviewBand = NonNullable<Schemas['ReviewMoveRead']['band']>;

export type ReviewBranchRead = Schemas['ReviewBranchRead'];

export type ReviewComparisonRead = Schemas['ReviewComparisonRead'];
export type CoachTone = NonNullable<Schemas['ReviewExplanationRequest']['tone']>;

export type GameMoveReviewRead = Schemas['ReviewMoveRead'];

export type AccuracyFigure = Schemas['AccuracyFigure'];

export type ProfileInsightsRead = Schemas['ProfileInsightsRead'];

export type GameReviewRead = Schemas['GameReviewRead'];

export type ReviewExactRead = Schemas['ReviewExactRead'];

export type LessonAttemptCreate = Schemas['LessonAttemptCreate'];

export type LessonAttemptRead = Schemas['LessonAttemptRead'];

export type GameCreate = Schemas['GameCreate'];

export type OnlineGameSource = Schemas['OnlineImportCreate']['source'];

export type OnlineGameImportRequest = Schemas['OnlineImportCreate'];

export type OnlineGameImportResponse = Schemas['OnlineImportRead'];

export type GameRead = Schemas['GameRead'];

export type PlayerGameRead = Schemas['PlayerGameRead'];

export type PlayerGamesPage = Schemas['PaginatedResponse_PlayerGameRead_'];

export type AnalysisJobRead = Schemas['AnalysisJobRead'];
export type AnalysisProgress = Schemas['AnalysisProgress'];

export type PlayerCreate = Schemas['PlayerCreate'];

/** A created player, without the access token the client stores separately. */
export type PlayerRead = Omit<Schemas['PlayerCreateResponse'], 'access_token'>;

export type BotRead = Schemas['BotRead'];

export type TimeControl = Schemas['TimeControl'];

export type PlayClockRead = Schemas['PlayClockRead'];

export type PlaySessionCreate = Schemas['PlaySessionCreate'];

export type SparringAttemptRead = Schemas['SparringAttemptRead'];

export type AssistanceMode = Schemas['PlaySessionRead']['assistance_modes'][number];
export type PlayAssistanceMode = Schemas['PlayAssistanceRequest']['mode'];

export type PlayAssistanceRequest = Schemas['PlayAssistanceRequest'];

export type PlayMoveGrade = Schemas['PlayMoveGrade'];

export type PlayAssistanceRead = Schemas['PlayAssistanceRead'];

export type HealthHintRead = Schemas['HealthHintRead'];

export type PlaySessionRead = Schemas['PlaySessionRead'];

export type PlayMoveCreate = Schemas['PlayMoveCreate'];

export type CriticalInterruptionRead = Schemas['CriticalInterruptionRead'];

export type PlayMoveResponse = Schemas['PlayMoveResponse'];

export type GameAnalysisStatusRead = Schemas['GameAnalysisStatusRead'];

export type EngineAnalysisRead = Schemas['EngineAnalysisRead'];

export type PositionRead = Schemas['PositionRead'];

export type FamousGameRead = Schemas['FamousGameRead'];

export type AttemptCreate = Schemas['AttemptCreate'];

export type AttemptRead = Schemas['AttemptRead'];

export type OpeningMissionRead = Schemas['OpeningMissionRead'];

export type OpeningFamilyRead = Schemas['OpeningFamilyRead'];

export type MissionCheckRead = Schemas['MissionCheckRead'];

export type PlayerProfileRead = Schemas['PlayerProfileRead'];

export type DiagnosisPatternRead = Schemas['DiagnosisPatternRead'];

/** One of the player's own moves where a skill's mistake was found. */
export type SkillMoveRead = Schemas['SkillMoveRead'];

export type PatternsReport = Schemas['PatternsReport'];
export type RecentMistakeRead = Schemas['RecentMistakeRead'];

export type HabitDayRead = Schemas['HabitDayRead'];

export type HabitTargetRead = Schemas['HabitTargetRead'];

export type HabitSummaryRead = Schemas['HabitSummaryRead'];

export type EvidenceItemRead = Schemas['EvidenceItemRead'];

export type EvidenceReport = Schemas['EvidenceReport'];

/** A recurring pattern as a coach sees it: no links to the student's own games or evidence. */
export type DiagnosisPatternSummaryRead = Schemas['DiagnosisPatternSummaryRead'];

/** A student's recurring patterns as their coach sees them: no links into the student's games. */
export type PatternsSummaryReport = Schemas['PatternsSummaryReport'];

/** One row of the coach's student list. */
export type CoachStudentSummary = Schemas['CoachStudentSummary'];

export type CoachDashboard = Schemas['CoachDashboard'];

/** One opened student: the summary plus before and after practice and the evidence records. */
export type CoachStudentDetail = Schemas['CoachStudentDetail'];

/** A coach the player shares their progress with. */
export type SharedCoachRead = Schemas['SharedCoachRead'];

export type SharedCoachesRead = Schemas['SharedCoachesRead'];

export type PlayerProgressReport = Schemas['ProgressReport'];

export type WeeklyReport = Schemas['WeeklyReport'];

export type RecurrencePeriod = Schemas['RecurrencePeriod'];

export type PatternRecurrence = Schemas['PatternRecurrence'];

export type PatternRecurrenceReport = Schemas['PatternRecurrenceReport'];
export type PlayerRecurrenceReport = Schemas['PlayerRecurrenceReport'];
export type MistakeRates = Schemas['MistakeRates'];
export type MistakeRate = Schemas['MistakeRate'];
export type MistakeMove = Schemas['MistakeMove'];

export type ConceptResultsReport = Schemas['ConceptResultsReport'];
export type ConceptResult = Schemas['ConceptResult'];
export type ConceptPractice = Schemas['ConceptPractice'];
export type ConceptDiagnosis = Schemas['ConceptDiagnosis'];

export type HealthLevel = Schemas['MeterRead']['level'];
export type HealthTrend = Schemas['MeterRead']['trend'];

export type PositionHealthRequest = Schemas['PositionHealthRequest'];

export type HealthMeterRead = Schemas['MeterRead'];

export type PositionHealthRead = Schemas['PositionHealthRead'];

export type PackRead = Schemas['PackRead'];

export type LessonRead = Schemas['LessonRead'];

/** A course's prose page: the author's text and diagrams. */
export type ProsePageRead = Schemas['ProsePageRead'];

export type PathRead = Schemas['PathRead'];
export type UnitRead = Schemas['UnitRead'];
export type UnitPracticeRead = Schemas['UnitPracticeRead'];
export type CheckpointAttemptRead = Schemas['CheckpointAttemptRead'];
export type CheckpointPositionRead = Schemas['CheckpointPositionRead'];
export type CheckpointAnswerCreate = Schemas['CheckpointAnswerCreate'];
export type CheckpointAnswerRead = Schemas['CheckpointAnswerRead'];
export type UnitOpeningRead = Schemas['UnitOpeningRead'];

export type PackConceptRead = Schemas['ConceptRead'];

export type PackPrerequisiteRead = Schemas['PrerequisiteRead'];

export type PackLicenceRead = Schemas['LicenceRead'];

export type PackCheckRead = Schemas['MoveRead'];

export type ExplanationSettings = Schemas['ExplanationSettingsRead'];

export type LocalExplanationProbe = Schemas['ExplanationProbeRead'];

/** One model's saved lesson explanations: how many it tried and how many it worded. */
export type ModelAcceptance = Schemas['ModelAcceptanceRead'];

export type ExplanationAcceptance = Schemas['ExplanationAcceptanceRead'];

/** Why the built-in wording was used for an explanation a model tried. */
export type ExplanationFallback = Exclude<Schemas['ExplanationOutcome']['kind'], 'accepted' | 'not_attempted'>;

/** Narrator voices: tone of the plain words around the engine facts. */
export type NarratorVoice = NonNullable<Schemas['ExplanationSettingsRead']['voice']>;

export type RepertoireRead = Schemas['RepertoireRead'];

export type RepertoireAttemptInput = Schemas['RepertoireAttemptCreate'];

export type RepertoireAttemptRead = Schemas['RepertoireAttemptRead'];

export type RepertoireDeviationReport = Schemas['RepertoireDeviationReport'];

export type PuzzleImportState = Schemas['ImportJobState'];
export type EndgameTableState = Schemas['TableDownloadState'];

export type PuzzleMoveCreate = Schemas['PuzzleMoveCreate'];

export type PuzzleHintCreate = Schemas['PuzzleHintCreate'];

export type PuzzleExplanationCreate = Schemas['PuzzleExplanationCreate'];

export type ExpectedPuzzleState = Schemas['ExpectedPuzzleState'];

export type GoalEdit = Schemas['GoalEdit'];

export type TargetStart = Schemas['TargetStart'];

export type TargetRefresh = Schemas['TargetRefresh'];

export type PackCheckCreate = Schemas['MoveCheck'];

export type ExplanationSettingsUpdate = Schemas['ExplanationSettingsUpdate'];

export type RepertoireImport = Schemas['RepertoireImport'];

export type PuzzleImportStart = Schemas['StartImport'];

export type ProgressResetCreate = Schemas['ProgressResetCreate'];

export type GameDeleteCreate = Schemas['GameDeleteCreate'];

export type HealthHintRequest = Schemas['HealthHintRequest'];

export type OpponentMoveCreate = Schemas['OpponentMoveCreate'];

export type BotChoice = Schemas['BotChoice'];

export type PlayerProfileUpdate = Schemas['PlayerProfileUpdate'];

export type PlayerCreateResponse = Schemas['PlayerCreateResponse'];

export type BlindTestState = Schemas['BlindTestStateRead'];

export type BlindTestRest = Schemas['BlindRestRead'];

export type BlindTestPart = Schemas['BlindTestRead'];

export type BlindTestResult = Schemas['BlindTestResultRead'];

export type BlindTestComparison = Schemas['BlindComparisonRead'];

export type BlindTestCount = Schemas['BlindCountRead'];

export type BlindTestAnswer = Schemas['BlindAnswerRead'];

export type BlindAnswerCreate = Schemas['BlindAnswerCreate'];
