import type { UnitPracticeRead } from '../api/types';
import { foundationsUnitPath } from '../foundationsRoute';
import { Button, Panel } from './Primitives';
import { themeLabel } from './puzzleThemes';

export type OpenPuzzleLibrary = () => void;

const retryFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'long', timeStyle: 'short' });

export function RetryDate({ date }: { date: string | null }) {
  return date ? <p>Try again from <time dateTime={date}>{retryFormat.format(new Date(date))}</time>.</p> : null;
}

export function FoundationsPractice({ unitId, links, onOpenPuzzleLibrary }: {
  unitId: string; links: UnitPracticeRead[]; onOpenPuzzleLibrary: OpenPuzzleLibrary;
}) {
  if (links.length === 0) return null;
  const available = links.filter(link => link.available);
  const missingThemes = links.some(link => link.kind === 'theme' && !link.available);
  return <Panel title="Practise these ideas">
    {available.length > 0 && <ul className="foundations-links">
      {available.map(link => {
        if (link.kind === 'mistakes') return <li key={link.kind}><a href="/puzzles?mode=mistakes">{link.title}</a></li>;
        if (link.kind === 'theme' && link.theme !== null) return <li key={link.theme}>
          <a href={`/puzzles?${new URLSearchParams({ theme: link.theme })}`}>Theme puzzles: {themeLabel(link.theme)}</a>
        </li>;
        return link.page_id !== null ? <li key={link.page_id}>
          <a href={foundationsUnitPath(unitId, link.page_id)}>{link.kind === 'introduction' ? 'Read the introduction' : 'Replay the guided example'}: {link.title}</a>
        </li> : null;
      })}
    </ul>}
    {missingThemes && <><p>Some related themes are not in your puzzle library.</p>
      <Button onClick={onOpenPuzzleLibrary}>Open puzzle library settings</Button></>}
  </Panel>;
}
