import type { PackConceptRead, PackLicenceRead, PackPrerequisiteRead } from '../api/types';
import { Button } from './Primitives';

const LICENCE_FROM: Record<PackLicenceRead['licence_from'], string> = { page: 'this page', chapter: 'the chapter', pack: 'the pack' };

/** A page of the same pack the player can open. A rejected or unchecked lesson has no link. */
export interface PackPageLink { title: string; open: () => void }

/** A concept as the concept graph has it now. A retired or deprecated one keeps its own name and points onward; nothing switches to the replacement. */
function conceptText(concept: PackConceptRead): string {
  if (concept.status === 'retired') {
    const replaced = concept.replaced_by.map(other => other.name).join(', ');
    return `${concept.name} (retired${replaced ? `; replaced by ${replaced}` : ''})`;
  }
  if (concept.status === 'deprecated') {
    const prefer = concept.prefer.map(other => other.name).join(', ');
    return `${concept.name} (deprecated${prefer ? `; prefer ${prefer}` : ''})`;
  }
  return concept.name;
}

function prerequisiteText(concept: PackPrerequisiteRead): string {
  const pages = concept.taught_in.map(page => page.title).join(', ');
  return pages ? `${conceptText(concept)} (taught in ${pages})` : conceptText(concept);
}

/** What a page teaches and builds on, and the licence that applies to it, all as the author declared them. */
export function PackPageDetails({ pageId, concepts, prerequisites, licence, linkTo }: {
  pageId: string;
  concepts: PackConceptRead[];
  prerequisites: PackPrerequisiteRead[];
  licence: PackLicenceRead;
  /** Links another page of the same pack, when it can open. Prerequisites only point there; nothing is locked. */
  linkTo?: (pageId: string) => PackPageLink | null;
}) {
  const teaching = linkTo ? [...new Set(prerequisites.flatMap(concept => concept.taught_in.map(page => page.id)))]
    .filter(id => id !== pageId).flatMap(id => { const link = linkTo(id); return link ? [{ id, ...link }] : []; }) : [];
  return <div className="pack-page-details">
    {concepts.length > 0 && <p>Teaches: {concepts.map(conceptText).join(', ')}</p>}
    {prerequisites.length > 0 && <p>Builds on: {prerequisites.map(prerequisiteText).join(', ')}</p>}
    {teaching.length > 0 && <div className="pack-page-details__pages">
      {teaching.map(link => <Button key={link.id} onClick={link.open}>Go to {link.title}</Button>)}
    </div>}
    <p className="meta">Licence: {licence.licence} (from {LICENCE_FROM[licence.licence_from]}){licence.attribution ? ` · Credit: ${licence.attribution}` : ''}{licence.source ? ` · Source: ${licence.source}` : ''}. This is the author’s declaration; Spot64 does not check it.</p>
  </div>;
}
