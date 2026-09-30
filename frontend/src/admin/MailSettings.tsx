import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { Badge, Button, Card, ErrorState, Field, Icon, Loading, Table } from "../components/ui";
import { useToast } from "../lib/toast";

const SECURITY = [
  { value: "starttls", label: "STARTTLS", blurb: "Port 587. What most servers want." },
  { value: "ssl", label: "SSL/TLS", blurb: "Port 465. Older, always encrypted." },
  { value: "none", label: "None", blurb: "Only on this machine." },
];

const STATUS_TONE: Record<string, any> = { sent: "green", failed: "red", skipped: "slate" };
const SECURITY_LABEL: Record<string, string> = {
  starttls: "STARTTLS", ssl: "SSL/TLS", none: "no encryption",
};

/**
 * Connecting this installation to a mail server, in about a minute.
 *
 * Deliberately not environment variables. Whoever runs a hiring drive changes
 * providers, rotates an app password and moves from a test mailbox to the
 * company's own — none of which should need a deploy or somebody with shell
 * access to the box. And this is a public codebase: the first thing a stranger
 * does with it should not be reading source to find out which port Gmail wants.
 *
 * So the page is a provider first and a form second. Pick Gmail, and the host,
 * port and encryption stop being your problem; what is left is one password and
 * a test send.
 */
