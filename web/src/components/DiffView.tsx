// A unified diff with line numbers: added lines green, removed lines red. Diff text is data: it is shown as plain text.

function lineTone(line: string): string {
  if (line.startsWith("+++") || line.startsWith("---")) return "text-stone-500";
  if (line.startsWith("+")) return "bg-leaf-100 text-leaf-900";
  if (line.startsWith("-")) return "bg-red-50 text-red-800";
  if (line.startsWith("@@")) return "text-sky-800";
  return "text-stone-700";
}

interface Numbered {
  text: string;
  old: number | null; // line number in the file before the change
  new: number | null; // line number in the file after the change
  file: string | null;
}

const HUNK = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/;

/** Every diff line with its line numbers before and after, from the hunk headers. */
function numbered(diff: string): Numbered[] {
  let file: string | null = null;
  let oldNo = 0;
  let newNo = 0;
  const out: Numbered[] = [];
  for (const text of diff.split("\n")) {
    if (text.startsWith("index ") || text.startsWith("diff --git")) continue;
    if (text.startsWith("+++ ")) {
      file = text.slice(4).replace(/^b\//, "");
      out.push({ text, old: null, new: null, file });
      continue;
    }
    if (text.startsWith("--- ")) {
      out.push({ text, old: null, new: null, file });
      continue;
    }
    const hunk = HUNK.exec(text);
    if (hunk) {
      oldNo = Number(hunk[1]);
      newNo = Number(hunk[2]);
      out.push({ text, old: null, new: null, file });
    } else if (text.startsWith("+")) out.push({ text, old: null, new: newNo++, file });
    else if (text.startsWith("-")) out.push({ text, old: oldNo++, new: null, file });
    else if (text.startsWith("\\")) out.push({ text, old: null, new: null, file });
    else if (text !== "" || oldNo > 0) out.push({ text, old: oldNo++, new: newNo++, file });
  }
  // a trailing empty line after the last hunk is not part of the file
  while (out.length && out[out.length - 1].text === "") out.pop();
  return out;
}

export interface ChangedLine {
  file: string;
  line: number; // the line number after the change (for a removed line with no replacement: before it)
  field: string; // the YAML key on that line, or the line itself
  before: string | null;
  after: string | null;
}

const keyOf = (text: string) => text.slice(1).trim().split(":")[0];
const valueOf = (text: string) => {
  const body = text.slice(1).trim();
  const at = body.indexOf(":");
  return at === -1 ? body : body.slice(at + 1).trim();
};

/** Which file and which lines a diff changed, each removed line paired with the added line of the same key. */
export function changedLines(diff: string): ChangedLine[] {
  const lines = numbered(diff);
  const out: ChangedLine[] = [];
  const used = new Set<number>();
  lines.forEach((l) => {
    if (l.new === null || !l.text.startsWith("+") || l.text.startsWith("+++") || !l.file) return;
    const key = keyOf(l.text);
    const removed = lines.findIndex((r, j) => !used.has(j) && r.old !== null && r.text.startsWith("-") && keyOf(r.text) === key);
    if (removed !== -1) used.add(removed);
    out.push({
      file: l.file,
      line: l.new,
      field: key,
      before: removed === -1 ? null : valueOf(lines[removed].text),
      after: valueOf(l.text),
    });
  });
  lines.forEach((r, j) => {
    if (used.has(j) || r.old === null || !r.text.startsWith("-") || r.text.startsWith("---") || !r.file) return;
    out.push({ file: r.file, line: r.old, field: keyOf(r.text), before: valueOf(r.text), after: null });
  });
  return out.sort((a, b) => a.file.localeCompare(b.file) || a.line - b.line);
}

export function DiffView({ diff }: { diff: string }) {
  const lines = numbered(diff);
  return (
    <pre className="mt-2 max-h-80 overflow-auto rounded-md border border-stone-200 bg-stone-50 py-2 text-xs leading-5">
      {lines.map((l, i) => (
        <div key={i} className={`flex font-mono whitespace-pre ${lineTone(l.text)}`}>
          <span className="w-9 shrink-0 pr-2 text-right text-stone-400 select-none" aria-hidden>
            {l.old ?? ""}
          </span>
          <span className="w-9 shrink-0 pr-2 text-right text-stone-400 select-none" aria-hidden>
            {l.new ?? ""}
          </span>
          <span className="pr-3">{l.text || " "}</span>
        </div>
      ))}
    </pre>
  );
}
