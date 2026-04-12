/**
 * Tests for useKeyboardShortcut hook
 *
 * Comprehensive test suite covering:
 * - Basic keyboard shortcuts
 * - Modifier key combinations
 * - Enable/disable functionality
 * - Common shortcuts helper
 * - Event cleanup
 */

import { renderHook } from "@testing-library/react";
import {
  useKeyboardShortcut,
  useCommonShortcuts,
} from "../useKeyboardShortcut";

describe("useKeyboardShortcut", () => {
  let callback: jest.Mock;

  beforeEach(() => {
    callback = jest.fn();
  });

  afterEach(() => {
    jest.clearAllMocks();
  });

  describe("Basic Functionality", () => {
    it("should call callback when matching key is pressed", () => {
      renderHook(() => useKeyboardShortcut({ key: "a" }, callback));

      const event = new KeyboardEvent("keydown", { key: "a" });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should not call callback when different key is pressed", () => {
      renderHook(() => useKeyboardShortcut({ key: "a" }, callback));

      const event = new KeyboardEvent("keydown", { key: "b" });
      window.dispatchEvent(event);

      expect(callback).not.toHaveBeenCalled();
    });

    it("should be case insensitive for key matching", () => {
      renderHook(() => useKeyboardShortcut({ key: "A" }, callback));

      const event1 = new KeyboardEvent("keydown", { key: "a" });
      window.dispatchEvent(event1);

      const event2 = new KeyboardEvent("keydown", { key: "A" });
      window.dispatchEvent(event2);

      expect(callback).toHaveBeenCalledTimes(2);
    });
  });

  describe("Modifier Keys", () => {
    it("should call callback when Ctrl+key is pressed", () => {
      renderHook(() => useKeyboardShortcut({ key: "s", ctrl: true }, callback));

      const event = new KeyboardEvent("keydown", { key: "s", ctrlKey: true });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should call callback when Meta+key is pressed (Mac Cmd)", () => {
      renderHook(() => useKeyboardShortcut({ key: "s", ctrl: true }, callback));

      const event = new KeyboardEvent("keydown", { key: "s", metaKey: true });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should call callback when Shift+key is pressed", () => {
      renderHook(() =>
        useKeyboardShortcut({ key: "a", shift: true }, callback),
      );

      const event = new KeyboardEvent("keydown", { key: "a", shiftKey: true });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should call callback when Alt+key is pressed", () => {
      renderHook(() => useKeyboardShortcut({ key: "a", alt: true }, callback));

      const event = new KeyboardEvent("keydown", { key: "a", altKey: true });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should not call callback when modifier is missing", () => {
      renderHook(() => useKeyboardShortcut({ key: "s", ctrl: true }, callback));

      const event = new KeyboardEvent("keydown", { key: "s" });
      window.dispatchEvent(event);

      expect(callback).not.toHaveBeenCalled();
    });

    it("should not call callback when extra modifier is pressed", () => {
      renderHook(() => useKeyboardShortcut({ key: "s", ctrl: true }, callback));

      const event = new KeyboardEvent("keydown", {
        key: "s",
        ctrlKey: true,
        shiftKey: true,
      });
      window.dispatchEvent(event);

      expect(callback).not.toHaveBeenCalled();
    });
  });

  describe("Multiple Modifiers", () => {
    it("should handle Ctrl+Shift+key combination", () => {
      renderHook(() =>
        useKeyboardShortcut({ key: "s", ctrl: true, shift: true }, callback),
      );

      const event = new KeyboardEvent("keydown", {
        key: "s",
        ctrlKey: true,
        shiftKey: true,
      });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should handle Ctrl+Alt+key combination", () => {
      renderHook(() =>
        useKeyboardShortcut({ key: "a", ctrl: true, alt: true }, callback),
      );

      const event = new KeyboardEvent("keydown", {
        key: "a",
        ctrlKey: true,
        altKey: true,
      });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should handle Ctrl+Shift+Alt+key combination", () => {
      renderHook(() =>
        useKeyboardShortcut(
          { key: "x", ctrl: true, shift: true, alt: true },
          callback,
        ),
      );

      const event = new KeyboardEvent("keydown", {
        key: "x",
        ctrlKey: true,
        shiftKey: true,
        altKey: true,
      });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });
  });

  describe("Special Keys", () => {
    it("should handle Escape key", () => {
      renderHook(() => useKeyboardShortcut({ key: "Escape" }, callback));

      const event = new KeyboardEvent("keydown", { key: "Escape" });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should handle Enter key", () => {
      renderHook(() => useKeyboardShortcut({ key: "Enter" }, callback));

      const event = new KeyboardEvent("keydown", { key: "Enter" });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should handle Ctrl+Enter combination", () => {
      renderHook(() =>
        useKeyboardShortcut({ key: "Enter", ctrl: true }, callback),
      );

      const event = new KeyboardEvent("keydown", {
        key: "Enter",
        ctrlKey: true,
      });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should handle Tab key", () => {
      renderHook(() => useKeyboardShortcut({ key: "Tab" }, callback));

      const event = new KeyboardEvent("keydown", { key: "Tab" });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });
  });

  describe("preventDefault Option", () => {
    it("should prevent default behavior by default", () => {
      renderHook(() => useKeyboardShortcut({ key: "s", ctrl: true }, callback));

      const event = new KeyboardEvent("keydown", { key: "s", ctrlKey: true });
      const preventDefaultSpy = jest.spyOn(event, "preventDefault");

      window.dispatchEvent(event);

      expect(preventDefaultSpy).toHaveBeenCalled();
      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should not prevent default when preventDefault is false", () => {
      renderHook(() =>
        useKeyboardShortcut(
          { key: "s", ctrl: true, preventDefault: false },
          callback,
        ),
      );

      const event = new KeyboardEvent("keydown", { key: "s", ctrlKey: true });
      const preventDefaultSpy = jest.spyOn(event, "preventDefault");

      window.dispatchEvent(event);

      expect(preventDefaultSpy).not.toHaveBeenCalled();
      expect(callback).toHaveBeenCalledTimes(1);
    });
  });

  describe("Enable/Disable", () => {
    it("should call callback when enabled is true", () => {
      renderHook(() => useKeyboardShortcut({ key: "a" }, callback, true));

      const event = new KeyboardEvent("keydown", { key: "a" });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should not call callback when enabled is false", () => {
      renderHook(() => useKeyboardShortcut({ key: "a" }, callback, false));

      const event = new KeyboardEvent("keydown", { key: "a" });
      window.dispatchEvent(event);

      expect(callback).not.toHaveBeenCalled();
    });

    it("should enable by default when enabled parameter is omitted", () => {
      renderHook(() => useKeyboardShortcut({ key: "a" }, callback));

      const event = new KeyboardEvent("keydown", { key: "a" });
      window.dispatchEvent(event);

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it("should update when enabled changes from false to true", () => {
      const { rerender } = renderHook(
        ({ enabled }) => useKeyboardShortcut({ key: "a" }, callback, enabled),
        { initialProps: { enabled: false } },
      );

      const event = new KeyboardEvent("keydown", { key: "a" });
      window.dispatchEvent(event);
      expect(callback).not.toHaveBeenCalled();

      rerender({ enabled: true });
      window.dispatchEvent(event);
      expect(callback).toHaveBeenCalledTimes(1);
    });
  });

  describe("Cleanup", () => {
    it("should remove event listener on unmount", () => {
      const { unmount } = renderHook(() =>
        useKeyboardShortcut({ key: "a" }, callback),
      );

      unmount();

      const event = new KeyboardEvent("keydown", { key: "a" });
      window.dispatchEvent(event);

      expect(callback).not.toHaveBeenCalled();
    });

    it("should update listener when options change", () => {
      const { rerender } = renderHook(
        ({ key }) => useKeyboardShortcut({ key }, callback),
        { initialProps: { key: "a" } },
      );

      const event1 = new KeyboardEvent("keydown", { key: "a" });
      window.dispatchEvent(event1);
      expect(callback).toHaveBeenCalledTimes(1);

      rerender({ key: "b" });

      const event2 = new KeyboardEvent("keydown", { key: "a" });
      window.dispatchEvent(event2);
      expect(callback).toHaveBeenCalledTimes(1); // Should not increase

      const event3 = new KeyboardEvent("keydown", { key: "b" });
      window.dispatchEvent(event3);
      expect(callback).toHaveBeenCalledTimes(2); // Should increase
    });
  });
});

describe("useCommonShortcuts", () => {
  let onCopy: jest.Mock;
  let onSave: jest.Mock;
  let onEscape: jest.Mock;
  let onEnter: jest.Mock;

  beforeEach(() => {
    onCopy = jest.fn();
    onSave = jest.fn();
    onEscape = jest.fn();
    onEnter = jest.fn();
  });

  afterEach(() => {
    jest.clearAllMocks();
  });

  it("should handle Ctrl+C for copy", () => {
    renderHook(() => useCommonShortcuts({ onCopy }));

    const event = new KeyboardEvent("keydown", { key: "c", ctrlKey: true });
    window.dispatchEvent(event);

    expect(onCopy).toHaveBeenCalledTimes(1);
  });

  it("should handle Ctrl+S for save", () => {
    renderHook(() => useCommonShortcuts({ onSave }));

    const event = new KeyboardEvent("keydown", { key: "s", ctrlKey: true });
    window.dispatchEvent(event);

    expect(onSave).toHaveBeenCalledTimes(1);
  });

  it("should handle Escape key", () => {
    renderHook(() => useCommonShortcuts({ onEscape }));

    const event = new KeyboardEvent("keydown", { key: "Escape" });
    window.dispatchEvent(event);

    expect(onEscape).toHaveBeenCalledTimes(1);
  });

  it("should handle Ctrl+Enter", () => {
    renderHook(() => useCommonShortcuts({ onEnter }));

    const event = new KeyboardEvent("keydown", { key: "Enter", ctrlKey: true });
    window.dispatchEvent(event);

    expect(onEnter).toHaveBeenCalledTimes(1);
  });

  it("should handle multiple shortcuts simultaneously", () => {
    renderHook(() => useCommonShortcuts({ onCopy, onSave, onEscape, onEnter }));

    const copyEvent = new KeyboardEvent("keydown", { key: "c", ctrlKey: true });
    window.dispatchEvent(copyEvent);
    expect(onCopy).toHaveBeenCalledTimes(1);

    const saveEvent = new KeyboardEvent("keydown", { key: "s", ctrlKey: true });
    window.dispatchEvent(saveEvent);
    expect(onSave).toHaveBeenCalledTimes(1);

    const escapeEvent = new KeyboardEvent("keydown", { key: "Escape" });
    window.dispatchEvent(escapeEvent);
    expect(onEscape).toHaveBeenCalledTimes(1);

    const enterEvent = new KeyboardEvent("keydown", {
      key: "Enter",
      ctrlKey: true,
    });
    window.dispatchEvent(enterEvent);
    expect(onEnter).toHaveBeenCalledTimes(1);
  });

  it("should not register shortcuts for undefined callbacks", () => {
    renderHook(() => useCommonShortcuts({ onCopy }));

    const saveEvent = new KeyboardEvent("keydown", { key: "s", ctrlKey: true });
    window.dispatchEvent(saveEvent);

    expect(onSave).not.toHaveBeenCalled();
  });

  it("should work with empty shortcuts object", () => {
    expect(() => {
      renderHook(() => useCommonShortcuts({}));
    }).not.toThrow();
  });

  it("should cleanup all shortcuts on unmount", () => {
    const { unmount } = renderHook(() =>
      useCommonShortcuts({ onCopy, onSave, onEscape, onEnter }),
    );

    unmount();

    const copyEvent = new KeyboardEvent("keydown", { key: "c", ctrlKey: true });
    window.dispatchEvent(copyEvent);
    expect(onCopy).not.toHaveBeenCalled();

    const saveEvent = new KeyboardEvent("keydown", { key: "s", ctrlKey: true });
    window.dispatchEvent(saveEvent);
    expect(onSave).not.toHaveBeenCalled();
  });
});
