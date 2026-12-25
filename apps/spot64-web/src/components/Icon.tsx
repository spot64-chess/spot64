const boardPaths = {
  First: ['M6 5v14M19 5l-9 7 9 7z'],
  Previous: ['M16 5l-9 7 9 7z'],
  Next: ['M8 5l9 7-9 7z'],
  Last: ['M18 5v14M5 5l9 7-9 7z'],
  flip: ['M7 20V5M3.5 8.5 7 5l3.5 3.5M17 4v15M13.5 15.5 17 19l3.5-3.5'],
  keyboard: ['M3 6h18v12H3zM7 10h.01M11 10h.01M15 10h.01M18 10h.01M8 14h8'],
  help: ['M9 9a3 3 0 1 1 4.2 2.8c-.8.4-1.2 1-1.2 1.9v.3M12 17.5h.01'],
  play: ['M7 4.5 19 12 7 19.5z'],
  pause: ['M8 5v14M16 5v14'],
  engine: ['M4 18a8 8 0 1 1 16 0M12 18l4-6M4 21h16'],
  more: ['M5 12h.01M12 12h.01M19 12h.01'],
  back: ['M14 5l-7 7 7 7'],
};

// Lucide interface paths, ISC licence: https://lucide.dev/license
const paths = {
  Today: ['m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z'],
  Play: ['m8 5 11 7-11 7Z'],
  Review: ['M3 3v18h18', 'm7 14 4-4 4 3 6-7'],
  Train: ['M12 8v4l3 3', 'M12 3a9 9 0 1 0 9 9', 'M16 3h5v5'],
  Puzzles: ['M19 13h-2a2 2 0 1 1 0-4h2V5h-4V3a2 2 0 1 0-4 0v2H5v6H3a2 2 0 1 0 0 4h2v6h6v-2a2 2 0 1 1 4 0v2h4Z'],
  Profile: ['M20 21v-2a6 6 0 0 0-6-6h-4a6 6 0 0 0-6 6v2', 'M16 5a4 4 0 1 1-8 0 4 4 0 0 1 8 0'],
  Library: ['M12 7v14', 'M3 3h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5v16h-5a4 4 0 0 0-4 2 4 4 0 0 0-4-2H3Z'],
  Coach: ['M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8Z'],
  Settings: ['M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8', 'm9 3 1-2h4l1 2 2 1 2 0 2 4-1 2v4l1 2-2 4h-2l-2 1-1 2h-4l-1-2-2-1H5l-2-4 1-2v-4L3 8l2-4h2Z'],
  More: ['M4 7h16', 'M4 12h16', 'M4 17h16'],
  ...boardPaths,
  collapse: ['m14 6-6 6 6 6'],
  expand: ['m10 6 6 6-6 6'],
  close: ['M6 6l12 12M18 6 6 18'],
  takeback: ['M9 5 4 10l5 5M4 10h10a5.5 5.5 0 0 1 0 11h-3'],
  resign: ['M6 21V4M6 5h12l-3 4 3 4H6'],
  download: ['M12 3v12m-5-5 5 5 5-5M5 17v4h14v-4'],
  history: ['M12 3a9 9 0 1 0 9 9M12 7v5l3 2'],
};

export type IconName = keyof typeof paths;
export const ICON_NAMES = Object.keys(paths) as IconName[];

export function Icon({ name }: { name: IconName }) {
  return <svg className="ui-icon" data-icon={name} viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">{paths[name].map(path => <path key={path} d={path} />)}</svg>;
}