export function MailSettings() {
  const [form, setForm] = useState<any>(null);
  const [providers, setProviders] = useState<any[]>([]);
  const [saved, setSaved] = useState<string>("custom");   // the provider on the server
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testTo, setTestTo] = useState("");
  const [advanced, setAdvanced] = useState(false);
  const [log, setLog] = useState<any[]>([]);
  const toast = useToast();

  const load = async () => {
    try {
      const [settings, list, entries] = await Promise.all([
        api.get<any>("/admin/settings/mail"),
        api.get<any[]>("/admin/settings/mail/providers"),
        api.get<any[]>("/admin/settings/mail/log?limit=25"),
      ]);
      setProviders(list);
      setSaved(settings.provider);
      setForm({ ...settings, password: "", clear_password: false });
      setLog(entries);
    } catch (e: any) { setError(e.message); }
  };
  useEffect(() => { load(); }, []);

  const preset = useMemo(
    () => providers.find((p) => p.id === form?.provider) ?? providers.find((p) => p.id === "custom"),
    [providers, form?.provider]);

  if (error && !form) return <ErrorState message={error} onRetry={load} />;
  if (!form || !preset) return <Loading label="Loading mail settings" />;

  const set = (patch: any) => setForm((f: any) => ({ ...f, ...patch }));
  const switched = form.provider !== saved;
  // A password belongs to the provider it was created for. Once somebody moves
  // from Gmail to SES, leaving the field blank must not quietly keep the Gmail
  // app password — so the saved one goes with the provider it came from.
  const keepsPassword = form.password_set && !switched && !form.clear_password;
  const hostShown = preset.id === "custom" || preset.host_editable || advanced;

  const pick = (p: any) => set({
    provider: p.id,
    host: p.host,
    port: p.port,
    security: p.security,
    username: p.username_fixed ?? (p.id === form.provider ? form.username : ""),
    password: "",
  });

  const payload = () => ({
    enabled: form.enabled, provider: form.provider, host: form.host,
    port: Number(form.port), security: form.security, username: form.username,
    // Only what the admin actually asked for. Dropping a password that
    // belonged to a provider they have just left is the server's rule, and
    // sending it from here as well wiped the new password along with the old.
    password: form.password, clear_password: form.clear_password,
    from_email: form.from_email, from_name: form.from_name,
    reply_to: form.reply_to, site_url: form.site_url,
  });

  const save = async (): Promise<boolean> => {
    setBusy(true); setError("");
    try {
      const result = await api.put<any>("/admin/settings/mail", payload());
      setSaved(result.provider);
      setForm({ ...result, password: "", clear_password: false });
      setLog(await api.get<any[]>("/admin/settings/mail/log?limit=25"));
      return true;
    } catch (e: any) { setError(e.message); return false; }
    finally { setBusy(false); }
  };

  const sendTest = async (to?: string) => {
    setTesting(true); setError("");
    try {
      const r = await api.post<any>(
        `/admin/settings/mail/test?to=${encodeURIComponent(to ?? "")}`);
      if (r.ok) toast.success(`Sent to ${r.to} — check that it arrived`);
      else setError(`${preset.name} refused it: ${r.error}`);
      setForm((f: any) => ({ ...f, last_test_at: new Date().toISOString(),
                             last_test_ok: r.ok, last_error: r.error }));
      setLog(await api.get<any[]>("/admin/settings/mail/log?limit=25"));
    } catch (e: any) { setError(e.message); }
    finally { setTesting(false); }
  };

  const saveAndTest = async () => { if (await save()) await sendTest(); };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Email"
        subtitle="Connect a mail server so candidates get their exam code. Nothing is sent until it is switched on."
        meta={form.ready ? <Badge tone="green" dot>Connected</Badge>
                         : <Badge tone="slate">Not connected</Badge>}
        actions={<>
          <Button variant="secondary" onClick={save} loading={busy}>Save</Button>
          <Button onClick={saveAndTest} loading={busy || testing} icon="mail">
            Save and send a test
          </Button>
        </>} />

      {error && (
        <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>
      )}

      {/* The master switch, at the top where the first decision belongs and
          where no action bar can end up sitting over it. */}
      <label className="flex items-start gap-2.5 rounded-xl border border-line bg-surface p-4 text-sm text-ink">
        <input type="checkbox" className="mt-0.5 h-4 w-4 accent-accent"
               checked={form.enabled} onChange={(e) => set({ enabled: e.target.checked })} />
        <span>
          Send email from this installation
          <span className="block text-xs text-ink-muted">
            With this off nothing goes out, and every message is recorded as skipped
            rather than lost quietly. Candidates still see their credentials on
            screen when they register, so registration never depends on email.
          </span>
        </span>
      </label>

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-5">
          <Card title="1 · Who sends your email"
                subtitle="Pick one and the server address, port and encryption are filled in for you.">
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {providers.map((p) => (
                <button key={p.id} type="button" onClick={() => pick(p)}
                        className={`rounded-lg border p-3 text-left transition ${
                          form.provider === p.id
                            ? "border-accent bg-accent-soft ring-1 ring-accent"
                            : "border-line hover:bg-hover"}`}>
                  <span className="flex items-center gap-1.5">
                    <span className="text-sm font-medium text-ink">{p.name}</span>
                    {form.provider === p.id && <Icon name="check" className="h-3.5 w-3.5 text-accent" />}
                  </span>
                  {p.blurb && <span className="mt-0.5 block text-xs leading-snug text-ink-muted">{p.blurb}</span>}
                </button>
              ))}
            </div>
          </Card>

          <Card title={`2 · What ${preset.name} needs`}
                subtitle={preset.id === "custom"
                  ? "Your server's details, and a login if it asks for one."
                  : "Follow these once. You will not have to come back."}
                actions={preset.link && (
                  <a className="text-[13px] font-medium text-accent-text hover:underline" href={preset.link.url}
                     target="_blank" rel="noreferrer noopener">{preset.link.label} →</a>
                )}>
            {preset.steps?.length > 0 && (
              <ol className="space-y-2">
                {preset.steps.map((step: string, i: number) => (
                  <li key={i} className="flex gap-2.5 text-[13px] leading-relaxed text-ink">
                    <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full
                                     bg-sunken text-[11px] font-medium text-ink-muted">{i + 1}</span>
                    <span>{step}</span>
                  </li>
                ))}
              </ol>
            )}
            {preset.note && (
              <p className="rounded-lg bg-sunken px-3 py-2 text-xs text-ink-muted">{preset.note}</p>
            )}

            {!hostShown ? (
              <p className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                <Icon name="lock" className="h-3.5 w-3.5" />
                <span className="font-mono text-ink">{preset.host}</span>
                <span>· port {preset.port} · {SECURITY_LABEL[preset.security]}</span>
                <button type="button" className="font-medium text-accent-text hover:underline" onClick={() => setAdvanced(true)}>
                  change
                </button>
              </p>
            ) : (
              <div className="space-y-4 rounded-lg border border-line bg-raised p-3">
                <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_110px]">
                  <Field label="Server address">
                    <input className="input" value={form.host} placeholder="smtp.example.com"
                           onChange={(e) => set({ host: e.target.value })} />
                  </Field>
                  <Field label="Port">
                    <input className="input text-center tabular-nums" type="number" min={1} max={65535}
                           value={form.port} onChange={(e) => set({ port: e.target.value })} />
                  </Field>
                </div>
                <Field label="Encryption">
                  <div className="grid gap-2 sm:grid-cols-3">
                    {SECURITY.map((option) => (
                      <button key={option.value} type="button"
                              onClick={() => set({ security: option.value,
                                                   port: option.value === "ssl" ? 465
                                                       : option.value === "starttls" ? 587 : form.port })}
                              className={`rounded-lg border p-2.5 text-left transition ${
                                form.security === option.value
                                  ? "border-accent bg-accent-soft" : "border-line hover:bg-hover"}`}>
                        <span className="block text-[13px] font-medium text-ink">{option.label}</span>
                        <span className="block text-xs text-ink-muted">{option.blurb}</span>
                      </button>
                    ))}
                  </div>
                </Field>
              </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={preset.username_label ?? "Username"} hint={preset.username_hint}>
                <input className="input" value={form.username} autoComplete="off"
                       readOnly={!!preset.username_fixed}
                       placeholder={preset.username_fixed ?? ""}
                       onChange={(e) => set({ username: e.target.value })} />
              </Field>
              <Field label={preset.password_label ?? "Password"}
                     hint={keepsPassword
                       ? "One is saved. Leave blank to keep it."
                       : switched
                         ? `The one saved belonged to ${providers.find((p) => p.id === saved)?.name ?? "the old provider"} and will be replaced.`
                         : preset.password_hint}>
                <input className="input" type="password" value={form.password}
                       autoComplete="new-password"
                       placeholder={keepsPassword ? "•••••••• saved" : ""}
                       onChange={(e) => set({ password: e.target.value, clear_password: false })} />
                {keepsPassword && (
                  <label className="mt-1.5 flex items-center gap-2 text-xs text-ink-muted">
                    <input type="checkbox" className="h-3.5 w-3.5 accent-accent"
                           checked={form.clear_password}
                           onChange={(e) => set({ clear_password: e.target.checked, password: "" })} />
                    Remove the saved password
                  </label>
                )}
              </Field>
            </div>
          </Card>

          <Card title="3 · How it looks to a candidate">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="From address"
                     hint={preset.sender_is_login
                       ? "Must be the mailbox you signed in with, or the provider rejects it."
                       : "Must be an address this server is allowed to send as."}>
                <div className="flex gap-2">
                  <input className="input" value={form.from_email} placeholder="exams@company.com"
                         onChange={(e) => set({ from_email: e.target.value })} />
                  {preset.sender_is_login && form.username &&
                   form.from_email !== form.username && (
                    <Button size="sm" variant="subtle" type="button"
                            onClick={() => set({ from_email: form.username })}>Use login</Button>
                  )}
                </div>
              </Field>
              <Field label="From name">
                <input className="input" value={form.from_name} placeholder="Company Assessments"
                       onChange={(e) => set({ from_name: e.target.value })} />
              </Field>
              <Field label="Reply-to (optional)" hint="Where a candidate's reply should land.">
                <input className="input" value={form.reply_to} placeholder="hr@company.com"
                       onChange={(e) => set({ reply_to: e.target.value })} />
              </Field>
              <Field label="Link to put in emails"
                     hint="Left blank, the address the request arrived on is used — which is wrong behind a proxy.">
                <input className="input" value={form.site_url} placeholder="https://exam.company.com"
                       onChange={(e) => set({ site_url: e.target.value })} />
              </Field>
            </div>

          </Card>

          {/* The settings are longer than a screen, and the header's buttons
              scroll away exactly when somebody has finished typing. */}
          <div className="sticky bottom-0 -mx-1 flex flex-wrap items-center justify-end gap-2
                          border-t border-line bg-app/90 px-1 py-3 backdrop-blur">
            {!form.enabled && (
              <p className="mr-auto text-xs text-warn">
                Saving with sending switched off keeps the settings but sends nothing.
              </p>
            )}
            <Button variant="secondary" onClick={save} loading={busy}>Save</Button>
            <Button onClick={saveAndTest} loading={busy || testing} icon="mail">
              Save and send a test
            </Button>
          </div>
        </div>

        <div className="space-y-5">
          <Card title="Send a test"
                subtitle="Saving proves nothing. A server that answers is not a mailbox that accepts.">
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-[180px] flex-1">
                <Field label="To" hint="Blank sends it to you.">
                  <input className="input" type="email" value={testTo} placeholder="your own address"
                         onChange={(e) => setTestTo(e.target.value)} />
                </Field>
              </div>
              <Button variant="secondary" onClick={() => sendTest(testTo)} loading={testing}
                      disabled={!form.host}>Send</Button>
            </div>
            {form.last_test_at && (
              <p className={`flex items-start gap-1.5 text-xs ${form.last_test_ok ? "text-ok" : "text-danger"}`}>
                <Icon name={form.last_test_ok ? "check" : "alert"} className="mt-0.5 h-3.5 w-3.5" />
                <span>
                  Last test {form.last_test_ok ? "succeeded" : "failed"}
                  {form.last_error ? `: ${form.last_error}` : ""}
                </span>
              </p>
            )}
          </Card>

          <Card title="What has been sent" padded={false}>
            {log.length === 0 ? (
              <p className="px-5 pb-4 text-sm text-ink-muted">Nothing yet.</p>
            ) : (
              <Table head={<tr><th className="th">Message</th>
                              <th className="th">Result</th></tr>}>
                {log.map((row) => (
                  <tr key={row.id}>
                    <td className="td">
                      <p className="max-w-[170px] truncate text-[13px] text-ink">{row.to}</p>
                      <p className="max-w-[170px] truncate text-xs text-ink-faint"
                         title={row.subject}>{row.kind} · {row.subject}</p>
                    </td>
                    <td className="td">
                      <Badge tone={STATUS_TONE[row.status] ?? "slate"}>{row.status}</Badge>
                      {row.error && (
                        <p className="mt-0.5 max-w-[160px] truncate text-xs text-danger"
                           title={row.error}>{row.error}</p>
                      )}
                    </td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
