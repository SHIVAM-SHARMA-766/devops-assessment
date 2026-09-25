import { useEffect, useRef, useState } from "react";

/**
 * Tags as chips, with suggestions from the tags already in the bank.
 *
 * Suggesting what exists is the whole point: free-form tags are only useful if
 * people converge on the same words, and a plain text box guarantees they will
 * not — "k8s", "kubernetes" and "Kubernetes " become three tags that never
 * match each other.
 */
export function TagInput({ value, onChange, suggestions = [] }: {
  value: string[];
  onChange: (tags: string[]) => void;
  suggestions?: { tag: string; count: number }[];
}) {
  const [draft, setDraft] = useState("");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, []);

  const add = (raw: string) => {
    const tag = raw.trim().toLowerCase();
    if (!tag || value.includes(tag)) { setDraft(""); return; }
    onChange([...value, tag]);
    setDraft("");
  };

  const remove = (tag: string) => onChange(value.filter((t) => t !== tag));

  const matches = suggestions
    .filter((s) => !value.includes(s.tag))
    .filter((s) => !draft.trim() || s.tag.includes(draft.trim().toLowerCase()))
    .slice(0, 8);

  return (
    <div ref={box} className="relative">
      <div className="flex min-h-[42px] flex-wrap items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2 py-1.5 focus-within:border-brand-500 focus-within:ring-2 focus-within:ring-brand-100">
        {value.map((tag) => (
          <span key={tag}
                className="inline-flex items-center gap-1 rounded-md bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700 ring-1 ring-inset ring-brand-200">
            {tag}
            <button type="button" aria-label={`Remove ${tag}`} onClick={() => remove(tag)}
                    className="text-brand-400 hover:text-brand-700">✕</button>
          </span>
        ))}
        <input
          className="min-w-[8rem] flex-1 border-0 p-0.5 text-sm outline-none placeholder:text-slate-400"
          value={draft}
          placeholder={value.length ? "Add another…" : "linux, permissions, chmod…"}
          onChange={(e) => { setDraft(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(draft); }
            // Backspace on an empty box removes the last chip, as every tag
            // field people have used before does.
            if (e.key === "Backspace" && !draft && value.length) remove(value[value.length - 1]);
          }}
          onBlur={() => draft.trim() && add(draft)}
        />
      </div>

      {open && matches.length > 0 && (
        <ul className="absolute z-20 mt-1 max-h-52 w-full overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-lg">
          {matches.map((s) => (
            <li key={s.tag}>
              <button type="button" onMouseDown={(e) => { e.preventDefault(); add(s.tag); }}
                      className="flex w-full items-center justify-between px-3 py-1.5 text-left text-sm hover:bg-slate-50">
                <span>{s.tag}</span>
                <span className="text-xs text-slate-400">{s.count}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
