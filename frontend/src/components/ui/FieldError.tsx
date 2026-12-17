import React from 'react';

/** Inline per-field validation message, linked to its input by id. */
export const FieldError: React.FC<{ id: string; message?: string | null }> = ({ id, message }) =>
  message ? (
    <p id={id} role="alert" className="mt-1 text-[11px] text-rose-600">
      {message}
    </p>
  ) : null;
