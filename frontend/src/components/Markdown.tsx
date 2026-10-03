import { useMemo } from "react";

/**
 * A deliberately small Markdown renderer for question text.
 *
 * Question bodies are authored by admins, but "trusted author" is not a
 * security model — an admin account can be taken over. Rather than pull in a
 * full parser plus a sanitiser, this handles the subset a technical question
 * actually needs and escapes everything first, so no authored string can
 * become markup.
 *
 * Supported: fenced code, inline code, bold, italic, headings, bullet and
 * numbered lists, links (http/https only), pictures this installation serves,
 * and paragraphs.
 */

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function inline(text: string): string {
  let out = escapeHtml(text);
  // Pictures, and only ones this installation serves. The whole URL surface is
  // an id, so nothing an author writes can point a candidate's browser at
  // another host — which would be a request leaving an exam hall that is not
  // supposed to have one, and a way to tell who opened the paper and when.
  // The alt text has already been escaped, so it cannot break out of the
  // attribute it sits in.
  out = out.replace(/!\[([^\]]*)\]\(\/api\/v1\/images\/(\d+)\)/g,
    '<img src="/api/v1/images/$2" alt="$1" loading="lazy" ' +
    'class="my-3 max-w-full rounded-lg border border-line" />');
  out = out.replace(/`([^`]+)`/g,
    '<code class="rounded bg-sunken px-1.5 py-0.5 font-mono text-[0.85em] text-ink">$1</code>');
  out = out.replace(/\*\*([^*]+)\*\*/g, '<strong class="font-semibold">$1</strong>');
  out = out.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  // http(s) only: no javascript: or data: URLs can be produced here.
  out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer" class="text-brand-600 underline">$1</a>');
  return out;
}

function render(source: string): string {
  const lines = (source || "").replace(/\r\n/g, "\n").split("\n");
  const html: string[] = [];
  let listType: "ul" | "ol" | null = null;
  let inCode = false;
  let code: string[] = [];

  const closeList = () => { if (listType) { html.push(`</${listType}>`); listType = null; } };

  for (const line of lines) {
    if (line.trim().startsWith("```")) {
      if (inCode) {
        html.push(
          `<pre class="my-3 overflow-x-auto rounded-lg bg-slate-900 p-3.5 text-[13px] leading-relaxed text-slate-100"><code>${
            escapeHtml(code.join("\n"))}</code></pre>`);
        code = []; inCode = false;
      } else { closeList(); inCode = true; }
      continue;
    }
    if (inCode) { code.push(line); continue; }

    if (!line.trim()) { closeList(); continue; }

    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      closeList();
      const level = heading[1].length;
      const size = ["text-xl", "text-lg", "text-base", "text-sm"][level - 1];
      html.push(`<h${level} class="mt-4 mb-1.5 ${size} font-semibold text-ink">${inline(heading[2])}</h${level}>`);
      continue;
    }

    const bullet = line.match(/^\s*[-*]\s+(.*)$/);
    if (bullet) {
      if (listType !== "ul") { closeList(); html.push('<ul class="my-2 ml-5 list-disc space-y-1">'); listType = "ul"; }
      html.push(`<li>${inline(bullet[1])}</li>`);
      continue;
    }

    const numbered = line.match(/^\s*\d+\.\s+(.*)$/);
    if (numbered) {
      if (listType !== "ol") { closeList(); html.push('<ol class="my-2 ml-5 list-decimal space-y-1">'); listType = "ol"; }
      html.push(`<li>${inline(numbered[1])}</li>`);
      continue;
    }

    closeList();
    html.push(`<p class="my-2 leading-relaxed">${inline(line)}</p>`);
  }
  closeList();
  if (inCode && code.length) {
    html.push(`<pre class="my-3 overflow-x-auto rounded-lg bg-slate-900 p-3.5 text-[13px] text-slate-100"><code>${
      escapeHtml(code.join("\n"))}</code></pre>`);
  }
  return html.join("");
}

export function Markdown({ source, className = "" }: { source: string; className?: string }) {
  const html = useMemo(() => render(source), [source]);
  return <div className={`text-[15px] text-ink ${className}`}
              dangerouslySetInnerHTML={{ __html: html }} />;
}
