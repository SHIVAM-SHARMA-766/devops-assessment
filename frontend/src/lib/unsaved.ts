import { useEffect } from "react";

/**
 * Warn before the tab is closed or reloaded with unsaved work.
 *
 * This reaches only the browser's own "Leave site?" dialog — it cannot reword
 * or style it, and it does not catch in-app navigation (a Cancel button owns
 * that, usually paired with a confirm). It exists so a reflexive Ctrl-R or a
 * closed tab does not quietly throw away a long, half-written form.
 */
export function useUnsavedGuard(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      // Required by older browsers to actually show the prompt.
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);
}
