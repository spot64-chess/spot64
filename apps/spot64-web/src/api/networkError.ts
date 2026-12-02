export class NetworkError extends Error {
  readonly desktop: boolean;
  readonly action?: string;
  override readonly cause: TypeError;

  constructor(cause: TypeError, desktop: boolean, action?: string) {
    super('Could not connect to Spot64', { cause });
    this.cause = cause;
    this.desktop = desktop;
    this.action = action;
  }
}

/** Only a TypeError from the fetch promise (not application code) means connectivity failed. */
export function fetchResponse(url: string, options: RequestInit | undefined, desktop: boolean): Promise<Response> {
  const response = options === undefined ? fetch(url) : fetch(url, options);
  return response.catch((cause: unknown) => {
    if (cause instanceof TypeError) throw new NetworkError(cause, desktop);
    throw cause;
  });
}
