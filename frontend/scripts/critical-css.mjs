import postcss from "postcss";

export function extractCriticalCss(cssText, htmlContent) {
  try {
    const root = postcss.parse(cssText);
    const criticalRoot = postcss.root();

    root.nodes?.forEach((node) => {
      if (node.type === "rule") {
        const sel = node.selector;
        // Keep document-level variables, resets, and typography in critical styles
        if (/^(html|body|:root|::|\*)/i.test(sel.trim())) {
          criticalRoot.append(node.clone());
          return;
        }

        const classMatches = sel.match(/\.([a-zA-Z0-9_\-\\:\/\[\]%#]+)/g);
        if (classMatches) {
          const cleanClasses = classMatches.map((c) =>
            c.slice(1).replace(/\\/g, ""),
          );
          const isUsed = cleanClasses.some((cls) => htmlContent.includes(cls));
          if (isUsed) {
            criticalRoot.append(node.clone());
          }
        }
      } else if (
        node.type === "atrule" &&
        (node.name === "media" || node.name === "supports")
      ) {
        const matchingChildren = [];
        node.nodes?.forEach((child) => {
          if (child.type === "rule") {
            const sel = child.selector;
            if (/^(html|body|:root|::|\*)/i.test(sel.trim())) {
              matchingChildren.push(child.clone());
              return;
            }
            const classMatches = sel.match(/\.([a-zA-Z0-9_\-\\:\/\[\]%#]+)/g);
            if (classMatches) {
              const cleanClasses = classMatches.map((c) =>
                c.slice(1).replace(/\\/g, ""),
              );
              if (cleanClasses.some((cls) => htmlContent.includes(cls))) {
                matchingChildren.push(child.clone());
              }
            }
          }
        });
        if (matchingChildren.length > 0) {
          const atRuleClone = node.clone({ nodes: [] });
          matchingChildren.forEach((mc) => atRuleClone.append(mc));
          criticalRoot.append(atRuleClone);
        }
      }
    });

    return criticalRoot.toString();
  } catch (err) {
    console.warn(
      "Could not extract critical CSS, falling back to full CSS:",
      err,
    );
    return "";
  }
}
