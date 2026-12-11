import { useCallback, useState } from "react";

import type { TabMode } from "../strums";
import { Button } from "./Button";

export const TAB_MODE_KEY = "guitarvis.tab-mode";

const MODES: Array<[TabMode, string]> = [
  ["strums", "Strums"],
  ["notes", "All notes"],
];

/** The remembered style; a first visit, a value that is not a style, or
 * storage that is off gets Strums. */
function readMode(): TabMode {
  try {
    const stored = localStorage.getItem(TAB_MODE_KEY);
    return stored === "notes" || stored === "strums" ? stored : "strums";
  } catch {
    return "strums";
  }
}

function writeMode(mode: TabMode): void {
  try {
    localStorage.setItem(TAB_MODE_KEY, mode);
  } catch {
    // Storage is off: the choice lasts until the page closes.
  }
}

/** The remembered tab style, and a setter that remembers it. Read once, when
 * the page mounts, so a switch costs one write and no read. */
export function useStoredTabMode(): [TabMode, (mode: TabMode) => void] {
  const [mode, setMode] = useState(readMode);
  const choose = useCallback((next: TabMode) => {
    setMode(next);
    writeMode(next);
  }, []);
  return [mode, choose];
}

/** How the tab draws a strummed passage: as strums, or as every note. */
export function StrumSwitch({ mode, onChange }: { mode: TabMode; onChange: (mode: TabMode) => void }) {
  return (
    <div className="segmented" role="group" aria-label="Tab style">
      {MODES.map(([value, label]) => (
        <Button key={value} pressed={mode === value} onClick={() => onChange(value)}>
          {label}
        </Button>
      ))}
    </div>
  );
}
