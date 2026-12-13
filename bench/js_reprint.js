// Re-emit each JavaScript file with the TypeScript printer (new layout, comments dropped).
// stdin: a JSON list of paths. Usage: node js_reprint.js strip|keep OUT.json
const ts = require("typescript"); const fs = require("fs");
const files = JSON.parse(fs.readFileSync(0, "utf8"));
const out = {};
const printer = ts.createPrinter({ removeComments: process.argv[2] !== "keep", newLine: ts.NewLineKind.LineFeed });
for (const f of files) {
  const text = fs.readFileSync(f, "utf8");
  const sf = ts.createSourceFile("f.jsx", text, ts.ScriptTarget.Latest, true, ts.ScriptKind.JSX);
  if (sf.parseDiagnostics.length) continue;
  out[f] = printer.printFile(sf);
}
fs.writeFileSync(process.argv[3], JSON.stringify(out));
