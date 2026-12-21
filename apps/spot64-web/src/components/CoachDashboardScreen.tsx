import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiClient, ApiRequestError, getOrCreatePlayerId } from '../api/client';
import type { CoachDashboard, CoachStudentDetail, CoachStudentSummary, EvidenceItemRead } from '../api/types';
import { codeLabel } from '../labels';
import { PatternCard } from './PatternCard';
import { RecurrenceReportBody } from './PatternRecurrencePanel';
import { Panel } from './Primitives';
import { skillLevel } from './skillLevel';
import { StrengthSummary } from './StrengthSummary';
import { LongList, MeterTable, Rules } from './Study';

function studentName(student: CoachStudentSummary): string {
  return student.profile.display_name ?? 'Unnamed student';
}

function dateText(iso: string): string {
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}

function weakestSkill(student: CoachStudentSummary): string {
  const weakest = [...student.skills].sort((a, b) => a.mastery - b.mastery)[0];
  return weakest ? `${weakest.name} (${skillLevel(weakest.mastery).toLowerCase()})` : 'No skills yet';
}

function patternText(student: CoachStudentSummary): string {
  const pattern = student.patterns.recurring_diagnoses[0];
  if (pattern) return `${pattern.name}, in ${pattern.occurrence_count} games`;
  return student.patterns.status === 'insufficient_data' ? 'Not enough analysed games' : 'None yet';
}

function ratingText(student: CoachStudentSummary): string {
  return `${Math.round(student.strength.puzzle_rating)}${student.strength.puzzle_provisional ? ', still settling' : ''}`;
}

function evidenceKind(item: EvidenceItemRead): string {
  return codeLabel(item.kind);
}

function CoachCode({ coachId }: { coachId: string }) {
  const [status, setStatus] = useState('');
  return <Panel title="Your coach code" className="coach-code">
    <p>Give this code to a student. They enter it in <strong>Settings → Share with a coach</strong>, and can stop sharing there at any time.</p>
    <p><code>{coachId}</code></p>
    <button onClick={() => {
      void navigator.clipboard.writeText(coachId)
        .then(() => setStatus('Coach code copied.'))
        .catch(() => setStatus('Could not copy the code. Select it and copy it instead.'));
    }}>Copy code</button>
    <p role="status">{status}</p>
  </Panel>;
}

function StudentList({ students, onOpen }: { students: CoachStudentSummary[]; onOpen: (studentId: string) => void }) {
  return <Panel title="Your students" className="coach-students">
    {students.length === 0 ? <p>No students share with you yet. A student appears here once they enter your coach code.</p>
      : <ul>
        {students.map(student => <li key={student.student_id}>
          <h3><button className="coach-students__open" data-student={student.student_id} onClick={() => onOpen(student.student_id)}>
            {studentName(student)}</button></h3>
          <dl>
            <div><dt>Weakest skill</dt><dd>{weakestSkill(student)}</dd></div>
            <div><dt>Recurring pattern</dt><dd>{patternText(student)}</dd></div>
            <div><dt>Puzzle rating</dt><dd>{ratingText(student)}</dd></div>
          </dl>
        </li>)}
      </ul>}
  </Panel>;
}

function StudentSkills({ student }: { student: CoachStudentSummary }) {
  const skills = [...student.skills].sort((a, b) => a.mastery - b.mastery);
  return <Panel title="Skills">
    {skills.length === 0 ? <p>No skills yet. They appear once the student analyses a game or answers a lesson.</p> : <>
      <MeterTable caption="Skills, weakest first" columns={['Skill', 'Level', 'Estimate']}
        rows={skills.map(skill => ({ label: skill.name, share: skill.mastery, value: skillLevel(skill.mastery), sample: percent(skill.mastery) }))} />
      <Rules><p>Each skill starts as a guess and moves with the student's lesson answers, puzzles, Famous Games answers and the good moves in their analysed games. Needs work is below 40%, Improving below 70% and Solid from 70%. Spot64 cannot tell whether they had outside help.</p>
        <ul>{skills.map(skill => <li key={skill.concept}>{skill.name}: {percent(skill.mastery)}, give or take {percent(skill.uncertainty)}</li>)}</ul></Rules>
    </>}
  </Panel>;
}

function EvidenceRecords({ items }: { items: EvidenceItemRead[] }) {
  return <Panel title="Evidence records">
    {items.length === 0 ? <p>No evidence records yet.</p> : <Rules title={`Show ${items.length === 1 ? 'the evidence record' : `all ${items.length} evidence records`}`}>
      <p>What Spot64 recorded from the student's analysed games and practice, in the engine's own words.</p>
      <LongList items={items} noun="evidence records" limit={20}>{shown => <ul className="coach-student__evidence">
        {shown.map(item => <li key={item.evidence_id}><p>{item.claim}</p><p className="meta">{evidenceKind(item)}</p></li>)}
      </ul>}</LongList>
    </Rules>}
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
  const failed = error ? <div role="alert"><p>{error}</p><button onClick={() => setRequest(value => value + 1)}>Try again</button></div> : null;
  return <>
    <div className="working-actions"><button onClick={onBack}>Back to all students</button></div>
    <p className="meta">Sharing with you since {dateText(student.linked_at)}.</p>
    <StudentSkills student={student} />
    <PatternCard report={student.patterns} owner={false} onNavigate={onNavigate} />
    <Panel title="Ratings"><StrengthSummary strength={student.strength} forCoach /></Panel>
    <Panel title="Before and after practice" className="pattern-progress">
      <p>How often a mistake shows up in the student's imported online games before and after they first practised it.</p>
      {failed ?? (detail ? <RecurrenceReportBody report={detail.recurrence} forCoach /> : <p role="status">Loading before and after practice…</p>)}
    </Panel>
    {failed ? null : detail ? <EvidenceRecords items={detail.evidence.evidence_items} />
      : <Panel title="Evidence records"><p role="status">Loading evidence records…</p></Panel>}
  </>;
}

export function CoachDashboardScreen({ studentId, onNavigate }: {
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
      <p className="eyebrow">{student ? 'Coach · student' : 'Students who share with you'}</p>
      <h1 ref={heading} tabIndex={-1}>{student ? studentName(student) : 'Coach'}</h1>
    </header>
    {error ? <Panel role="alert" title="Your students"><p>{error}</p><button onClick={() => setRequest(value => value + 1)}>Try again</button></Panel>
      : !dashboard ? <p role="status" data-testid="coach-dashboard-loading">Loading your students…</p>
        : student ? <StudentView key={student.student_id} coachId={coachId} student={student} onBack={back} onGone={gone} onNavigate={onNavigate} />
          : <>
            {openId ? <p role="alert">This student no longer shares with you.</p> : null}
            <StudentList students={dashboard.students} onOpen={open} />
            <CoachCode coachId={coachId} />
          </>}
  </section>;
}
