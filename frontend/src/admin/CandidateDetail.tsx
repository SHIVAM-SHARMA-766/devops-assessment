import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { when } from "../lib/format";
import { PageHeader, useCrumb } from "../components/Layout";
import { Badge, Button, Card, ErrorState, Icon, Loading, Row, Table } from "../components/ui";
import { DocumentViewer } from "../components/DocumentViewer";

const STATUS_TONE: Record<string, any> = {
  submitted: "green", in_progress: "blue", expired: "amber",
  terminated: "red", not_started: "slate",
};

/**
 * One candidate, for one exam: who they say they are, what they attached, and
 * how their attempt went.
 *
 * The registration answers sit beside the attempt rather than in a separate
 * place, because the question an interviewer asks is "who is this and how did
 * they do", not one or the other.
 */
export function CandidateDetail() {
  const { examId, userId } = useParams();
  const nav = useNavigate();
  const [form, setForm] = useState<any>(null);
  const [overview, setOverview] = useState<any>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<any>(null);

  useEffect(() => {
    api.get<any>(`/admin/exams/${examId}/candidates/${userId}/form`)
      .then(setForm).catch((e) => setError(e.message));
    api.get<any>(`/admin/exams/${examId}/overview`).then(setOverview).catch(() => {});
  }, [examId, userId]);

  useCrumb({ [examId!]: overview?.exam?.title, [userId!]: form?.candidate?.name });

  if (error) return <ErrorState message={error} />;
  if (!form) return <Loading label="Loading the candidate" />;

  const candidate = form.candidate;
  const row = (overview?.candidates ?? []).find(
    (c: any) => String(c.user_id ?? c.id) === String(userId));
  const documents = (form.answers ?? []).filter((a: any) => a.file);

  return (
    <>
      <PageHeader
        title={candidate.name}
        subtitle={candidate.email}
        meta={<>
          {candidate.candidate_id && (
            <span className="font-mono text-xs text-ink-faint">{candidate.candidate_id}</span>
          )}
          {candidate.phone && <span className="text-xs text-ink-muted">{candidate.phone}</span>}
          {row?.status && <Badge tone={STATUS_TONE[row.status] ?? "slate"}>{row.status.replace("_", " ")}</Badge>}
        </>}
        actions={row?.attempt_id && (
          <Button onClick={() => nav(`/admin/attempts/${row.attempt_id}`)}>Open the paper</Button>
        )} />

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,420px)_1fr]">
        <div className="space-y-5">
          <Card title="Registration details"
                subtitle={form.submitted_at
                  ? `Submitted ${when(form.submitted_at)}`
                  : "This exam asked for nothing beyond name and email."}
                padded={false}>
            {form.answers.length === 0 ? (
              <p className="px-5 pb-5 text-sm text-ink-muted">
                No registration form was attached to this exam.
              </p>
            ) : (
              <dl className="divide-y divide-line">
                {form.answers.map((a: any) => (
                  <div key={a.key} className="px-5 py-3">
                    <dt className="text-xs font-medium uppercase tracking-wide text-ink-faint">
                      {a.label}
                    </dt>
                    <dd className="mt-1 text-sm text-ink">
                      {a.file ? (
                        <button onClick={() => setOpen(a.file)}
                                className="inline-flex items-center gap-1.5 text-accent-text hover:underline">
                          <Icon name="exams" className="h-4 w-4" />
                          {a.file.filename}
                          <span className="text-xs text-ink-faint">
                            {Math.max(1, Math.round(a.file.size_bytes / 1024))} KB
                          </span>
                        </button>
                      ) : a.type === "checkbox" ? (
                        a.value ? "Yes" : "No"
                      ) : (
                        <span className="whitespace-pre-wrap">
                          {a.value === undefined || a.value === null || a.value === ""
                            ? <span className="text-ink-faint">Not answered</span>
                            : String(a.value)}
                        </span>
                      )}
                    </dd>
                  </div>
                ))}
              </dl>
            )}
          </Card>

          {row && (
            <Card title="This exam" padded={false}>
              <Table head={<tr><th className="th">Field</th><th className="th">Value</th></tr>}>
                <Row><td className="td td-muted">Progress</td>
                     <td className="td tabular-nums">{row.answered ?? 0}/{row.total ?? 0}</td></Row>
                <Row><td className="td td-muted">Score</td>
                     <td className="td tabular-nums">
                       {row.score != null ? row.score : <span className="text-ink-faint">—</span>}
                     </td></Row>
                <Row><td className="td td-muted">Violations</td>
                     <td className="td tabular-nums">{row.violations ?? 0}</td></Row>
                <Row><td className="td td-muted">Flagged</td>
                     <td className="td">{row.flagged ? "Yes" : "No"}</td></Row>
              </Table>
            </Card>
          )}
        </div>

        {/* The document stays on screen while the rest is read: an interviewer
            works from the CV, not from a list of links to it. */}
        <div className="lg:sticky lg:top-[72px]">
          {documents.length === 0 ? (
            <Card title="Documents">
              <p className="text-sm text-ink-muted">Nothing was attached at registration.</p>
            </Card>
          ) : (
            <DocumentViewer documents={documents.map((d: any) => d.file)}
                            active={open ?? documents[0].file}
                            onPick={setOpen} />
          )}
        </div>
      </div>
    </>
  );
}
