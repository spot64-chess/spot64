import { relative } from 'node:path';
import type { FullResult, Reporter, TestCase, TestResult, TestStep } from '@playwright/test/reporter';

/** Names what was running when a run hits its time limit; the list reporter only counts it as "did not run". */
export default class StalledReporter implements Reporter {
  readonly #running = new Map<TestCase, TestResult>();
  #finished = 'the start of the run';

  printsToStdio(): boolean { return false; }

  onTestBegin(test: TestCase, result: TestResult): void { this.#running.set(test, result); }

  onTestEnd(test: TestCase, result: TestResult): void {
    // The time limit interrupts the test that was running, before onEnd.
    if (result.status === 'interrupted') return;
    this.#running.delete(test);
    this.#finished = name(test);
  }

  onEnd({ status }: FullResult): void {
    if (status !== 'timedout') return;
    if (this.#running.size === 0) console.error(`Stalled outside any test, after: ${this.#finished}`);
    for (const [test, result] of this.#running) {
      const seconds = Math.round((Date.now() - result.startTime.getTime()) / 1000);
      console.error(`Stalled in: ${name(test)} (started ${seconds} s ago)`);
      for (const step of openSteps(result.steps)) console.error(`  in step: ${step}`);
    }
  }
}

const name = (test: TestCase) => test.titlePath().filter(Boolean).join(' › ');

/** The steps that began and did not end, outermost first. */
function openSteps(steps: TestStep[]): string[] {
  const step = steps.findLast(({ duration }) => duration < 0);
  if (!step) return [];
  const at = step.location ? ` (${relative(process.cwd(), step.location.file)}:${step.location.line})` : '';
  return [step.title + at, ...openSteps(step.steps)];
}
