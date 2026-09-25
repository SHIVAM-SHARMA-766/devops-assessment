import { useState } from "react";
import { api } from "../lib/api";
import { Button, Field, Icon, Spinner } from "./ui";

export interface FormFieldDef {
  key: string; label: string; help_text: string; type: string;
  required: boolean; options: string[];
}

/**
 * One registration form, rendered from its definition.
 *
 * Used twice: by the candidate filling it in, and by the admin writing it, so
 * what is being designed and what will be answered cannot drift apart. In
 * preview it is inert — an author clicking a box should not wonder whether
 * they just answered their own question.
 */
export function FormFields({ fields, values, onChange, examCode, preview, disabled }: {
  fields: FormFieldDef[];
  values: Record<string, any>;
  onChange: (key: string, value: any) => void;
  examCode?: string;
  preview?: boolean;
  disabled?: boolean;
}) {
  return (
    <div className="space-y-4">
      {fields.map((f) => {
        const value = values[f.key];
        const label = `${f.label}${f.required ? "" : " (optional)"}`;

        if (f.type === "checkbox") {
          return (
            <label key={f.key} className="flex cursor-pointer items-start gap-2.5 text-sm text-ink">
              <input type="checkbox" className="mt-0.5 h-4 w-4 accent-accent"
                     checked={!!value} disabled={disabled}
                     onChange={(e) => onChange(f.key, e.target.checked)} />
              <span>
                {f.label}{f.required && <span className="text-danger"> *</span>}
                {f.help_text && <span className="block text-xs text-ink-muted">{f.help_text}</span>}
              </span>
            </label>
          );
        }

        return (
          <Field key={f.key} label={label} hint={f.help_text || undefined}>
            {f.type === "textarea" ? (
              <textarea className="input min-h-[80px]" value={value ?? ""} disabled={disabled}
                        onChange={(e) => onChange(f.key, e.target.value)} />
            ) : f.type === "select" ? (
              <select className="input" value={value ?? ""} disabled={disabled}
                      onChange={(e) => onChange(f.key, e.target.value)}>
                <option value="">Choose…</option>
                {(f.options ?? []).filter(Boolean).map((o) => (
                  <option key={o} value={o}>{o}</option>
                ))}
              </select>
            ) : f.type === "file" ? (
              <FileField field={f} value={value} onChange={onChange}
                         examCode={examCode} preview={preview} />
            ) : (
              <input className="input" disabled={disabled}
                     type={f.type === "date" ? "date"
                           : f.type === "number" ? "number"
                           : f.type === "email" ? "email"
                           : f.type === "phone" ? "tel" : "text"}
                     value={value ?? ""}
                     onChange={(e) => onChange(f.key, e.target.value)} />
            )}
          </Field>
        );
      })}
    </div>
  );
}

function FileField({ field, value, onChange, examCode, preview }: {
  field: FormFieldDef; value: any;
  onChange: (key: string, value: any) => void;
  examCode?: string; preview?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [name, setName] = useState("");

  if (preview || !examCode) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-dashed border-line-strong
                      px-3 py-3 text-sm text-ink-faint">
        <Icon name="download" className="h-4 w-4 rotate-180" />
        Choose a file — PDF, PNG, JPEG or WebP, up to 8 MB
      </div>
    );
  }

  const pick = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true); setError("");
    try {
      const body = new FormData();
      body.append("exam_code", examCode);
      body.append("file", file);
      const res = await api.rawPost("/public/uploads", body);
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail || "That file could not be uploaded");
      }
      const saved = await res.json();
      onChange(field.key, saved.id);
      setName(saved.filename);
    } catch (e: any) {
      setError(e.message);
      onChange(field.key, null);
    } finally { setBusy(false); }
  };

  return (
    <div>
      {value ? (
        <div className="flex items-center gap-2 rounded-lg border border-ok/30 bg-ok-soft px-3 py-2.5 text-sm">
          <Icon name="check" className="h-4 w-4 shrink-0 text-ok" />
          <span className="min-w-0 flex-1 truncate text-ink">{name || "Attached"}</span>
          <Button variant="ghost" size="xs"
                  onClick={() => { onChange(field.key, null); setName(""); }}>Replace</Button>
        </div>
      ) : (
        <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-dashed
                          border-line-strong px-3 py-3 text-sm text-ink-muted transition hover:bg-hover">
          {busy ? <Spinner className="h-4 w-4" /> : <Icon name="download" className="h-4 w-4 rotate-180" />}
          {busy ? "Uploading…" : "Choose a file — PDF, PNG, JPEG or WebP, up to 8 MB"}
          <input type="file" className="sr-only" disabled={busy}
                 accept="application/pdf,image/png,image/jpeg,image/webp"
                 onChange={(e) => pick(e.target.files?.[0])} />
        </label>
      )}
      {error && <p className="mt-1.5 text-xs text-danger">{error}</p>}
    </div>
  );
}
