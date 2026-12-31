/**
 * A lesson's steps are its introduction followed by one step per "##" section.
 */
export function lessonStepTitles(markdown: string): string[] {
  const titles = ["Introduction"];
  let fence = "";
  for (const line of markdown.split(/\r?\n/)) {
    const marker = line.match(/^ {0,3}(`{3,}|~{3,})/)?.[1];
    if (marker) {
      if (!fence) fence = marker;
      else if (marker.startsWith(fence)) fence = "";
      continue;
    }
    const heading = !fence && line.match(/^ {0,3}##[ \t]+(.+?)[ \t#]*$/);
    if (heading) titles.push(heading[1]);
  }
  return titles;
}
