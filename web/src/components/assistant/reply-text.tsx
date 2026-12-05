import { Fragment } from 'react';

/** Bold (`**x**`) and code spans (`` `x` ``); every other character stays as text. */
function inline(text: string) {
  return text.split(/(\*\*[^*\r\n]+\*\*|`[^`\r\n]+`)/g).map((part, index) =>
    index % 2 === 0 ? (
      <Fragment key={index}>{part}</Fragment>
    ) : part.startsWith('`') ? (
      <code
        key={index}
        className="rounded bg-linen px-1 font-mono text-[0.9em]"
      >
        {part.slice(1, -1)}
      </code>
    ) : (
      <strong key={index}>{part.slice(2, -2)}</strong>
    ),
  );
}

const bullet = /^\s*[-*•]\s+(.+)$/;
const tableRow = /^\s*\|.*\|\s*$/;
const separatorCell = /^\s*:?-{3,}:?\s*$/;

type Align = 'left' | 'center' | 'right';
type Block =
  | { kind: 'list' | 'paragraph'; lines: string[] }
  | { kind: 'table'; lines: string[] };

const cells = (row: string) =>
  row
    .trim()
    .slice(1, -1)
    .split('|')
    .map((cell) => cell.trim());

function alignment(cell: string): Align {
  const left = cell.startsWith(':');
  const right = cell.endsWith(':');
  return left && right ? 'center' : right ? 'right' : 'left';
}

/** A pipe table needs a header row followed by a `| --- |` separator row. */
function ReplyTable({ lines }: { lines: string[] }) {
  const [header, separator, ...body] = lines.map(cells);
  const aligns = separator!.map(alignment);
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-xs">
        <thead>
          <tr className="border-b">
            {header!.map((cell, index) => (
              <th
                key={index}
                scope="col"
                className="px-2 py-1 font-medium"
                style={{ textAlign: aligns[index] }}
              >
                {inline(cell)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {body.map((row, position) => (
            <tr key={position} className="border-b last:border-0">
              {header!.map((_, index) => (
                <td
                  key={index}
                  className="px-2 py-1 align-top"
                  style={{ textAlign: aligns[index] }}
                >
                  {inline(row[index] ?? '')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function isTableStart(lines: string[], index: number) {
  const [header, separator] = [lines[index], lines[index + 1]];
  if (!header || !separator) return false;
  if (!tableRow.test(header) || !tableRow.test(separator)) return false;
  const marks = cells(separator);
  return (
    marks.length === cells(header).length &&
    marks.every((cell) => separatorCell.test(cell))
  );
}

/** Renders only paragraphs, bullets, pipe tables, bold and code spans. All other characters stay as text. */
export function ReplyText({ text }: { text: string }) {
  const blocks: Block[] = [];
  let block: Block | undefined;
  const lines = text.split(/\r?\n/);
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index]!;
    if (!line.trim()) {
      block = undefined;
      continue;
    }
    if (block?.kind === 'table' && tableRow.test(line)) {
      block.lines.push(line);
      continue;
    }
    if (isTableStart(lines, index)) {
      block = { kind: 'table', lines: [line, lines[++index]!] };
      blocks.push(block);
      continue;
    }
    const item = bullet.exec(line)?.[1];
    const kind = item === undefined ? 'paragraph' : 'list';
    const content = item ?? line;
    if (block?.kind === kind) block.lines.push(content);
    else {
      block = { kind, lines: [content] };
      blocks.push(block);
    }
  }
  return (
    <div className="space-y-2 break-words">
      {blocks.map(({ kind, lines }, index) =>
        kind === 'table' ? (
          <ReplyTable key={index} lines={lines} />
        ) : kind === 'list' ? (
          <ul key={index} className="list-disc space-y-1 pl-5">
            {lines.map((line, position) => (
              <li key={position}>{inline(line)}</li>
            ))}
          </ul>
        ) : (
          <p key={index} className="whitespace-pre-line">
            {lines.map((line, position) => (
              <Fragment key={position}>
                {position > 0 && '\n'}
                {inline(line)}
              </Fragment>
            ))}
          </p>
        ),
      )}
    </div>
  );
}
