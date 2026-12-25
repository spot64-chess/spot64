import { errorNotice } from './components/ErrorNotice';
import { PuzzleImportProvider, PuzzleImportFoot } from './components/PuzzleImport';
import { UpdatesProvider, UpdatesFoot } from './components/Updates';
import { Component, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import './App.css';
import type { PlaySessionRead } from './api/types';
import { createActivePlayer, getStoredPlayerId } from './api/client';
import { BrandMark } from './components/BrandMark';
import { NavigationIcon } from './components/NavigationIcon';
import { PieceMark } from './components/PieceMark';
import './components/Study.css';
import { BoardPicture } from './components/BoardPicture';
import { Button, EmptyState, FeltMark, Field, LoadingLine } from './components/Primitives';
import { isDesktop } from './platform';
import { BoardChromeContext, type BoardChrome } from './boardChrome';
import { BoardIcon } from './components/BoardIcon';
import './components/WorkingScreens.css';
import { initializeAppearance } from './appearance';
import { loadAhead, screen as screenOf } from './screen';
import { DEFAULT_BOARD_APPEARANCE } from './boardAppearance';
import { FOUNDATIONS_ROUTE } from './foundationsRoute';
import { FOUNDATIONS_DESCRIPTION, FOUNDATIONS_TITLE } from './labels';

const PlayScreen = screenOf(() => import('./components/PlayScreen').then(module => module.PlayScreen));
const PgnImportScreen = screenOf(() => import('./components/PgnImportScreen').then(module => module.PgnImportScreen));
const AnalysisScreen = screenOf(() => import('./components/AnalysisScreen').then(module => module.AnalysisScreen));
const FamousGameStudyScreen = screenOf(() => import('./components/FamousGameStudyScreen').then(module => module.FamousGameStudyScreen));
const OpeningExplorerScreen = screenOf(() => import('./components/OpeningExplorerScreen').then(module => module.OpeningExplorerScreen));
const RepertoireStudy = screenOf(() => import('./components/RepertoireStudy').then(module => module.RepertoireStudy));
const DailyTrainingScreen = screenOf(() => import('./components/DailyTrainingScreen').then(module => module.DailyTrainingScreen));
const ProfileScreen = screenOf(() => import('./components/ProfileScreen').then(module => module.ProfileScreen));
const CoachDashboardScreen = screenOf(() => import('./components/CoachDashboardScreen').then(module => module.CoachDashboardScreen));
const GamesListScreen = screenOf(() => import('./components/GamesListScreen').then(module => module.GamesListScreen));
const TodayScreen = screenOf(() => import('./components/TodayScreen').then(module => module.TodayScreen));
const PuzzlesScreen = screenOf(() => import('./components/PuzzlesScreen').then(module => module.PuzzlesScreen));
const SettingsScreen = screenOf(() => import('./components/SettingsScreen').then(module => module.SettingsScreen));
const StyleGuideScreen = screenOf(() => import('./components/StyleGuideScreen').then(module => module.StyleGuideScreen));
const LessonPacksPanel = screenOf(() => import('./components/LessonPacksPanel').then(module => module.LessonPacksPanel));
const FoundationsScreen = screenOf(() => import('./components/FoundationsScreen').then(module => module.FoundationsScreen));

/** In the order a player is likely to open them. The style guide is for contributors and waits. */
const SCREENS = [
  TodayScreen, PlayScreen, GamesListScreen, AnalysisScreen, DailyTrainingScreen, PuzzlesScreen, ProfileScreen, LessonPacksPanel,
  SettingsScreen, CoachDashboardScreen, FoundationsScreen, OpeningExplorerScreen, FamousGameStudyScreen, RepertoireStudy, PgnImportScreen,
];

class RouteErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  override state = { error: null as Error | null };

  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error : new Error('Screen failed to load.', { cause: error }) };
  }

  override render() {
    if (this.state.error) {
      return <EmptyState title="Screen unavailable" piece="wR" action={<Button variant="primary" onClick={() => window.location.reload()}>Reload screen</Button>}>
        <p role="alert" className="ui-plain-alert">{errorNotice(this.state.error, 'load this screen', 'Your games and progress are safe.')}</p>
      </EmptyState>;
    }
    return this.props.children;
  }
}

