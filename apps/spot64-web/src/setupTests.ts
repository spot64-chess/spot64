import '@testing-library/jest-dom';

// jsdom has HTMLDialogElement but does not implement its native open/close methods.
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
}
