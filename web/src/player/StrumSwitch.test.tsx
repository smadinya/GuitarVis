// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useStoredTabMode, StrumSwitch, TAB_MODE_KEY } from "./StrumSwitch";

function Harness() {
  const [mode, setMode] = useStoredTabMode();
  return <StrumSwitch mode={mode} onChange={setMode} />;
}

const pressed = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed");

describe("StrumSwitch", () => {
  afterEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("opens on Strums on a first visit", () => {
    render(<Harness />);
    expect(["Strums", "All notes"].map(pressed)).toEqual(["true", "false"]);
  });

  it("remembers the choice", () => {
    const first = render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "All notes" }));
    expect(localStorage.getItem(TAB_MODE_KEY)).toBe("notes");
    first.unmount();

    const second = render(<Harness />);
    expect(pressed("All notes")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Strums" }));
    expect(localStorage.getItem(TAB_MODE_KEY)).toBe("strums");
    second.unmount();

    render(<Harness />);
    expect(pressed("Strums")).toBe("true");
  });

  it("opens on Strums when the browser's storage throws, and still switches", () => {
    const denied = () => {
      throw new DOMException("denied", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(denied);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(denied);

    render(<Harness />);
    expect(pressed("Strums")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "All notes" }));
    expect(pressed("All notes")).toBe("true");
  });

  it("ignores a stored mode it does not know", () => {
    localStorage.setItem(TAB_MODE_KEY, "chords");

    render(<Harness />);

    expect(pressed("Strums")).toBe("true");
  });

  it("names its group Tab style", () => {
    render(<Harness />);

    expect(screen.getByRole("group", { name: "Tab style" })).toBeTruthy();
  });

  it("keeps a mouse click from taking focus", () => {
    render(<Harness />);
    for (const name of ["Strums", "All notes"]) {
      expect(fireEvent.mouseDown(screen.getByRole("button", { name }))).toBe(false);
    }
  });
});
