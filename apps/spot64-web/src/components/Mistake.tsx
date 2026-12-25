import type { ReactNode } from 'react';

export interface MistakeProps {
  move: string;
  grade?: string;
  sentence?: ReactNode;
  betterMove?: string;
  action?: ReactNode;
}

export function Mistake({ move, grade, sentence, betterMove, action }: MistakeProps) {
  return <div className="mistake">
    <h4>{move}{grade && <> <span>{grade}</span></>}</h4>
    {sentence}
    {betterMove && <p>Better move: <strong>{betterMove}</strong></p>}
    {action}
  </div>;
}
