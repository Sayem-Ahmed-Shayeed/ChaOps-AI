// One command sent to the API from a button: busy while it runs, then a short "done" line or the API's error.

import { useState } from "react";

export function useCommand() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<string | null>(null);

  const send = async (call: () => Promise<unknown>, doneText: string): Promise<boolean> => {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await call();
      setDone(doneText);
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  };

  return { busy, error, done, send, setError };
}

/** Roles the API accepts for confirming a cause, approving, running and closing (OPERATORS in api/identity.py). */
export const OPERATOR_ROLES = ["sre", "platform_engineer"];
