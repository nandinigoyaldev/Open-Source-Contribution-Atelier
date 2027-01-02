/**
 * A lesson's steps are its introduction followed by one step per section.
 * Sections are the "##" headings, or the "###" headings in a lesson that has no
 * "##" at all.
 */
export function lessonSections(markdown: string) {
  const found: Record<number, string[]> = { 2: [], 3: [] };
  let fence = "";
  for (const line of markdown.split(/\r?\n/)) {
    const marker = line.match(/^ {0,3}(`{3,}|~{3,})/)?.[1];
    if (marker) {
      if (!fence) fence = marker;
      else if (marker.startsWith(fence)) fence = "";
      continue;
    }
    const heading = !fence && line.match(/^ {0,3}(##|###)[ \t]+(.+?)[ \t#]*$/);
    if (heading) found[heading[1].length].push(heading[2]);
  }
  const level = found[2].length ? 2 : 3;
  return { level, titles: ["Introduction", ...found[level]] };
}

export function lessonStepTitles(markdown: string): string[] {
  return lessonSections(markdown).titles;
}
