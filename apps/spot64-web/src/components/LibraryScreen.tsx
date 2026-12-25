import { useEffect, useRef, useState } from 'react';
import { FOUNDATIONS_ROUTE } from '../foundationsRoute';
import { FOUNDATIONS_DESCRIPTION, FOUNDATIONS_TITLE } from '../labels';
import { AppLink } from './AppLink';
import { Column } from './Layout';
import { LessonPacksPanel } from './LessonPacksPanel';
import { Button } from './Primitives';

const destinations = [
  ['/explorer', 'Opening Explorer', 'Learn the ideas behind the first moves.'],
  ['/repertoires', 'Your repertoires', 'Practise the openings you play.'],
  ['/famous', 'Famous games', 'Find the moves of the masters.'],
  [FOUNDATIONS_ROUTE, FOUNDATIONS_TITLE, FOUNDATIONS_DESCRIPTION],
] as const;

export function LibraryScreen({ onNavigate }: { onNavigate: (path: string) => void }) {
  const [showPacks, setShowPacks] = useState(false);
  const packs = useRef<HTMLButtonElement>(null);
  const back = useRef<HTMLButtonElement>(null);
  const accessed = useRef(false);
  useEffect(() => {
    if (accessed.current) (showPacks ? back : packs).current?.focus();
  }, [showPacks]);
  return <Column className="library-screen">
    <header className="training-heading"><h1>Library</h1>
      {showPacks ? <Button ref={back} onClick={() => setShowPacks(false)}>Back to Library</Button> : null}
    </header>
    {showPacks ? <LessonPacksPanel /> : <ul className="study-rows" aria-label="Study paths">
      {destinations.map(([path, title, description], index) => <li key={path}>
        <AppLink path={path} onNavigate={onNavigate} aria-describedby={`library-path-${index}`}>{title}</AppLink>
        <p id={`library-path-${index}`}>{description}</p>
      </li>)}
      <li><Button ref={packs} aria-describedby="library-packs" onClick={() => { accessed.current = true; setShowPacks(true); }}>Community lesson packs</Button>
        <p id="library-packs">Read and play lessons shared by other players.</p></li>
    </ul>}
  </Column>;
}
