import '@testing-library/jest-dom';
import { afterEach } from 'vitest';

// jsdom has HTMLDialogElement but does not implement its native open/close methods.
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
}

// Tests replace scrollIntoView (jsdom has none) with a mock; put the original back so no
// later test in the file sees another test's mock.
const scrollIntoView = Element.prototype.scrollIntoView;
afterEach(() => {
  Element.prototype.scrollIntoView = scrollIntoView;
});
