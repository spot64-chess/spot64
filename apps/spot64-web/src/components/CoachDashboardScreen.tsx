import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiClient, ApiRequestError, getOrCreatePlayerId } from '../api/client';
import type { CoachDashboard, CoachStudentDetail, CoachStudentSummary, EvidenceItemRead } from '../api/types';
import { codeLabel, playerDisplayName } from '../labels';
import { AppLink } from './AppLink';
import { CoachSharingSettings } from './CoachSharingSettings';
import './SettingsScreen.css';
import { PatternCard } from './PatternCard';
import { RecurrenceReportBody } from './PatternRecurrencePanel';
import { Button, LoadingLine, Panel } from './Primitives';
import { mistakeName, ProvisionalRule } from './provisional';
import { CountingRules, MistakeCounts, OtherSkills } from './MistakeCounts';
import { seenIn, tooFewGames } from './recentMistakes';
import { StrengthSummary } from './StrengthSummary';
import { puzzleRatingText } from './puzzleRating';
import { LongList, Rules } from './Study';

function studentName(student: CoachStudentSummary): string {
  return playerDisplayName(student.profile.display_name) ?? 'Unnamed student';
}

function frequentText({ patterns }: CoachStudentSummary): string {
  if (tooFewGames(patterns)) return 'Not enough games yet';
  const [mistake] = patterns.recent_mistakes;
  return mistake ? `${mistakeName(mistake.name, patterns.provisional.includes(mistake.concept))}, ${seenIn(mistake, patterns, 'the')}` : `None in the last ${patterns.recent_game_count} games`;
}

function patternText(student: CoachStudentSummary): string {
  const pattern = student.patterns.recurring_diagnoses[0];
  if (pattern) return `${mistakeName(pattern.name, student.patterns.provisional.includes(pattern.diagnosis))}, in ${pattern.occurrence_count} games`;
  return student.patterns.status === 'insufficient_data' ? 'Not enough analysed games' : 'None yet';
}

function ratingText({ strength }: CoachStudentSummary): string {
  return puzzleRatingText(strength.puzzle_rating, strength.puzzle_rated_count, strength.puzzle_provisional);
}

function evidenceKind(item: EvidenceItemRead): string {
  return codeLabel(item.kind);
}

function CoachCode({ coachId }: { coachId: string }) {
  const [status, setStatus] = useState('');
  return <Panel title="Your coach code" className="coach-code">
    <p>Give your student this code to enter in <strong>Settings → You → Share with a coach</strong>.</p>
    <p><code>{coachId}</code></p>
    <Button onClick={() => {
      void navigator.clipboard.writeText(coachId)
        .then(() => setStatus('Coach code copied.'))
        .catch(() => setStatus('Could not copy the code. Select it and copy it instead.'));
    }}>Copy code</Button>
    <p role="status">{status}</p>
  </Panel>;
}

function StudentList({ students, onOpen }: { students: CoachStudentSummary[]; onOpen: (studentId: string) => void }) {
  return <Panel title="Your students" className="coach-students">
    {students.length === 0 ? <p>Give a student your code to see their progress here.</p>
      : <ul>
        {students.map(student => <li key={student.student_id}>
          <h3><Button className="coach-students__open" data-student={student.student_id} onClick={() => onOpen(student.student_id)}>
            {studentName(student)}</Button></h3>
          <dl>
            <div><dt>Most frequent mistake</dt><dd>{frequentText(student)}</dd></div>
            <div><dt>Recurring pattern</dt><dd>{patternText(student)}</dd></div>
            <div><dt>Puzzle rating</dt><dd>{ratingText(student)}</dd></div>
          </dl>
        </li>)}
      </ul>}
    {students.some(student => student.patterns.provisional.length > 0) ? <Rules><ProvisionalRule /></Rules> : null}
  </Panel>;
}

function StudentSkills({ student, provisional }: { student: CoachStudentSummary; provisional: boolean }) {
  return <Panel title="Skills">
    <MistakeCounts report={student.patterns} />
    <OtherSkills skills={student.skills} counted={tooFewGames(student.patterns) ? [] : student.patterns.recent_mistakes.map(mistake => mistake.concept)} />
    <Rules>
      <CountingRules />
      <p>Before and after compares games played before and after the student first practised the mistake.</p>
      <p>Bot results compare the last five games with the five before at the same bot level and clock.</p>
      {provisional ? <ProvisionalRule /> : null}
    </Rules>
  </Panel>;
}

function EvidenceRecords({ items }: { items: EvidenceItemRead[] }) {
  if (items.length === 0) return null;
  return <Panel title="Game and practice notes">
    <Rules title="Read the notes">
      <LongList items={items} noun="notes" limit={20}>{shown => <ul className="coach-student__evidence">
        {shown.map(item => <li key={item.evidence_id}><p>{item.claim}</p><p className="meta">{evidenceKind(item)}</p></li>)}
      </ul>}</LongList>
    </Rules>
  </Panel>;
}

