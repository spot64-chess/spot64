import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { StrengthSummary } from './StrengthSummary';
import { strengthFixture } from './strength.test-fixtures';

describe('StrengthSummary', () => {
  it('shows the ratings in plain words, with the exact rules one click away', () => {
    render(<StrengthSummary strength={strengthFixture} />);
    const plate = screen.getByLabelText('Ratings in figures');
    expect(plate).toHaveTextContent(/Puzzle rating1216Still settling · 2 rated puzzles/);
    expect(plate).toHaveTextContent(/Suggested bot level3From your level: Developing/);
    expect(screen.getByText('+16 over your last 1 rated puzzle.')).toBeInTheDocument();
    expect(screen.getByRole('list', { name: 'Rated puzzles' })).toHaveTextContent('Puzzle 1: solved, 1200 to 1216 (+16)');
    expect(screen.getByRole('heading', { name: 'Stockfish level 3 · No clock' })).toBeInTheDocument();
    expect(screen.getByText('10 games: 5 won, 2 drawn, 3 lost.')).toBeInTheDocument();
    expect(screen.getByText('Your last five (5 games: 3 won, 1 drawn, 1 lost) went better than the five before (5 games: 2 won, 1 drawn, 2 lost).')).toBeInTheDocument();
    expect(screen.getByText(/does not rule out takebacks or outside help/)).toBeInTheDocument();
    for (const jargon of [/Elo/, /K-factor/, /cohort/i, /score 1/, /policy v1/]) {
      expect(document.body.textContent).not.toMatch(jargon);
    }
  });

  it('asks for ten games before comparing results', () => {
    render(<StrengthSummary strength={{ ...strengthFixture, bot_cohorts: [{
      ...strengthFixture.bot_cohorts[0], bot_policy_version: 'v1(unstamped)', sample_size: 2,
      latest: { sample_size: 2, wins: 1, draws: 0, losses: 1 },
      previous: { sample_size: 0, wins: 0, draws: 0, losses: 0 }, trend: 'insufficient_data',
    }] }} />);
    expect(screen.getByRole('heading', { name: 'Stockfish level 3 · No clock' })).toBeInTheDocument();
    expect(screen.getByText('Play ten games at this level and clock to compare your last five with the five before.')).toBeInTheDocument();
  });

  it('keeps results apart by clock and names the bot version only where titles would repeat', () => {
    const cohort = strengthFixture.bot_cohorts[0];
    render(<StrengthSummary strength={{ ...strengthFixture, bot_cohorts: [
      cohort,
      { ...cohort, time_control: { initial_seconds: 180, increment_seconds: 2 } },
      { ...cohort, time_control: { initial_seconds: 90, increment_seconds: 0 } },
      { ...cohort, time_control: { initial_seconds: 300, increment_seconds: 0 } },
      { ...cohort, bot_policy_version: 'v2', time_control: { initial_seconds: 180, increment_seconds: 2 } },
    ] }} />);
    for (const name of ['Stockfish level 3 · No clock', 'Stockfish level 3 · 90 s + 0 s', 'Stockfish level 3 · 5 min + 0 s',
      'Stockfish level 3 · 3 min + 2 s · bot version v1', 'Stockfish level 3 · 3 min + 2 s · bot version v2']) {
      expect(screen.getByRole('heading', { name })).toBeInTheDocument();
    }
    expect(screen.getAllByText('10 games: 5 won, 2 drawn, 3 lost.')).toHaveLength(5);
  });

  it('shows an unset level and empty history without inventing a rating', () => {
    render(<StrengthSummary strength={{ ...strengthFixture, declared_level: null, suggested_bot_level: null,
      puzzle_rating: 1200, puzzle_rated_count: 0, puzzle_events: [], bot_cohorts: [] }} />);
    expect(screen.getByLabelText('Ratings in figures')).toHaveTextContent(/Suggested bot level–Set your level to get one/);
    expect(screen.getByText('Solve a rated puzzle to start your rating.')).toBeInTheDocument();
    expect(screen.getByText('Finish a game against the bot to see your results here.')).toBeInTheDocument();
  });

  it('labels each result with the engine its bot plays with', () => {
    const arasan = { ...strengthFixture.bot_cohorts[0], bot_policy_version: 'uci-elo-v1:arasan:1000:500ms', engine: 'Arasan' };
    render(<StrengthSummary strength={{ ...strengthFixture, bot_cohorts: [strengthFixture.bot_cohorts[0], arasan] }} />);
    expect(screen.getByRole('heading', { name: 'Games against the bot' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Arasan level 3 · No clock' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Stockfish level 3 · No clock' })).toBeInTheDocument();
  });

  it('words a student\'s ratings for their coach', () => {
    render(<StrengthSummary strength={strengthFixture} forCoach />);
    expect(screen.getByLabelText('Ratings in figures')).toHaveTextContent(/From their level: Developing/);
    expect(screen.getByText('+16 over the last 1 rated puzzle.')).toBeInTheDocument();
    expect(screen.getByText(/^The last five \(5 games/)).toBeInTheDocument();
    render(<StrengthSummary strength={{ ...strengthFixture, declared_level: null, suggested_bot_level: null, puzzle_events: [], bot_cohorts: [] }} forCoach />);
    expect(screen.getByText('No level set')).toBeInTheDocument();
    expect(screen.getByText('No rated puzzles yet.')).toBeInTheDocument();
    expect(screen.getByText('No finished games against the bot yet.')).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\byour\b/i);
  });
});
