import { Button } from './Primitives';
import { useId, useState } from 'react';
import { errorWords, technicalText } from '../errorWords';

export function ErrorNotice({ error, action, extra, compact = false }: { error: unknown; action?: string; extra?: string; compact?: boolean }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  if (compact) return <span>{errorWords(error, action)}{extra ? ` ${extra}` : ''}</span>;
  return <span className="error-notice">
    <span>{errorWords(error, action)}{extra ? ` ${extra}` : ''}</span>{' '}
    <Button type="button" className="error-notice__toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen(value => !value)}>Details</Button>
    <span id={id} hidden={!open} className="error-notice__technical">{technicalText(error)}</span>
  </span>;
}

export function errorNotice(error: unknown, action?: string, extra?: string) {
  return <ErrorNotice error={error} action={action} extra={extra} />;
}
