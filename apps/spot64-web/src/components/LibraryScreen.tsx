import { useEffect, useRef } from 'react';
import { FOUNDATIONS_ROUTE } from '../foundationsRoute';
import { FOUNDATIONS_DESCRIPTION, FOUNDATIONS_TITLE } from '../labels';
import { AppLink } from './AppLink';
import { Column } from './Layout';
import { LessonPacksPanel } from './LessonPacksPanel';

const destinations = [
  ['/explorer', 'Opening Explorer', 'Learn the ideas behind the first moves.'],
  ['/repertoires', 'Your repertoires', 'Practise the openings you play.'],
  ['/famous', 'Famous games', 'Find the moves of the masters.'],
  [FOUNDATIONS_ROUTE, FOUNDATIONS_TITLE, FOUNDATIONS_DESCRIPTION],
  ['/library?view=packs', 'Community lesson packs', 'Read and play lessons shared by other players.'],
] as const;

export function LibraryScreen({ onNavigate }: { onNavigate: (path: string) => void }) {
  const showPacks = new URLSearchParams(window.location.search).get('view') === 'packs';
  const heading = useRef<HTMLHeadingElement>(null);
  const previous = useRef(showPacks);
  useEffect(() => {
    if (showPacks !== previous.current) heading.current?.focus();
    previous.current = showPacks;
  }, [showPacks]);
  return <Column className="library-screen">
    <header className="training-heading"><h1 ref={heading} tabIndex={-1}>Library</h1>
      {showPacks ? <AppLink path="/library" onNavigate={onNavigate}>Back to Library</AppLink> : null}
    </header>
    {showPacks ? <LessonPacksPanel /> : <ul className="study-rows" aria-label="Study paths">
      {destinations.map(([path, title, description], index) => <li key={path}>
        <AppLink path={path} onNavigate={onNavigate} aria-describedby={`library-path-${index}`}>{title}</AppLink>
        <p id={`library-path-${index}`}>{description}</p>
      </li>)}
    </ul>}
  </Column>;
}
