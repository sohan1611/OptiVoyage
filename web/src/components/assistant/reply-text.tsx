import { Fragment } from 'react';

function inline(text: string) {
  return text
    .split(/(\*\*[^*\r\n]+\*\*)/g)
    .map((part, index) =>
      index % 2 === 1 ? (
        <strong key={index}>{part.slice(2, -2)}</strong>
      ) : (
        <Fragment key={index}>{part}</Fragment>
      ),
    );
}

const bullet = /^\s*[-*•]\s+(.+)$/;

/** Renders only paragraphs, bullets and bold. All other characters stay as text. */
export function ReplyText({ text }: { text: string }) {
  const blocks: { kind: 'list' | 'paragraph'; lines: string[] }[] = [];
  let block: (typeof blocks)[number] | undefined;
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) {
      block = undefined;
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
        kind === 'list' ? (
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
