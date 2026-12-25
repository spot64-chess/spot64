import { useEffect, useId, useRef, useState } from 'react';
import type { ComponentPropsWithRef, ComponentPropsWithoutRef, HTMLAttributes, ReactNode } from 'react';
import { Icon } from './Icon';
import './Primitives.css';

export type ButtonProps = ComponentPropsWithRef<'button'> & {
  variant?: 'primary' | 'secondary';
  iconOnly?: boolean;
};

export function Button({ variant = 'secondary', iconOnly = false, className = '', type = 'button', title, ...props }: ButtonProps) {
  return <button {...props} type={type} title={title ?? (iconOnly ? props['aria-label'] : undefined)} className={`btn btn--${variant}${iconOnly ? ' btn--icon' : ''}${className ? ` ${className}` : ''}`} />;
}

export interface MenuAction {
  label: string;
  onSelect: () => void;
  disabled?: boolean;
}

export function Menu({ label, actions }: { label: string; actions: readonly MenuAction[] }) {
  const id = useId();
  const anchor = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [initial, openAt] = useState<number | null>(null);
  const close = (returnFocus: boolean) => {
    openAt(null);
    if (returnFocus) trigger.current?.focus({ preventScroll: true });
  };
  useEffect(() => {
    if (initial === null) return;
    list.current?.querySelector<HTMLButtonElement>(initial === -1 ? 'button:last-child' : 'button')?.focus({ preventScroll: true });
    const outside = (event: PointerEvent) => {
      if (event.target instanceof Node && !anchor.current?.contains(event.target)) openAt(null);
    };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [initial]);
  return <div ref={anchor} className="ui-menu" onBlur={event => {
    if (initial !== null && !event.currentTarget.contains(event.relatedTarget)) close(false);
  }}>
    <Button ref={trigger} className="ui-menu__toggle" iconOnly aria-label={label} aria-haspopup="menu" aria-controls={initial !== null ? id : undefined}
      aria-expanded={initial !== null} onClick={() => initial === null ? openAt(0) : close(true)}
      onKeyDown={event => {
        if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
        event.preventDefault();
        if (initial === null) openAt(event.key === 'ArrowUp' ? -1 : 0);
        else list.current?.querySelector<HTMLButtonElement>(event.key === 'ArrowUp' ? 'button:last-child' : 'button')?.focus();
      }}><span aria-hidden="true">⋯</span></Button>
    {initial !== null && <div ref={list} id={id} className="ui-menu__items" role="menu" aria-label={label} onKeyDown={event => {
      if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(true); return; }
      const items = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="menuitem"]'));
      const at = items.findIndex(item => item === event.target);
      const last = items.length - 1;
      const next = event.key === 'ArrowDown' ? (at + 1) % items.length
        : event.key === 'ArrowUp' ? (at <= 0 ? last : at - 1)
        : event.key === 'Home' ? 0 : event.key === 'End' ? last : -1;
      if (next < 0) return;
      event.preventDefault();
      items[next]?.focus();
    }}>
      {actions.map(action => <button key={action.label} type="button" role="menuitem" tabIndex={-1}
        aria-disabled={action.disabled || undefined} onClick={() => {
          if (action.disabled) return;
          close(true);
          action.onSelect();
        }}>{action.label}</button>)}
    </div>}
  </div>;
}

export type PanelProps = Omit<HTMLAttributes<HTMLElement>, 'title'> & {
  title?: ReactNode;
  children: ReactNode;
};

export function Panel({ title, children, className = '', ...props }: PanelProps) {
  const titleId = useId();
  return (
    <section {...props} aria-labelledby={props['aria-labelledby'] ?? (title ? titleId : undefined)} className={`ui-panel ${className}`}>
      {title ? <h2 id={titleId}>{title}</h2> : null}
      {children}
    </section>
  );
}

type SettingRowProps = Omit<HTMLAttributes<HTMLElement>, 'title'> & {
  title: string;
  note?: ReactNode;
  control?: ReactNode;
};

/** One setting: name and note on the left, its control on the right. */
export function SettingRow({ title, note, control, children, className = '', ...props }: SettingRowProps) {
  const titleId = useId();
  return <div tabIndex={-1} {...props} role="group" aria-labelledby={titleId} className={`ui-setting-row ${className}`}>
    <div className="ui-setting-row__name">
      <h3 id={titleId}>{title}</h3>
      {note == null ? null : <div className="ui-setting-row__note">{note}</div>}
    </div>
    {control == null ? null : <div className="ui-setting-row__control">{control}</div>}
    {children}
  </div>;
}

export type FieldProps = ComponentPropsWithRef<'input'> & {
  label: string;
  hint?: ReactNode;
  error?: string;
};

export function Field({ label, hint, error, id, ...props }: FieldProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const hintId = `${inputId}-hint`;
  const errorId = `${inputId}-error`;
  const describedBy = [props['aria-describedby'], hint ? hintId : undefined, error ? errorId : undefined].filter(Boolean).join(' ') || undefined;
  return (
    <div className="ui-field">
      <label htmlFor={inputId}>{label}</label>
      <input {...props} id={inputId} aria-describedby={describedBy} aria-invalid={error ? true : props['aria-invalid']} />
      {hint ? <p id={hintId}>{hint}</p> : null}
      {error ? <p id={errorId} role="alert">{error}</p> : null}
    </div>
  );
}

