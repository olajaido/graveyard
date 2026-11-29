import type { RiteFile } from '@/lib/api/types';

type Row = { kind: 'add' | 'del' | 'ctx' | 'hunk' | 'note'; text: string };

/** The rows of one file's unified diff, without the two header lines. Pure; the tests read it. */
export function diffRows(diff: string): Row[] {
  const rows: Row[] = [];
  for (const line of diff.split('\n')) {
    if (line === '' || line.startsWith('--- ') || line.startsWith('+++ ')) continue;
    if (line.startsWith('@@')) rows.push({ kind: 'hunk', text: line });
    else if (line.startsWith('+')) rows.push({ kind: 'add', text: line.slice(1) });
    else if (line.startsWith('-')) rows.push({ kind: 'del', text: line.slice(1) });
    else if (line.startsWith('\\')) rows.push({ kind: 'note', text: line.slice(2) });
    else rows.push({ kind: 'ctx', text: line.slice(1) });
  }
  return rows;
}

const MARK = { add: '+', del: '−', ctx: ' ', hunk: '', note: '' } as const;
const TINT = {
  add: 'bg-[rgba(120,170,120,0.16)]',
  del: 'bg-[rgba(190,90,80,0.18)]',
  ctx: '',
  hunk: 'bg-[rgba(255,255,255,0.05)] text-bone-muted',
  note: 'text-bone-muted italic',
} as const;

/**
 * A read-only unified diff as a table (weekend-rites WR-UI-3, decision D-WR-5: no editor component). Every added or
 * removed line carries a sign in text, so colour is never the only marker. The long lines scroll inside the table.
 */
export function DiffView({ files }: { files: readonly RiteFile[] }) {
  return (
    <div className="flex flex-col gap-5">
      {files.map((file) => (
        <div key={file.path} className="min-w-0">
          <table className="w-full border-collapse font-mono text-[13px] leading-[1.5]">
            <caption className="pb-1.5 text-left font-sans text-sm">
              <span className="font-mono">{file.path}</span>{' '}
              <span className="text-bone-muted">
                (+{file.additions}, −{file.deletions})
              </span>
            </caption>
            <tbody>
              {diffRows(file.diff).map((row, index) => (
                <tr key={index} className={TINT[row.kind]}>
                  <td
                    aria-label={
                      row.kind === 'add' ? 'added' : row.kind === 'del' ? 'removed' : undefined
                    }
                    className="w-6 select-none px-1.5 text-center align-top"
                  >
                    {MARK[row.kind]}
                  </td>
                  <td className="whitespace-pre-wrap px-1.5 [overflow-wrap:anywhere]">
                    {row.text}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}

/** The patch as one text, for the download (the paths already carry the a/ and b/ prefixes of `git apply`). */
export function patchText(files: readonly RiteFile[]): string {
  return files.map((f) => f.diff).join('');
}
