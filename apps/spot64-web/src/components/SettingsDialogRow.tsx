import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Button, Dialog, SettingRow } from './Primitives';

/** Opens a Settings choice without growing or moving the list of settings. */
export function SettingsDialogRow({ id, title, note, action, actionLabel, children, className, onClose }: {
  id: string;
  title: string;
  note?: ReactNode;
  action: ReactNode;
  actionLabel?: string;
  children: ReactNode;
  className?: string;
  onClose?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  useEffect(() => {
    if (!open && restoreFocus.current) {
      restoreFocus.current = false;
      trigger.current?.focus({ preventScroll: true });
    }
  }, [open]);
  return <SettingRow id={id} title={title} note={note} className={className} control={
    <Button ref={trigger} data-settings-open aria-label={actionLabel} aria-haspopup="dialog" onClick={() => {
      restoreFocus.current = true;
      setOpen(true);
    }}>{action}</Button>
  }>
    {open ? <Dialog open title={title} className="settings-dialog" onClose={() => { setOpen(false); onClose?.(); }}>{children}</Dialog> : null}
  </SettingRow>;
}
