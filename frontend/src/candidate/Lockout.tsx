import { Button } from "../components/ui";

const ORDINAL = ["", "1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th", "9th", "10th"];

function minutes(seconds: number): string {
  if (seconds >= 600) return `${Math.ceil(seconds / 60)} min`;
  const m = Math.floor(seconds / 60);
  return `${m}:${String(seconds % 60).padStart(2, "0")}`;
}

/**
 * Covers the entire exam when the candidate leaves it — tab switch, window
 * blur, or exiting fullscreen. Nothing is readable behind it, so switching away
 * to look something up and switching back does not leave the paper on screen
 * for a second monitor or a screen recorder.
 *
 * The clock keeps running underneath: this is a deterrent, not a pause. It says
 * so, along with how many departures are left, because a candidate who does not
 * know the rule cannot follow it — and a silent counter that ends someone's
 * exam without warning is a trap rather than a policy.
 *
 * Stays literally dark in both themes: it is the absence of the exam, and a
 * light one reads as another page rather than as a curtain.
 */
export function Lockout({ reason, violations, flagged, warnAt, autoSubmitAt, remaining, onReturn }: {
  reason: string; violations: number; flagged: boolean;
  warnAt?: number; autoSubmitAt?: number; remaining?: number; onReturn: () => void;
}) {
  const allowance = autoSubmitAt && autoSubmitAt > 0 ? autoSubmitAt : 0;
  const left = allowance ? Math.max(0, allowance - violations) : 0;
  const escalating = allowance > 0 || (warnAt ? violations >= warnAt : false);

  return (
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-950 p-6"
         role="alertdialog" aria-modal="true" aria-label="The exam is hidden">
      <div className="w-full max-w-md text-center">
        <h2 className="text-2xl font-semibold text-white">The exam is hidden</h2>

        <p className="mt-3 text-sm text-slate-400">
          {reason}{violations > 1 && ` This is your ${ORDINAL[violations] ?? `${violations}th`} time.`}
        </p>
        <p className="mt-1 text-sm text-slate-400">
          Your answers are safe.
          {remaining !== undefined && ` The clock is still running: ${minutes(remaining)} left.`}
        </p>

        {allowance > 0 && (
          <div className="mt-5">
            <p className="rounded-lg border border-amber-400/60 bg-amber-400/10 px-4 py-2.5 text-sm text-amber-300">
              {left === 0
                ? "Your exam is being submitted automatically."
                : left === 1
                  ? "One more and your exam will be submitted automatically."
                  : `${left} more and your exam will be submitted automatically.`}
            </p>
            {/* Shape, not just colour: the used squares are filled, the rest
                outlined, so the count reads without relying on hue. */}
            <div className="mt-3 flex justify-center gap-1.5" aria-hidden>
              {Array.from({ length: allowance }, (_, i) => (
                <span key={i}
                      className={`h-5 w-5 rounded ${i < violations
                        ? "bg-amber-400"
                        : "border border-slate-600"}`} />
              ))}
            </div>
          </div>
        )}

        {!escalating && (
          <p className="mt-5 text-xs text-slate-500">
            Violation {violations} · recorded {new Date().toLocaleTimeString([], { hour12: false })}
          </p>
        )}

        {flagged && (
          <p className="mt-4 text-sm text-amber-400">
            Your attempt is flagged for review by the invigilator.
          </p>
        )}

        <Button size="lg" className="mt-6 w-full" onClick={onReturn} autoFocus>
          Return to exam
        </Button>
      </div>
    </div>
  );
}
