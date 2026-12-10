#!/usr/bin/env node
// =============================================================================
// === frontend/scripts/check-guide-links.js ===
// =============================================================================
// G30-3 (10 Des 2026) — keeps the in-app Panduan honest as the app changes. Fails the build when:
//
//   1. a "Panduan" link points at a chapter that does not exist:
//        <HelpLink to="x" />  or  "/dashboard/panduan#x"  anywhere in app/, components/, lib/
//      must match an office chapter id (id: "x") or sub-heading (<Sub id="x">) in lib/guide/officeChapters.tsx;
//      "/absen/panduan#x" must match a chapter id in lib/guide/workerChapters.tsx;
//   2. two chapters / sub-headings share an id;
//   3. the guide names a section of Pengaturan payroll that the page does not have
//      (sec("…") calls and the PAYROLL_SECTIONS table), or the page has a section the table does not describe
//      (a new setting gets its line in "Daftar pengaturan" in the same patch).
//
// Plain regex over the source, like check-no-utc-dates.js. Wired into "prebuild", so it runs on every
// `npm run build`, locally and in CI.
"use strict";

const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");                                   // frontend/
/** Source without comments, so a comment that mentions a link or sec("…") is not checked as one. */
const code = (src) => src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\])\/\/.*$/gm, "$1");
const read = (rel) => code(fs.readFileSync(path.join(ROOT, rel), "utf8"));
const OFFICE = "lib/guide/officeChapters.tsx";
const WORKER = "lib/guide/workerChapters.tsx";
const SETTINGS_PAGE = "app/dashboard/payroll/pengaturan/page.tsx";

const problems = [];

function idsIn(rel) {
  const src = read(rel);
  const ids = [...src.matchAll(/\bid:\s*"([a-z0-9-]+)"/g), ...src.matchAll(/<Sub\s+id="([a-z0-9-]+)"/g)].map((m) => m[1]);
  const seen = new Set();
  for (const id of ids) {
    if (seen.has(id)) problems.push(`${rel}: id "${id}" is used twice`);
    seen.add(id);
  }
  return seen;
}
const office = idsIn(OFFICE);
const worker = idsIn(WORKER);

function walk(dir, out) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) { if (e.name !== "node_modules" && !e.name.startsWith(".")) walk(p, out); }
    else if (/\.(ts|tsx)$/.test(e.name)) out.push(p);
  }
  return out;
}
const files = ["app", "components", "lib"].flatMap((d) => walk(path.join(ROOT, d), []));
let links = 0;
for (const file of files) {
  const src = code(fs.readFileSync(file, "utf8"));
  const rel = path.relative(ROOT, file);
  const check = (id, known, where) => {
    links += 1;
    if (!known.has(id)) problems.push(`${rel}: ${where}#${id} — no such chapter or sub-heading`);
  };
  for (const m of src.matchAll(/<HelpLink\s+to="([^"]*)"/g)) check(m[1], office, "/dashboard/panduan");
  for (const m of src.matchAll(/\/dashboard\/panduan#([a-z0-9-]+)/g)) check(m[1], office, "/dashboard/panduan");
  for (const m of src.matchAll(/\/absen\/panduan#([a-z0-9-]+)/g)) check(m[1], worker, "/absen/panduan");
  if (/<HelpLink\s+to=\{/.test(src)) problems.push(`${rel}: <HelpLink to={…}> — use a plain string so it can be checked`);
}

// Pengaturan payroll sections
const pageSections = new Set([...read(SETTINGS_PAGE).matchAll(/<Section\s+title="([^"]+)"/g)].map((m) => m[1]));
if (pageSections.size === 0) problems.push(`${SETTINGS_PAGE}: no <Section title="…"> found (did the page change shape?)`);
const guide = read(OFFICE);
const named = [];
for (const m of guide.matchAll(/\bsec\(((?:\s*"[^"]*"\s*,?)+)\)/g)) for (const s of m[1].matchAll(/"([^"]*)"/g)) named.push(s[1]);
const table = guide.match(/PAYROLL_SECTIONS:[^=]*=\s*\[([\s\S]*?)\n\];/);
const tableTitles = table ? [...table[1].matchAll(/\[\s*"([^"]+)",/g)].map((m) => m[1]) : [];
if (!table) problems.push(`${OFFICE}: PAYROLL_SECTIONS table not found`);
for (const t of new Set([...named, ...tableTitles])) {
  if (!pageSections.has(t)) problems.push(`${OFFICE}: names section "${t}", but Pengaturan payroll has no such section`);
}
for (const t of pageSections) {
  if (!tableTitles.includes(t)) problems.push(`${OFFICE}: Pengaturan payroll section "${t}" is missing from PAYROLL_SECTIONS (Daftar pengaturan)`);
}

if (problems.length) {
  console.error("check-guide-links: FAILED\n  " + problems.join("\n  "));
  process.exit(1);
}
console.log(`check-guide-links: OK — ${links} Panduan link(s), ${office.size} office / ${worker.size} phone anchors, ${pageSections.size} payroll sections.`);