function RouteReady({ children, onReady }: { children: ReactNode; onReady: () => void }) {
  useEffect(onReady, [onReady]);
  return children;
}

function decodeRouteSegment(value: string): string | null {
  try {
    const decoded = decodeURIComponent(value);
    return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(decoded)
      ? decoded
      : null;
  } catch {
    return null;
  }
}

type SidebarViewport = 'phone' | 'compact' | 'wide';
/** The navigation, in groups that a fine line separates in the sidebar. */
const navigation: [label: string, path: string][][] = [
  [['Today', '/'], ['Play', '/play']],
  [['Review', '/games'], ['Train', '/training'], ['Puzzles', '/puzzles']],
  [['Profile', '/profile'], ['Library', '/library'], ['Coach', '/coach']],
  [['Settings', '/settings']],
];
/** A phone has room for four labelled places. The others open from More. */
const phonePlaces = ['/', '/play', '/games', '/puzzles'];
const reviewPages: [label: string, path: string][] = [
  ['Your Games', '/games'], ['Analysis Board', '/analysis'], ['Import games', '/import'],
];
const sidebarPreferenceKey = 'spot64_sidebar_expanded';
function sidebarViewport(): SidebarViewport {
  return window.innerWidth < 768 && !isDesktop() ? 'phone' : window.innerWidth < 1200 ? 'compact' : 'wide';
}
function App() {
  useState(initializeAppearance);
  const [puzzleLibraryRevision, setPuzzleLibraryRevision] = useState(0);
  const [pathname, setPathname] = useState(() => window.location.pathname);
  const [search, setSearch] = useState(() => window.location.search);
  const [activePlaySession, setActivePlaySession] = useState<{session: PlaySessionRead, fen: string} | null>(null);
  const [activeAnalysisGameId, setActiveAnalysisGameId] = useState<string | undefined>();
  const [hasIdentity, setHasIdentity] = useState(() => getStoredPlayerId() !== null);
  const [displayName, setDisplayName] = useState('');
  const [creatingPlayer, setCreatingPlayer] = useState(false);
  const [identityError, setIdentityError] = useState<ReactNode>(null);
  const trimmedDisplayName = displayName.trim();
  const nameTooLong = Array.from(trimmedDisplayName).length > 128;
  const nameError = nameTooLong ? 'Enter at most 128 characters.'
    : displayName !== '' && trimmedDisplayName === '' ? 'Enter a name.' : undefined;
  const mainRef = useRef<HTMLElement>(null);
  const previousScreen = useRef({ pathname, hasIdentity });
  const [viewport, setViewport] = useState(sidebarViewport);
  const [wideExpanded, setWideExpanded] = useState(() => localStorage.getItem(sidebarPreferenceKey) !== 'false');
  const [drawerOpen, setDrawerOpen] = useState(false);
  const sidebarRef = useRef<HTMLElement>(null);
  const sidebarToggleRef = useRef<HTMLButtonElement>(null);
  const drawerWasOpen = useRef(false);
  const drawerFocus = useRef<'toggle' | 'main'>('toggle');
  const gameAnalysisMatch = /^\/games\/([^/]+)\/analysis$/.exec(pathname);
  const gameAnalysisId = gameAnalysisMatch ? decodeRouteSegment(gameAnalysisMatch[1]) : null;
  const [screenChrome, setScreenChrome] = useState<BoardChrome | null>(null);
  // A game's address says that its board follows, so the frame is right before the screen's code or the game arrives.
  const chrome = screenChrome ?? (gameAnalysisId === null ? null : { title: 'Game review', desk: true });
  // Three columns need the width, so the sidebar starts folded beside them.
  const [deskExpanded, setDeskExpanded] = useState(false);
  const deskMode = chrome?.desk === true && window.innerWidth < 1600;
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef<HTMLDivElement>(null);
  const moreButtonRef = useRef<HTMLButtonElement>(null);
  const moreVisible = viewport === 'phone' && moreOpen;
  const focusSettingsPanel = useRef<string | null>(null);
  const drawerVisible = viewport === 'compact' && drawerOpen;
  const sidebarExpanded = viewport === 'wide' ? (deskMode ? deskExpanded : wideExpanded) : drawerVisible;
  const dismissDrawer = useCallback((focus: 'toggle' | 'main' = 'toggle') => {
    drawerFocus.current = focus;
    setDrawerOpen(false);
  }, []);
  useEffect(() => {
    const resize = () => {
      const next = sidebarViewport();
      if (next !== viewport) {
        dismissDrawer(next === 'phone' ? 'main' : 'toggle');
        setMoreOpen(false);
        setViewport(next);
      }
    };
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, [viewport, dismissDrawer]);
  useLayoutEffect(() => {
    if (!drawerVisible) {
      if (drawerWasOpen.current) {
        (drawerFocus.current === 'main' ? mainRef.current : sidebarToggleRef.current)?.focus();
      }
      drawerWasOpen.current = false;
      return;
    }
    drawerWasOpen.current = true;
    const sidebar = sidebarRef.current;
    sidebarToggleRef.current?.focus();
    const keepFocusInside = (event: FocusEvent) => {
      if (event.target instanceof Node && !sidebar?.contains(event.target)) sidebarToggleRef.current?.focus();
    };
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        dismissDrawer();
      } else if (event.key === 'Tab') {
        const controls = Array.from(sidebar?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], [tabindex="0"]') ?? [])
          .filter(control => {
            for (let element: HTMLElement | null = control; element && element !== sidebar; element = element.parentElement) {
              const style = getComputedStyle(element);
              if (element.hidden || style.display === 'none' || style.visibility !== 'visible') return false;
            }
            return true;
          });
        event.stopPropagation();
        const first = controls?.[0];
        const last = controls?.[controls.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    const previousOverflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    document.addEventListener('focusin', keepFocusInside);
    document.addEventListener('keydown', handleKey, true);
    return () => {
      document.documentElement.style.overflow = previousOverflow;
      document.removeEventListener('focusin', keepFocusInside);
      document.removeEventListener('keydown', handleKey, true);
    };
  }, [drawerVisible, dismissDrawer]);
  useEffect(() => {
    if (!moreVisible) return;
    const closeOutside = (event: Event) => {
      if (event.target instanceof Node && !moreRef.current?.contains(event.target)) setMoreOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      setMoreOpen(false);
      moreButtonRef.current?.focus();
    };
    document.addEventListener('pointerdown', closeOutside);
    document.addEventListener('focusin', closeOutside);
    document.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      document.removeEventListener('focusin', closeOutside);
      document.removeEventListener('keydown', closeOnEscape);
    };
  }, [moreVisible]);
  const toggleSidebar = () => {
    if (viewport === 'compact') {
      if (drawerVisible) dismissDrawer();
      else setDrawerOpen(true);
    } else if (viewport === 'wide' && deskMode) {
      setDeskExpanded(open => !open);
    } else if (viewport === 'wide') {
      const expanded = !wideExpanded;
      setWideExpanded(expanded);
      localStorage.setItem(sidebarPreferenceKey, String(expanded));
    }
  };
  useLayoutEffect(() => {
    const titles: Record<string, string> = {
      '/': 'Today', '/play': 'Play', '/games': 'Your games', '/analysis': 'Analysis',
      '/training': 'Train', '/puzzles': 'Puzzles', '/profile': 'Profile',
      '/coach': 'Coach', '/library': 'Library', '/import': 'Import games',
      '/famous': 'Famous games', '/explorer': 'Opening Explorer', '/repertoires': 'Your repertoires', '/settings': 'Settings',
      '/style-guide': 'Style guide', [FOUNDATIONS_ROUTE]: FOUNDATIONS_TITLE,
    };
    document.title = `${!hasIdentity && pathname !== '/settings' ? 'Welcome' : titles[pathname] ?? (pathname.startsWith('/games/') ? 'Game review' : 'Page not found')} · Spot64`;
    if (previousScreen.current.pathname !== pathname || previousScreen.current.hasIdentity !== hasIdentity) {
      mainRef.current?.focus();
    }
    previousScreen.current = { pathname, hasIdentity };
  }, [pathname, hasIdentity]);
  const focusRequestedSettingsPanel = useCallback(() => {
    if (focusSettingsPanel.current && pathname === '/settings' && !drawerVisible) {
      const panel = mainRef.current?.querySelector<HTMLElement>(`#${focusSettingsPanel.current}`);
      if (panel) {
        panel.focus();
        focusSettingsPanel.current = null;
      }
    }
  }, [pathname, drawerVisible]);
  useEffect(focusRequestedSettingsPanel, [focusRequestedSettingsPanel]);
  // The screen the player opened comes first; the others follow once it has drawn.
  const stopLoadingAhead = useRef<() => void>(undefined);
  const screenReady = useCallback(() => {
    focusRequestedSettingsPanel();
    stopLoadingAhead.current ??= loadAhead(SCREENS);
  }, [focusRequestedSettingsPanel]);
  useEffect(() => () => {
    stopLoadingAhead.current?.();
    stopLoadingAhead.current = undefined;
  }, []);

  useEffect(() => {
    const handlePopState = () => {
      dismissDrawer('main');
      setMoreOpen(false);
      if (window.location.pathname !== '/play') setActivePlaySession(null);
      setPathname(window.location.pathname);
      setSearch(window.location.search);
    };
    const handleStorage = () => {
      if (getStoredPlayerId() !== null) setHasIdentity(true);
    };
    window.addEventListener('popstate', handlePopState);
    window.addEventListener('storage', handleStorage);
    return () => {
      window.removeEventListener('popstate', handlePopState);
      window.removeEventListener('storage', handleStorage);
    };
  }, [dismissDrawer]);

  const navigate = useCallback((nextPathname: string) => {
    if (drawerWasOpen.current) dismissDrawer('main');
    // A link to the same page with a different query (Coach's open student) still navigates.
    if (nextPathname === window.location.pathname + window.location.search) return;
    if (nextPathname !== '/play') setActivePlaySession(null);
    window.history.pushState({}, '', nextPathname);
    setPathname(window.location.pathname);
    setSearch(window.location.search);
  }, [dismissDrawer]);
  const clearDeletedGames = (ids: string[]) => {
    const deleted = new Set(ids);
    setActiveAnalysisGameId(current => current && deleted.has(current) ? undefined : current);
    setActivePlaySession(current => current?.session.game_id && deleted.has(current.session.game_id) ? null : current);
  };
  const returnToGamesAfterDeletion = (ids: string[]) => {
    clearDeletedGames(ids);
    if (window.location.pathname === pathname) navigate('/games');
  };
  const openSettingsPanel = (id: 'puzzle-library' | 'app-updates') => {
    focusSettingsPanel.current = id;
    if (pathname === '/settings' && !drawerVisible) focusRequestedSettingsPanel();
    else navigate('/settings');
  };
  let screen = <EmptyState title={<span data-testid="not-found">Page not found</span>} action={<Button variant="primary" onClick={() => navigate('/')}>Back to Today</Button>}>
    <p>There is no screen at this address. Your games and progress are safe.</p>
  </EmptyState>;
  const isKnownPath = gameAnalysisId !== null || [
    '/', '/play', '/import', '/famous', '/analysis', '/games',
    '/explorer', '/repertoires', '/training', '/puzzles', '/profile', '/coach', '/library', '/settings', FOUNDATIONS_ROUTE,
  ].includes(pathname);
  if (gameAnalysisId !== null) {
    screen = (
      <AnalysisScreen
        key={gameAnalysisId}
        gameId={gameAnalysisId}
        initialPly={Number(new URLSearchParams(window.location.search).get('ply'))}
        onGameDeleted={returnToGamesAfterDeletion}
        onPlayFromHere={(session, fen) => {
          setActivePlaySession({ session, fen });
          navigate('/play');
        }}
      />
    );
  } else switch (pathname) {
    case '/':
      screen = <TodayScreen onNavigate={navigate} />;
      break;
    case '/play':
      screen = (
        <PlayScreen
          key={activePlaySession ? activePlaySession.session.id : 'new'}
          initialSession={activePlaySession?.session}
          initialFen={activePlaySession?.fen}
          onNavigate={navigate}
        />
      );
      break;
    case '/import':
      screen = (
        <PgnImportScreen
          onOpenGame={(gameId) => navigate(`/games/${encodeURIComponent(gameId)}/analysis`)}
          onExploreAnalysis={(gameId) => {
            setActiveAnalysisGameId(gameId);
            navigate('/analysis');
          }}
        />
      );
      break;
    case '/famous':
      screen = (
        <FamousGameStudyScreen
          onPlayFromHere={(session, fen) => {
            setActivePlaySession({ session, fen });
            navigate('/play');
          }}
        />
      );
      break;
    case '/analysis':
      screen = (
        <AnalysisScreen
          key={activeAnalysisGameId ?? 'analysis'}
          gameId={activeAnalysisGameId}
          onGameDeleted={returnToGamesAfterDeletion}
          onPlayFromHere={(session, fen) => {
            setActivePlaySession({ session, fen });
            navigate('/play');
          }}
        />
      );
      break;
    case '/games':
      screen = <GamesListScreen onOpenGame={(gameId) => navigate(`/games/${encodeURIComponent(gameId)}/analysis`)} onImportGames={() => navigate('/import')} onGamesDeleted={clearDeletedGames} />;
      break;
    case '/explorer':
      screen = <OpeningExplorerScreen />;
      break;
    case '/repertoires':
      screen = <RepertoireStudy />;
      break;
    case '/training':
      screen = <DailyTrainingScreen onNavigate={navigate} />;
      break;
    case FOUNDATIONS_ROUTE:
      screen = <FoundationsScreen search={search} onNavigate={navigate} onOpenPuzzleLibrary={() => openSettingsPanel('puzzle-library')} />;
      break;
    case '/puzzles':
      // Puzzles reads its themed or lesson practice from the address once, so a new query is a new screen.
      screen = <PuzzlesScreen key={`${puzzleLibraryRevision}:${search}`} onNavigate={navigate} />;
      break;
    case '/profile':
      screen = <ProfileScreen onNavigate={navigate} />;
      break;
    case '/coach':
      screen = <CoachDashboardScreen studentId={new URLSearchParams(search).get('student')} onNavigate={navigate} />;
      break;
    case '/style-guide':
      screen = <StyleGuideScreen />;
      break;
    case '/settings':
      screen = <SettingsScreen />;
      break;
    case '/library':
      screen = (
        <section className="library-screen working-screen">
          <header><h1>Library</h1>
          <p>Explore an opening, practise your repertoire, study a master game, or bring your own game to review.</p></header>
          <div className="library-links study-cards" role="group" aria-label="Choose a study path">
            <Button className="study-card" variant="primary" aria-label="Opening Explorer" aria-describedby="library-explorer" onClick={() => navigate('/explorer')}>
              <PieceMark piece="pawn" /><strong>Opening Explorer</strong><span id="library-explorer">Learn the ideas behind the first moves</span></Button>
            <Button className="study-card" aria-label="Your repertoires" aria-describedby="library-repertoires" onClick={() => navigate('/repertoires')}>
              <PieceMark piece="knight" /><strong>Your repertoires</strong><span id="library-repertoires">Practise the openings you play</span></Button>
            <Button className="study-card" aria-label="Famous games" aria-describedby="library-famous" onClick={() => navigate('/famous')}>
              <PieceMark piece="queen" /><strong>Famous games</strong><span id="library-famous">Find the moves of the masters</span></Button>
            <Button className="study-card" aria-label={FOUNDATIONS_TITLE} aria-describedby="library-foundations" onClick={() => navigate(FOUNDATIONS_ROUTE)}>
              <PieceMark piece="bishop" /><strong>{FOUNDATIONS_TITLE}</strong><span id="library-foundations">{FOUNDATIONS_DESCRIPTION}</span></Button>
            <Button className="study-card" aria-label="Import games" aria-describedby="library-import" onClick={() => navigate('/import')}>
              <PieceMark piece="rook" /><strong>Import games</strong><span id="library-import">Bring your own games to review</span></Button>
          </div>
          <Suspense fallback={<LoadingLine>Loading lesson packs…</LoadingLine>}>
            <LessonPacksPanel />
          </Suspense>
        </section>
      );
      break;
  }

  const isSelected = (path: string) => pathname === path
    || (path === '/games' && (pathname.startsWith('/games/') || ['/analysis', '/import'].includes(pathname)))
    || (path === '/library' && ['/famous', '/explorer', '/repertoires', FOUNDATIONS_ROUTE].includes(pathname));
  const navigationButton = ([label, path]: [string, string], startsGroup = false) => {
    const selected = isSelected(path);
    return (
      <button
        key={path}
        aria-current={selected ? 'page' : undefined}
        aria-label={label}
        title={label}
        data-starts-group={startsGroup || undefined}
        className={path === '/settings' ? 'settings-link' : undefined}
        disabled={!hasIdentity && isKnownPath && path !== '/' && path !== '/settings'}
        onClick={() => {
          if (moreVisible) {
            setMoreOpen(false);
            mainRef.current?.focus();
          }
          navigate(path);
        }}
      ><NavigationIcon name={label} /><span>{label}</span></button>
    );
  };
  const places = navigation.flat();
  const boardBar = viewport === 'phone' && chrome !== null;
  const activity = <>
    <PuzzleImportFoot onOpenSettings={() => openSettingsPanel('puzzle-library')} />
    <UpdatesFoot onOpenSettings={() => openSettingsPanel('app-updates')} />
  </>;

  return (
    <BoardChromeContext value={setScreenChrome}>
    <UpdatesProvider>
    <PuzzleImportProvider onStartPuzzles={() => { setPuzzleLibraryRevision(value => value + 1); navigate('/puzzles'); }}>
    <div className="app-shell" data-viewport={viewport} data-sidebar-expanded={sidebarExpanded} data-drawer-open={drawerVisible} data-native={isDesktop()} data-board={boardBar || undefined}>
      <a className="skip-link" href="#main-content" inert={drawerVisible}>Skip to content</a>
      {drawerVisible ? <div className="sidebar-backdrop" aria-hidden="true" onClick={() => dismissDrawer()} /> : null}
      <div className="app-sidebar-slot">
      <aside className="app-sidebar" ref={sidebarRef} role={drawerVisible ? 'dialog' : undefined} aria-modal={drawerVisible ? true : undefined} aria-label={drawerVisible ? 'Navigation menu' : undefined}>
        <header className="app-header">
          {boardBar ? <>
            <button type="button" className="board-back" aria-label={pathname.startsWith('/games/') ? 'Back to your games' : 'Back to Today'}
              onClick={() => navigate(pathname.startsWith('/games/') ? '/games' : '/')}><BoardIcon name="back" /></button>
            <p className="board-title">{chrome.title}</p>
          </> : null}
          <div className="app-brand"><BrandMark /><span className="app-brand-name">Spot64</span></div>
          <p>Your chess study table</p>
          <button ref={sidebarToggleRef} className="sidebar-toggle" aria-expanded={sidebarExpanded} aria-controls="main-navigation" aria-label={sidebarExpanded ? 'Collapse sidebar' : 'Expand sidebar'} title={sidebarExpanded ? 'Collapse sidebar' : 'Expand sidebar'} onClick={toggleSidebar}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true"><path d={sidebarExpanded ? 'm14 6-6 6 6 6' : 'm10 6 6 6-6 6'} /></svg>
          </button>
        </header>
      <nav id="main-navigation" className="app-nav" aria-label="Main navigation">
        {viewport === 'phone' ? <>
          {boardBar ? null : places.filter(([, path]) => phonePlaces.includes(path)).map(place => navigationButton(place))}
          <div className="nav-more" ref={moreRef}>
            <button ref={moreButtonRef} aria-current={places.some(([, path]) => !phonePlaces.includes(path) && isSelected(path)) ? 'true' : undefined} aria-expanded={moreVisible} aria-controls="more-navigation" onClick={() => setMoreOpen(open => !open)}>
              <NavigationIcon name="More" /><span>{boardBar ? 'Menu' : 'More'}</span>
            </button>
            <div id="more-navigation" className="nav-more-sheet" hidden={!moreVisible}>
              {places.filter(([, path]) => boardBar || !phonePlaces.includes(path)).map(place => navigationButton(place))}
              {boardBar ? reviewPages.filter(([, path]) => path !== '/games').map(([label, path]) => <button key={path} type="button"
                aria-current={pathname === path ? 'page' : undefined}
                onClick={() => { setMoreOpen(false); mainRef.current?.focus(); navigate(path); }}><NavigationIcon name={path === '/import' ? 'Library' : 'Review'} /><span>{label}</span></button>) : null}
              {activity}
            </div>
          </div>
        </> : <>
          {navigation.map((group, index) => group.map((place, item) => navigationButton(place, index > 0 && item === 0)))}
          {activity}
        </>}
      </nav>
      </aside>
      </div>
      <main id="main-content" ref={mainRef} tabIndex={-1} aria-label="Study content" inert={drawerVisible}>
        <div className="app-canvas">
        {!hasIdentity && isKnownPath && pathname !== '/settings' ? (
          <section className="identity-screen" aria-labelledby="welcome-title">
            <div className="welcome-intro">
            <h1 id="welcome-title">Welcome to Spot64</h1>
            <p>Play, revisit your games, and practise what matters. What should we call you?</p>
            <form onSubmit={(event) => {
              event.preventDefault();
              if (getStoredPlayerId() !== null) {
                setHasIdentity(true);
                return;
              }
              if (creatingPlayer || !trimmedDisplayName || nameTooLong) return;
              setCreatingPlayer(true);
              setIdentityError(null);
              void createActivePlayer(displayName)
                .then(() => setHasIdentity(true))
                .catch((error: unknown) => setIdentityError(errorNotice(error, 'create your player profile')))
                .finally(() => setCreatingPlayer(false));
            }}>
              <Field id="display-name" label="Display name" autoComplete="nickname" required
                hint="Choose a name of 1–128 characters." error={nameError}
                value={displayName} onChange={(event) => { setDisplayName(event.target.value); setIdentityError(null); }} />
              <Button variant="primary" type="submit" disabled={creatingPlayer || !trimmedDisplayName || nameTooLong}>
                {creatingPlayer ? 'Creating player…' : 'Start learning'}
              </Button>
              {identityError ? <p role="alert">{identityError}. Please try again.</p> : null}
            </form>
            <p className="meta">Your player identity stays in this browser. No account or email needed.</p>
            </div>
            <BoardPicture appearance={DEFAULT_BOARD_APPEARANCE} ranks="1n1Rkb1r/p4ppp/4q3/4p1B1/4P3/8/PPP2PPP/2K5" />
            <ul className="welcome-paths">
              <li><FeltMark piece="wP" /><div><strong>Play</strong><p>Take on a bot at your level, with a coach beside the board.</p></div></li>
              <li><FeltMark piece="wB" /><div><strong>Review</strong><p>Go back through your games and see why each mistake happened.</p></div></li>
              <li><FeltMark piece="wN" /><div><strong>Practise</strong><p>Train on lessons and puzzles that come from your own moves.</p></div></li>
            </ul>
          </section>
        ) : (
          <>
            {['/games', '/analysis', '/import'].includes(pathname) || gameAnalysisId !== null ? (
              <nav className="section-nav" aria-label="Review navigation">
                {reviewPages.map(([label, path]) => (
                  <button
                    key={path}
                    aria-current={pathname === path ? 'page' : path === '/games' && gameAnalysisId !== null ? 'true' : undefined}
                    onClick={() => navigate(path)}
                  >{label}</button>
                ))}
              </nav>
            ) : null}
            <RouteErrorBoundary key={pathname}>
              <Suspense fallback={<LoadingLine>Opening the screen…</LoadingLine>}>
                <RouteReady onReady={screenReady}>{screen}</RouteReady>
              </Suspense>
            </RouteErrorBoundary>
          </>
        )}
        </div>
      </main>
    </div>
    </PuzzleImportProvider>
    </UpdatesProvider>
    </BoardChromeContext>
  );
}

export default App;
