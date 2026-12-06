function editDistance(input: string, target: string): number {
  const row = Array.from({ length: target.length + 1 }, (_, i) => i);
  for (let i = 0; i < input.length; i++) {
    let diagonal = row[0];
    row[0] = i + 1;
    for (let j = 0; j < target.length; j++) {
      const above = row[j + 1];
      row[j + 1] = Math.min(
        above + 1,
        row[j] + 1,
        diagonal + Number(input[i] !== target[j]),
      );
      diagonal = above;
    }
  }
  return row[target.length];
}

export function suggestRoutes(
  pathname: string,
  routes: readonly string[],
): string[] {
  const input = pathname
    .trim()
    .replace(/^\/+|\/+$/g, "")
    .toLowerCase();
  if (!input) return [];

  // Allow one edit per three characters, up to three edits for long paths.
  const limit = Math.min(3, Math.max(1, Math.ceil(input.length / 3)));
  return [...new Set(routes)]
    .filter(
      (path) => path.startsWith("/") && path !== "/" && !/[:*]/.test(path),
    )
    .filter((path) => Math.abs(path.length - 1 - input.length) <= limit)
    .map((path) => ({
      path,
      distance: editDistance(input, path.slice(1).toLowerCase()),
    }))
    .filter(({ distance }) => distance <= limit)
    .sort((a, b) => a.distance - b.distance)
    .slice(0, 3)
    .map(({ path }) => path);
}
