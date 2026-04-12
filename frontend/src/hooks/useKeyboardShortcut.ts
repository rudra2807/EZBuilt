/**
 * Keyboard Shortcut Hook
 *
 * Handles keyboard shortcuts with modifier keys
 */

import { useEffect } from "react";

interface ShortcutOptions {
  key: string;
  ctrl?: boolean;
  meta?: boolean; // Cmd on Mac
  shift?: boolean;
  alt?: boolean;
  preventDefault?: boolean;
}

export function useKeyboardShortcut(
  options: ShortcutOptions,
  callback: () => void,
  enabled: boolean = true,
) {
  useEffect(() => {
    if (!enabled) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      const {
        key,
        ctrl = false,
        meta = false,
        shift = false,
        alt = false,
        preventDefault = true,
      } = options;

      // Check if all modifiers match
      const ctrlMatch = ctrl
        ? event.ctrlKey || event.metaKey
        : !event.ctrlKey && !event.metaKey;
      const metaMatch = meta ? event.metaKey : !event.metaKey;
      const shiftMatch = shift ? event.shiftKey : !event.shiftKey;
      const altMatch = alt ? event.altKey : !event.altKey;
      const keyMatch = event.key.toLowerCase() === key.toLowerCase();

      if (keyMatch && ctrlMatch && shiftMatch && altMatch) {
        if (preventDefault) {
          event.preventDefault();
        }
        callback();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [options, callback, enabled]);
}

/**
 * Common keyboard shortcuts
 */
export function useCommonShortcuts(shortcuts: {
  onCopy?: () => void;
  onSave?: () => void;
  onEscape?: () => void;
  onEnter?: () => void;
}) {
  // Ctrl/Cmd + C for copy
  useKeyboardShortcut(
    { key: "c", ctrl: true },
    () => shortcuts.onCopy?.(),
    !!shortcuts.onCopy,
  );

  // Ctrl/Cmd + S for save
  useKeyboardShortcut(
    { key: "s", ctrl: true },
    () => shortcuts.onSave?.(),
    !!shortcuts.onSave,
  );

  // Escape key
  useKeyboardShortcut(
    { key: "Escape" },
    () => shortcuts.onEscape?.(),
    !!shortcuts.onEscape,
  );

  // Ctrl/Cmd + Enter
  useKeyboardShortcut(
    { key: "Enter", ctrl: true },
    () => shortcuts.onEnter?.(),
    !!shortcuts.onEnter,
  );
}
