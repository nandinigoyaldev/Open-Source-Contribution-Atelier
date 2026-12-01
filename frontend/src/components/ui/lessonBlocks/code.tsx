import React from "react";
import { CodeSnippet } from "./CodeSnippet";
import { ArchitectureViewer } from "../../docs/ArchitectureViewer";
import type { LessonBlockHandler } from "./types";

const ENTITIES: Record<string, string> = {
  "&lt;": "<",
  "&gt;": ">",
  "&amp;": "&",
  "&nbsp;": "\u00a0",
};

/**
 * The lesson source is sanitized as HTML before it gets here, which leaves `>`, `<` and `&` in
 * code as `&gt;`, `&lt;` and `&amp;`. Code is rendered as plain text, so turn them back to what
 * the author wrote. Otherwise `echo hi > out.txt` is shown, and copied, as `echo hi &gt; out.txt`.
 */
export function decodeCodeEntities(code: string): string {
  return code.replace(/&(?:lt|gt|amp|nbsp);/g, (entity) => ENTITIES[entity]);
}

/** Fenced code: ```lang ... ```. `mermaid` fences render as a diagram. */
export const codeFenceBlock: LessonBlockHandler = {
  id: "code-fence",
  priority: 200,
  render: ({ lines, line, index }) => {
    if (!line.trim().startsWith("```")) return null;

    const langMatch = line.trim().match(/^```([a-zA-Z0-9_-]+)/);
    const lang = langMatch ? langMatch[1].toLowerCase() : "";

    let codeContent = "";
    let next = index + 1;
    while (next < lines.length && !lines[next].trim().startsWith("```")) {
      codeContent += lines[next] + "\n";
      next++;
    }
    next++; // skip closing ```

    if (lang === "mermaid") {
      return {
        node: <ArchitectureViewer chart={codeContent.trim()} />,
        next,
      };
    }

    return {
      node: (
        <CodeSnippet
          code={decodeCodeEntities(codeContent.trim())}
          lang={lang}
        />
      ),
      next,
    };
  },
};
