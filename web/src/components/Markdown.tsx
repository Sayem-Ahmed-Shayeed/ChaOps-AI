// A small Markdown renderer for the incident report: headings, paragraphs, lists, quotes, tables,
// **bold** and `code`. Text is rendered as React text, never as HTML, so nothing in the data can inject markup.

import type { ReactNode } from "react";

function inline(text: string): ReactNode[] {
  return text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g).map((part, i) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length > 1)
      return (
        <code key={i} className="rounded bg-stone-100 px-1 font-mono text-[0.85em] text-stone-800">
          {part.slice(1, -1)}
        </code>
      );
    if (part.startsWith("**") && part.endsWith("**") && part.length > 3) return <strong key={i}>{part.slice(2, -2)}</strong>;
    return part;
  });
}

function cells(row: string): string[] {
  const body = row.trim().replace(/^\|/, "").replace(/\|$/, "");
  return body.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

export function Markdown({ text }: { text: string }) {
  const lines = text.split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }
    if (line.startsWith("# ")) {
      blocks.push(<h1 key={i} className="font-display text-3xl font-medium tracking-[-0.02em] text-leaf-950">{inline(line.slice(2))}</h1>);
      i++;
    } else if (line.startsWith("## ")) {
      blocks.push(<h2 key={i} className="mt-6 border-b border-stone-200 pb-1 text-[19px] font-medium tracking-[-0.01em] text-stone-900">{inline(line.slice(3))}</h2>);
      i++;
    } else if (line.startsWith("### ")) {
      blocks.push(<h3 key={i} className="mt-4 font-medium text-leaf-900">{inline(line.slice(4))}</h3>);
      i++;
    } else if (line.startsWith("|")) {
      const rows: string[] = [];
      while (i < lines.length && lines[i].startsWith("|")) rows.push(lines[i++]);
      const [head, , ...body] = rows;
      blocks.push(
        <div key={i} className="overflow-x-auto">
          <table className="tabular w-full border-collapse text-sm">
            <thead>
              <tr>
                {cells(head).map((c, j) => (
                  <th key={j} className="border-b border-stone-300 px-2 py-1 text-left text-xs font-medium text-stone-600">
                    {inline(c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((r, k) => (
                <tr key={k} className="border-b border-stone-100 align-top">
                  {cells(r).map((c, j) => (
                    <td key={j} className="px-2 py-1 break-words text-stone-800">
                      {inline(c)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
    } else if (line.startsWith("- ")) {
      const items: string[] = [];
      while (i < lines.length && lines[i].startsWith("- ")) items.push(lines[i++].slice(2));
      blocks.push(
        <ul key={i} className="list-disc space-y-1 pl-5">
          {items.map((it, k) => (
            <li key={k} className="break-words">{inline(it)}</li>
          ))}
        </ul>,
      );
    } else if (line.startsWith("> ")) {
      const quote: string[] = [];
      while (i < lines.length && lines[i].startsWith("> ")) quote.push(lines[i++].slice(2));
      blocks.push(
        <blockquote key={i} className="border-l-4 border-chai-300 bg-chai-50/50 px-3 py-2 text-stone-700">
          {inline(quote.join(" "))}
        </blockquote>,
      );
    } else {
      const para: string[] = [];
      while (i < lines.length && lines[i].trim() && !/^(#|\||- |> )/.test(lines[i])) para.push(lines[i++]);
      const joined = para.join(" ");
      // A whole paragraph in _underscores_ is italic. Underscores inside words (event names) are left alone.
      const italic = joined.length > 2 && joined.startsWith("_") && joined.endsWith("_");
      blocks.push(
        <p key={i} className={`break-words ${italic ? "text-sm text-stone-600 italic" : ""}`}>
          {inline(italic ? joined.slice(1, -1) : joined)}
        </p>,
      );
    }
  }
  return <div className="space-y-3 text-[15px] leading-relaxed text-stone-800">{blocks}</div>;
}