export interface SegmentedOption<Value extends string> {
  value: Value;
  label: string;
  disabled?: boolean;
  /** A thumbnail replaces the visible label; its name remains available to the player. */
  preview?: ReactNode;
}

export interface SegmentedControlProps<Value extends string> {
  label: string;
  value: Value;
  options: readonly SegmentedOption<Value>[];
  onChange: (value: Value) => void;
  className?: string;
  describedBy?: string;
  disabled?: boolean;
}

export function SegmentedControl<Value extends string>({ label, value, options, onChange, className, describedBy, disabled }: SegmentedControlProps<Value>) {
  const name = useId();
  return (
    <fieldset className={className ? `ui-segmented ${className}` : 'ui-segmented'} aria-describedby={describedBy} disabled={disabled}>
      <legend>{label}</legend>
      <div className="ui-segmented__options">
        {options.map((option) => (
          <label key={option.value} title={option.preview ? option.label : undefined}>
            <input
              type="radio"
              name={name}
              aria-label={option.preview ? option.label : undefined}
              value={option.value}
              checked={value === option.value}
              disabled={option.disabled}
              onChange={() => onChange(option.value)}
            />
            {option.preview ?? <span>{option.label}</span>}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export interface ProgressBarProps {
  label: string;
  value?: number;
  max?: number;
  valueText?: string;
}

export function ProgressBar({ label, value, max = 100, valueText }: ProgressBarProps) {
  const id = useId();
  const limit = Number.isFinite(max) && max > 0 ? max : 100;
  const current = value !== undefined && Number.isFinite(value) ? Math.min(limit, Math.max(0, value)) : undefined;
  const description = valueText ?? (current === undefined ? 'In progress' : `${Math.round(current / limit * 100)}%`);
  return (
    <div className="ui-progress">
      <div className="ui-progress__label">
        <label id={`${id}-label`} htmlFor={id}>{label}</label>
        <span aria-hidden="true">{description}</span>
      </div>
      <progress id={id} aria-labelledby={`${id}-label`} max={limit} value={current} aria-valuetext={description}>{description}</progress>
    </div>
  );
}

export type StatusLineProps = ComponentPropsWithRef<'p'> & {
  kind?: 'status' | 'error';
};

export function StatusLine({ kind = 'status', children, className = '', ...props }: StatusLineProps) {
  return (
    <p {...props} className={`ui-status ${className}`} role={kind === 'error' ? 'alert' : 'status'} aria-atomic="true">
      {kind === 'error' ? <strong>Error: </strong> : null}{children}
    </p>
  );
}

export type DialogProps = Omit<ComponentPropsWithoutRef<'dialog'>, 'open' | 'onClose' | 'onCancel' | 'title'> & {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  closeDisabled?: boolean;
};

export function Dialog({ open, onClose, title, description, closeDisabled = false, children, className = '', ...props }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const descriptionId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog
      {...props}
      ref={ref}
      className={`ui-dialog ${className}`}
      aria-labelledby={titleId}
      aria-describedby={description ? descriptionId : undefined}
      onClose={() => { if (open) onClose(); }}
      onCancel={(event) => {
        event.preventDefault();
        if (!closeDisabled) onClose();
      }}
    >
      <header className="ui-dialog__header">
        <h2 id={titleId}>{title}</h2>
        <Button iconOnly onClick={onClose} aria-label="Close dialog" disabled={closeDisabled}><Icon name="close" /></Button>
      </header>
      {description ? <p id={descriptionId}>{description}</p> : null}
      {children}
    </dialog>
  );
}

export type ListRowProps = HTMLAttributes<HTMLLIElement> & {
  label: ReactNode;
  description?: ReactNode;
  trailing?: ReactNode;
};

export function ListRow({ label, description, trailing, className = '', children, ...props }: ListRowProps) {
  return (
    <li {...props} className={`ui-list-row ${className}`}>
      <div className="ui-list-row__content">
        <div>{label}</div>
        {description ? <p>{description}</p> : null}
        {children}
      </div>
      {trailing ? <div className="ui-list-row__trailing">{trailing}</div> : null}
    </li>
  );
}

/** A thin bar that appears when a wait passes a second. Only a screen reader gets the words. */
export function LoadingLine({ children, ...props }: Omit<ComponentPropsWithRef<'p'>, 'className' | 'role'>) {
  return <p {...props} className="ui-loading" role="status"><span className="visually-hidden">{children}</span></p>;
}

export interface EmptyStateProps {
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
}

export function EmptyState({ title, children, action }: EmptyStateProps) {
  const id = useId();
  return (
    <section className="ui-empty" aria-labelledby={id}>
      <div className="ui-empty__text">
        <h2 id={id}>{title}</h2>
        {children ? <div>{children}</div> : null}
        {action ? <div className="ui-empty__action">{action}</div> : null}
      </div>
    </section>
  );
}
