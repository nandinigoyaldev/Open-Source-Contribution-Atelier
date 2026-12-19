export interface LineRange {
  start: number;
  end: number;
}

export function getLineSnippet(content: string, lineNumber: number): string {
  const lines = content.split('\n');

  if (!Number.isInteger(lineNumber) || lineNumber < 1 || lineNumber > lines.length) {
    return '';
  }

  return lines[lineNumber - 1].trim() || '(blank line)';
}

export function getLineRange(
  content: string,
  lineNumber: number,
): LineRange | null {
  const lines = content.split('\n');

  if (!Number.isInteger(lineNumber) || lineNumber < 1 || lineNumber > lines.length) {
    return null;
  }

  const start = lines
    .slice(0, lineNumber - 1)
    .reduce((total, line) => total + line.length + 1, 0);

  return {
    start,
    end: start + lines[lineNumber - 1].length,
  };
}
