// Render every machine of src/machines.js to an SVG file in docs/source/_machines/.
//
//   npm ci && npm run build     write the files
//   npm run check               fail if a file is not what the components give
//
// The files carry no number and no colour: the documentation fills the numbers in from an example it runs, and
// system-diagram.css colours the classes in both themes. `data-sources` is a digest of everything in this folder that
// shapes a drawing; tests/test_docs_system_diagram.py compares it with the tree, so a changed component cannot leave
// an old drawing behind where Node is not installed.
import { createHash } from "node:crypto";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { compile } from "svelte/compiler";
import { render } from "svelte/server";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "..", "source", "_machines");

registerHooks({
  load(url, context, next) {
    if (!url.endsWith(".svelte")) return next(url, context);
    const filename = fileURLToPath(url);
    const { js } = compile(readFileSync(filename, "utf8"), { filename, generate: "server" });
    return { format: "module", source: js.code, shortCircuit: true };
  },
});

/** The files a drawing is made from, in a fixed order. */
function sources() {
  const files = readdirSync(join(HERE, "src"), { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile() && /\.(js|svelte)$/.test(entry.name))
    .map((entry) => relative(HERE, join(entry.parentPath, entry.name)));
  return [...files, "package-lock.json"].sort();
}

function digest() {
  const hash = createHash("sha256");
  for (const file of sources()) hash.update(`${file}\0`).update(readFileSync(join(HERE, file)));
  return hash.digest("hex").slice(0, 16);
}

/** The gradients and patterns that nothing in the drawing refers to, out. */
function lean(markup) {
  return markup.replace(/<(linearGradient|radialGradient|pattern) id="([^"]+)".*?<\/\1>/gs, (whole, _, id) =>
    markup.includes(`url(#${id})`) ? whole : "",
  );
}

/** Svelte's markers and the indentation of the components, out; one group to a line, so that a diff can be read. */
function tidy(markup) {
  return lean(markup)
    .replace(/<!--.*?-->/gs, "")
    .replace(/\s*\n\s*/g, " ")
    .replace(/> +</g, "><")
    .replace(/(-?\d+\.\d{2})\d+/g, "$1")
    .replace(/(<g[ >]|<defs)/g, "\n$1")
    .trim();
}

const { default: Machine } = await import("./src/Machine.svelte");
const { machines } = await import("./src/machines.js");

const check = process.argv.includes("--check");
const version = digest();
const stale = [];
mkdirSync(OUT, { recursive: true });
for (const [name, props] of Object.entries(machines)) {
  const file = join(OUT, `${name}.svg`);
  const markup = `${tidy(render(Machine, { props: { ...props, version } }).body)}\n`;
  if (!check) writeFileSync(file, markup);
  else if (readFileSync(file, { encoding: "utf8", flag: "a+" }) !== markup) stale.push(name);
}
if (stale.length) {
  console.error(`Run npm run build in docs/drawings; out of date: ${stale.join(", ")}`);
  process.exit(1);
}
console.log(`${Object.keys(machines).length} drawings ${check ? "match" : "written"}, sources ${version}`);
