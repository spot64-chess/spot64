/** The knight's tour S of the Spot64 logo. The colours are set in App.css. */
export function BrandMark() {
  return <svg className="brand-mark" viewBox="0 0 180 180" aria-hidden="true" focusable="false">
    <rect className="brand-mark__tile" x="4" y="4" width="172" height="172" rx="30" />
    <polyline className="brand-mark__tour" points="126,36 90,54 54,72 90,90 126,108 90,126 54,144" />
    <rect className="brand-mark__end" x="112" y="22" width="28" height="28" rx="4" />
    <rect className="brand-mark__end" x="40" y="130" width="28" height="28" rx="4" />
  </svg>;
}
