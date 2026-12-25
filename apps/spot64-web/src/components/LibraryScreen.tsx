import { FOUNDATIONS_ROUTE } from '../foundationsRoute';
import { FOUNDATIONS_DESCRIPTION, FOUNDATIONS_TITLE } from '../labels';
import { LessonPacksPanel } from './LessonPacksPanel';
import { Button } from './Primitives';

export function LibraryScreen({ onNavigate }: { onNavigate: (path: string) => void }) {
  return <section className="library-screen working-screen">
    <header><h1>Library</h1></header>
    <div className="library-links study-cards" role="group" aria-label="Choose a study path">
      <Button className="study-card" aria-label="Opening Explorer" aria-describedby="library-explorer" onClick={() => onNavigate('/explorer')}>
        <strong>Opening Explorer</strong><span id="library-explorer">Learn the ideas behind the first moves</span></Button>
      <Button className="study-card" aria-label="Your repertoires" aria-describedby="library-repertoires" onClick={() => onNavigate('/repertoires')}>
        <strong>Your repertoires</strong><span id="library-repertoires">Practise the openings you play</span></Button>
      <Button className="study-card" aria-label="Famous games" aria-describedby="library-famous" onClick={() => onNavigate('/famous')}>
        <strong>Famous games</strong><span id="library-famous">Find the moves of the masters</span></Button>
      <Button className="study-card" aria-label={FOUNDATIONS_TITLE} aria-describedby="library-foundations" onClick={() => onNavigate(FOUNDATIONS_ROUTE)}>
        <strong>{FOUNDATIONS_TITLE}</strong><span id="library-foundations">{FOUNDATIONS_DESCRIPTION}</span></Button>
    </div>
    <LessonPacksPanel />
  </section>;
}
