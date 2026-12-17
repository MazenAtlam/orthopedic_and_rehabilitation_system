export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL || '/api/v1';
/** Development mailbox (emails kept by the backend when no SMTP server is set). */
export const SHOW_DEV_MAILBOX: boolean =
  import.meta.env.DEV || import.meta.env.VITE_SHOW_DEV_MAILBOX === 'true';
