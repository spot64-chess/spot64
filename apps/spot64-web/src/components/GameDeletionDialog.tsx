import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useRef, useState } from 'react';
import type { GameDeletionRead } from '../api/types';
import { Button, Dialog, StatusLine } from './Primitives';

interface Props {
  title: string;
  description: string;
  onDelete: () => Promise<GameDeletionRead>;
  onDeleted: (result: GameDeletionRead) => void;
  onClose: () => void;
}

export function GameDeletionDialog({ title, description, onDelete, onDeleted, onClose }: Props) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  const locked = useRef(false);

  async function confirm() {
    if (locked.current) return;
    locked.current = true;
    setPending(true);
    setError(null);
    let result: GameDeletionRead;
    try {
      result = await onDelete();
    } catch (cause) {
      setError(errorNotice(cause, 'delete your games'));
      setPending(false);
      locked.current = false;
      return;
    }
    onDeleted(result);
  }
  const cancel = () => { if (!locked.current) onClose(); };
  return <Dialog open title={title} description={description} onClose={cancel} closeDisabled={pending} aria-busy={pending}>
    <p>The games go for good, with their reviews, lessons and practice results.</p>
    <Button variant="primary" disabled={pending} onClick={() => void confirm()}>{pending ? 'Deleting…' : 'Permanently delete'}</Button>
    <Button disabled={pending} onClick={cancel}>Cancel</Button>
    {error ? <StatusLine kind="error">{error}</StatusLine> : null}
  </Dialog>;
}
