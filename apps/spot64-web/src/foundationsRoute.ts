export const FOUNDATIONS_ROUTE = '/foundations';

export function foundationsUnitPath(unitId: string, pageId?: string): string {
  const query = new URLSearchParams({ unit: unitId });
  if (pageId !== undefined) query.set('page', pageId);
  return `${FOUNDATIONS_ROUTE}?${query}`;
}

export function foundationsAttemptPath(attemptId: string): string {
  return `${FOUNDATIONS_ROUTE}?${new URLSearchParams({ attempt: attemptId })}`;
}
