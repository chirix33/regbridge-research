import { useCallback, useState } from "react";

/**
 * Per-item "done" ticks for working through a long result. Stored in this browser's localStorage only,
 * one list per document (or stored analysis) and model; nothing is sent to the server.
 */
export function doneStorageKey(id: string, model: string): string {
  return `regbridge:done:${id}:${model}`;
}

function read(key: string | null): Set<string> {
  if (!key) return new Set();
  try {
    const raw = globalThis.localStorage?.getItem(key);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(parsed) ? parsed.filter((entry): entry is string => typeof entry === "string") : []);
  } catch {
    return new Set();
  }
}

function write(key: string | null, done: ReadonlySet<string>) {
  if (!key) return;
  try {
    if (done.size) globalThis.localStorage?.setItem(key, JSON.stringify([...done]));
    else globalThis.localStorage?.removeItem(key);
  } catch {
    // Storage full or blocked: the ticks still work for this page view.
  }
}

export interface DoneItems {
  done: ReadonlySet<string>;
  toggle: (key: string) => void;
}

export function useDoneItems(storageKey: string | null): DoneItems {
  const [state, setState] = useState(() => ({ key: storageKey, done: read(storageKey) }));
  // A new document or model has its own list.
  if (state.key !== storageKey) setState({ key: storageKey, done: read(storageKey) });

  const toggle = useCallback(
    (key: string) => {
      setState((current) => {
        const next = new Set(current.done);
        if (next.has(key)) next.delete(key);
        else next.add(key);
        write(current.key, next);
        return { key: current.key, done: next };
      });
    },
    [],
  );
  return { done: state.done, toggle };
}
