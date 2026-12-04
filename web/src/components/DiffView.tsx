// A unified diff with added lines green and removed lines red. Diff text is data: it is shown as plain text.

function lineTone(line: string): string {
  if (line.startsWith("+++") || line.startsWith("---")) return "text-stone-500";
  if (line.startsWith("+")) return "bg-leaf-100 text-leaf-900";
  if (line.startsWith("-")) return "bg-red-50 text-red-800";
  if (line.startsWith("@@")) return "text-sky-800";
  return "text-stone-700";
}

export function DiffView({ diff }: { diff: string }) {
  const lines = diff.split("\n").filter((l) => !l.startsWith("index ") && !l.startsWith("diff --git"));
  return (
    <pre className="mt-2 max-h-80 overflow-auto rounded-md border border-stone-200 bg-stone-50 py-2 text-xs leading-5">
      {lines.map((line, i) => (
        <div key={i} className={`px-3 font-mono whitespace-pre ${lineTone(line)}`}>
          {line || " "}
        </div>
      ))}
    </pre>
  );
}