function StudentView({ coachId, student, onBack, onGone, onNavigate }: {
  coachId: string; student: CoachStudentSummary; onBack: () => void; onGone: () => void; onNavigate: (path: string) => void;
}) {
  const [detail, setDetail] = useState<CoachStudentDetail | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [request, setRequest] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setDetail(null); setError(null);
    ApiClient.getCoachStudent(coachId, student.student_id).then(result => {
      if (!cancelled) setDetail(result);
    }).catch((cause: unknown) => {
      if (cancelled) return;
      // The student stopped sharing since the list loaded.
      if (cause instanceof ApiRequestError && cause.status === 404) onGone();
      else setError(errorNotice(cause, 'load this student'));
    });
    return () => { cancelled = true; };
  }, [coachId, student.student_id, request, onGone]);
  const failed = error ? <div role="alert"><p>{error}</p><Button onClick={() => setRequest(value => value + 1)}>Try again</Button></div> : null;
  return <>
    <div className="working-actions"><Button onClick={onBack}>Back to all students</Button></div>
    <StudentSkills student={student} provisional={student.patterns.provisional.length > 0 ||
      Boolean(detail?.recurrence.patterns.some(pattern => pattern.provisional))} />
    <PatternCard report={student.patterns} owner={false} onNavigate={onNavigate} />
    <Panel title="Ratings"><StrengthSummary strength={student.strength} forCoach /></Panel>
    <Panel title="Before and after practice" className="pattern-progress">
      {failed ?? (detail ? <RecurrenceReportBody report={detail.recurrence} forCoach /> : <LoadingLine>Loading before and after practice…</LoadingLine>)}
    </Panel>
    {failed ? null : detail ? <EvidenceRecords items={detail.evidence.evidence_items} />
      : <LoadingLine>Loading game and practice notes…</LoadingLine>}
  </>;
}

export function CoachDashboardScreen(props: { studentId: string | null; onNavigate: (path: string) => void }) {
  if (new URLSearchParams(window.location.search).get('share') === '1') {
    return <section className="coach-dashboard working-screen" data-testid="coach-dashboard">
      <header><h1>Coach</h1></header>
      <CoachSharingSettings />
      <AppLink path="/coach" onNavigate={props.onNavigate}>Your students</AppLink>
    </section>;
  }
  return <CoachDashboard {...props} />;
}

function CoachDashboard({ studentId, onNavigate }: {
  /** The student opened in the page address (`/coach?student=…`), so that Back returns to the list. */
  studentId: string | null;
  onNavigate: (path: string) => void;
}) {
  const coachId = getOrCreatePlayerId();
  const [dashboard, setDashboard] = useState<CoachDashboard | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [request, setRequest] = useState(0);
  const openId = studentId;
  const heading = useRef<HTMLHeadingElement>(null);
  const returnTo = useRef<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    ApiClient.getCoachDashboard(coachId).then(response => {
      if (!cancelled) setDashboard(response);
    }).catch((cause: unknown) => {
      if (!cancelled) setError(errorNotice(cause, 'load your students'));
    });
    return () => { cancelled = true; };
  }, [coachId, request]);

  const open = useCallback((id: string) => {
    returnTo.current = id;
    onNavigate(`/coach?student=${encodeURIComponent(id)}`);
  }, [onNavigate]);
  const back = useCallback(() => onNavigate('/coach'), [onNavigate]);
  // Reload the list without the student; the address keeps them, so the list says they left.
  const gone = useCallback(() => setRequest(value => value + 1), []);

  const student = openId ? dashboard?.students.find(item => item.student_id === openId) ?? null : null;

  // Opening a student moves focus to their name; closing returns it to their row.
  useEffect(() => {
    if (!dashboard) return;
    if (student) heading.current?.focus();
    else if (returnTo.current) [...document.querySelectorAll<HTMLButtonElement>('[data-student]')].find(button => button.dataset.student === returnTo.current)?.focus();
  }, [dashboard, student]);

  return <section className="coach-dashboard working-screen" data-testid="coach-dashboard">
    <header>
      <h1 ref={heading} tabIndex={-1}>{student ? studentName(student) : 'Coach'}</h1>
    </header>
    {error ? <Panel role="alert" title="Your students"><p>{error}</p><Button onClick={() => setRequest(value => value + 1)}>Try again</Button></Panel>
      : !dashboard ? <LoadingLine data-testid="coach-dashboard-loading">Loading your students…</LoadingLine>
        : student ? <StudentView key={student.student_id} coachId={coachId} student={student} onBack={back} onGone={gone} onNavigate={onNavigate} />
          : <>
            {openId ? <p role="alert">This student no longer shares with you.</p> : null}
            <StudentList students={dashboard.students} onOpen={open} />
            <CoachCode coachId={coachId} />
          </>}
  </section>;
}
