import { Button } from "../components/ui";

/**
 * Covers the entire exam when the candidate leaves it — tab switch, window
 * blur, or exiting fullscreen. Nothing is readable behind it, so switching away
 * to look something up and switching back does not leave the paper on screen
 * for a second monitor or a screen recorder.
 *
 * The clock keeps running underneath: this is a deterrent, not a pause.
 */
export function Lockout({ reason, violations, flagged, onReturn }: {
  reason: string; violations: number; flagged: boolean; onReturn: () => void;
}) {
  return (
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-950 p-6"
         role="alertdialog" aria-modal="true" aria-label="Exam paused">
      <div className="max-w-md text-center">
        <div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-amber-500/15 text-2xl text-amber-400">
          !
        </div>
        <h2 className="mt-5 text-xl font-semibold text-white">You left the exam window</h2>
        <p className="mt-2 text-sm text-slate-400">{reason}</p>

        <div className="mt-5 rounded-lg border border-slate-800 bg-slate-900 px-4 py-3 text-sm">
          <p className="text-slate-300">
            This has been recorded. Recorded events:{" "}
            <span className="font-semibold tabular-nums text-white">{violations}</span>
          </p>
          {flagged && (
            <p className="mt-1.5 text-amber-400">
              Your attempt is flagged for review by the invigilator.
            </p>
          )}
          <p className="mt-1.5 text-slate-500">Your time is still running.</p>
        </div>

        <Button size="lg" className="mt-6 w-full" onClick={onReturn} autoFocus>
          Return to exam
        </Button>
      </div>
    </div>
  );
}
