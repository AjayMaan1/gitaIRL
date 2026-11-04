#!/usr/bin/env node
/**
 * Render one angle with the Remotion Node API: ONE bundle (webpack cache warm), ONE headless browser for the
 * reel and the three stills. Replaces four `npx remotion ...` invocations (each booted Node + Chrome and
 * re-loaded the bundle).
 *
 *   node scripts/render-angle.mjs --props <gita_verse.json> --out-dir <angle dir> --public-dir <dir>
 *        [--bundle-dir out/bundle] [--concurrency N] [--crf 20] [--x264-preset fast] [--jpeg-quality 85]
 *        [--reel-only | --stills-only] [--scale 1]
 *
 * Requires: npm i -D @remotion/bundler @remotion/renderer   (same version as `remotion`)
 */
import path from "node:path";
import fs from "node:fs";
import os from "node:os";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, renderStill, selectComposition } from "@remotion/renderer";

const argv = process.argv.slice(2);
const opt = (name, def) => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] && !argv[i + 1].startsWith("--") ? argv[i + 1] : def;
};
const flag = (name) => argv.includes(`--${name}`);

const propsPath = opt("props");
const outDir = opt("out-dir");
if (!propsPath || !outDir) {
  console.error("usage: render-angle.mjs --props <json> --out-dir <dir> [--public-dir <dir>] ...");
  process.exit(2);
}
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const publicDir = opt("public-dir", path.join(root, "public"));
const bundleDir = opt("bundle-dir", path.join(root, "out", "bundle"));
const concurrency = Number(opt("concurrency", String(Math.max(1, os.cpus().length))));
const crf = Number(opt("crf", "20"));
const x264Preset = opt("x264-preset", "fast");
const jpegQuality = Number(opt("jpeg-quality", "85"));
const scale = Number(opt("scale", "1"));
const inputProps = JSON.parse(fs.readFileSync(propsPath, "utf8"));

const STILLS = [
  ["InstagramStory", "gita-story.png"],
  ["InstagramStoryTeaser", "gita-story-teaser.png"],
  ["GitaVerseCover", "cover.png"],
];

const t0 = Date.now();
const timings = {};
const serveUrl = await bundle({
  entryPoint: path.join(root, "src", "index.ts"),
  publicDir,
  outDir: bundleDir,
  enableCaching: true,
});
timings.bundle = (Date.now() - t0) / 1000;

const browser = await openBrowser("chrome", { chromiumOptions: { gl: "angle" } });
try {
  if (!flag("stills-only")) {
    const t1 = Date.now();
    const composition = await selectComposition({ serveUrl, id: "GitaVerseDaily", inputProps, puppeteerInstance: browser });
    let last = -1;
    await renderMedia({
      composition, serveUrl, inputProps, codec: "h264", muted: true, concurrency, crf, x264Preset, jpegQuality, scale,
      outputLocation: path.join(outDir, "gita-irl-final.mp4"), puppeteerInstance: browser,
      onProgress: ({ progress }) => {
        const pct = Math.floor(progress * 10) * 10;
        if (pct !== last) { last = pct; process.stdout.write(`  reel ${pct}%\n`); }
      },
    });
    timings.reel = (Date.now() - t1) / 1000;
    timings.frames = composition.durationInFrames;
  }
  if (!flag("reel-only")) {
    for (const [id, file] of STILLS) {
      const t2 = Date.now();
      const composition = await selectComposition({ serveUrl, id, inputProps, puppeteerInstance: browser });
      await renderStill({ composition, serveUrl, inputProps, output: path.join(outDir, file), imageFormat: "png",
        puppeteerInstance: browser });
      timings[id] = (Date.now() - t2) / 1000;
    }
  }
} finally {
  await browser.close({ silent: true });
}
timings.total = (Date.now() - t0) / 1000;
console.log("RENDER_TIMINGS " + JSON.stringify(timings));
