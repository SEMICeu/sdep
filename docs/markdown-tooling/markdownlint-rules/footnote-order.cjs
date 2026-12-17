// House rule: footnotes are numbered in reading order, per section (a "##" or "###"
// heading, or an "<h1>" line, starts a new section). A reference is "**[n]**" (or
// "**[1][2]**"), a definition is a line that starts with "[n] ". Checks:
//   - The first reference of each number reads 1, 2, 3, ... (no "[9]" before "[5]")
//   - The definitions are in ascending order
//   - Every reference has a definition in its section, and every definition a reference
// A section may restart at **[1]** once its footnotes are defined, when a second "[1] ..."
// follows (e.g. one run per bold sub-heading); otherwise **[1]** refers back. A cross-reference to another section ("see **[6]** in [Other
// section](#other)") is skipped. A section with a "{{placeholder}}" may define footnotes
// for generated content, so an unreferenced definition is allowed there.
// Not auto-fixable: renumbering needs a look at the text.
//
// Dependency-free on purpose: must load inside the davidanson/markdownlint-cli2 Docker
// image, which does not ship extra npm packages.

const REF_GROUP = /\*\*((?:\[\d+\])+)\*\*(?! in \[)/g;
const DEF = /^\[(\d+)\] /;
const SECTION = /^(#{2,3} |<h1>)/;

function stripInlineCode(line) {
  return line.replace(/`[^`]*`/g, "");
}

const PLACEHOLDER = /\{\{\s*[\w.]+\s*\}\}/;

function checkRun(run, generated, onError) {
  const { firstSeen, seen, defs } = run;

  firstSeen.forEach(([number, lineNumber], index) => {
    if (number !== index + 1) {
      onError({
        lineNumber,
        detail: `Footnote **[${number}]** should be **[${index + 1}]**: renumber in reading order`,
      });
    }
  });

  defs.forEach(([number, lineNumber], index) => {
    if (index > 0 && number <= defs[index - 1][0]) {
      onError({
        lineNumber,
        detail: `Footnote [${number}] comes after [${defs[index - 1][0]}]: put the definitions in ascending order`,
      });
    }
  });

  const defined = new Set(defs.map(([number]) => number));
  for (const [number, lineNumber] of firstSeen) {
    if (!defined.has(number)) {
      onError({ lineNumber, detail: `Footnote **[${number}]** has no "[${number}] ..." definition in its section` });
    }
  }
  if (generated) {
    return;
  }
  for (const [number, lineNumber] of defs) {
    if (!seen.has(number)) {
      onError({ lineNumber, detail: `Footnote [${number}] is defined, but no **[${number}]** in its section refers to it` });
    }
  }
}

function newRun() {
  return { firstSeen: [], seen: new Set(), defs: [] };
}

function checkSection(section, onError) {
  const generated = section.some(({ text }) => PLACEHOLDER.test(text));
  const firstDefs = section.filter(({ text }) => /^\[1\] /.test(text)).map(({ lineNumber }) => lineNumber);
  let run = newRun();

  for (const { text, lineNumber } of section) {
    for (const group of stripInlineCode(text).matchAll(REF_GROUP)) {
      for (const ref of group[1].matchAll(/\[(\d+)\]/g)) {
        const number = Number(ref[1]);
        // A new **[1]** after the definitions of this run starts the next run, when a
        // later "[1] ..." defines it; otherwise it refers back to the first one
        const restarts = firstDefs.some((defLine) => defLine > lineNumber);
        if (number === 1 && run.seen.has(1) && run.defs.length > 0 && restarts) {
          checkRun(run, generated, onError);
          run = newRun();
        }
        if (!run.seen.has(number)) {
          run.seen.add(number);
          run.firstSeen.push([number, lineNumber]);
        }
      }
    }
    const def = text.match(DEF);
    if (def) {
      run.defs.push([Number(def[1]), lineNumber]);
    }
  }
  checkRun(run, generated, onError);
}

module.exports = {
  names: ["footnote-order"],
  description: "Footnotes are numbered in reading order, per section",
  tags: ["custom", "footnote"],
  parser: "none",
  function: function footnoteOrder(params, onError) {
    let inFence = false;
    let fenceChar = "";
    let section = [];

    params.lines.forEach((line, index) => {
      const fence = line.match(/^\s*(`{3,}|~{3,})/);
      if (fence) {
        const char = fence[1][0];
        if (!inFence) {
          inFence = true;
          fenceChar = char;
        } else if (char === fenceChar) {
          inFence = false;
          fenceChar = "";
        }
        return;
      }
      if (inFence) {
        return;
      }
      if (SECTION.test(line)) {
        checkSection(section, onError);
        section = [];
      }
      section.push({ text: line, lineNumber: index + 1 });
    });
    checkSection(section, onError);
  },
};
