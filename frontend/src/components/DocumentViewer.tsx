import { useState } from "react";
import { Button, Card, Icon } from "./ui";
import { downloadFile } from "../lib/download";
import { useToast } from "../lib/toast";

export interface Doc {
  id: number; filename: string; content_type: string; size_bytes: number;
}

/**
 * Read a candidate's documents without leaving the page.
 *
 * A CV that has to be downloaded and found again in a Downloads folder is a CV
 * nobody opens during an interview. PDFs render in a sandboxed frame and
 * images inline; both are served by an endpoint that sets a content policy and
 * disables sniffing, because the bytes came from a stranger.
 */
export function DocumentViewer({ documents, active, onPick }: {
  documents: Doc[]; active: Doc; onPick: (d: Doc) => void;
}) {
  const [zoom, setZoom] = useState(1);
  const toast = useToast();
  const src = `/api/v1/admin/files/${active.id}`;
  const isPdf = active.content_type === "application/pdf";

  const save = async () => {
    try { await downloadFile(`/admin/files/${active.id}?download=true`, active.filename); }
    catch (e: any) { toast.error(e.message); }
  };

  return (
    <Card padded={false}>
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5">
        <Icon name="exams" className="h-4 w-4 text-ink-muted" />
        <span className="min-w-0 flex-1 truncate text-sm font-medium text-ink">{active.filename}</span>
        {!isPdf && (
          <div className="flex items-center gap-1">
            <Button variant="ghost" size="xs" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}>−</Button>
            <span className="w-10 text-center text-xs tabular-nums text-ink-muted">
              {Math.round(zoom * 100)}%
            </span>
            <Button variant="ghost" size="xs" onClick={() => setZoom((z) => Math.min(3, z + 0.25))}>+</Button>
          </div>
        )}
        <Button variant="secondary" size="sm" icon="download" onClick={save}>Download</Button>
      </div>

      {documents.length > 1 && (
        <div className="flex flex-wrap gap-1 border-b border-line px-4 py-2">
          {documents.map((d) => (
            <button key={d.id} onClick={() => onPick(d)}
                    aria-pressed={d.id === active.id}
                    className={`rounded-md px-2 py-1 text-xs transition ${d.id === active.id
                      ? "bg-ink text-app" : "text-ink-muted hover:bg-hover hover:text-ink"}`}>
              {d.filename}
            </button>
          ))}
        </div>
      )}

      <div className="bg-sunken">
        {isPdf ? (
          // Rendered by the browser's own PDF viewer, which runs in its own
          // process; the response says default-src 'none' and nosniff, so
          // there is nothing here that can reach this origin.
          <iframe src={src} title={active.filename}
                  className="h-[72vh] w-full border-0 bg-surface" />
        ) : (
          <div className="max-h-[72vh] overflow-auto p-4">
            <img src={src} alt={active.filename}
                 style={{ width: `${zoom * 100}%` }}
                 className="mx-auto rounded-lg border border-line bg-surface" />
          </div>
        )}
      </div>
    </Card>
  );
}
