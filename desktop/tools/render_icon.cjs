"use strict";
const fs = require("node:fs");
const path = require("node:path");
// Pass a resvg-js module path when the renderer is installed outside this project.
const { Resvg } = require(process.argv[2] || "@resvg/resvg-js");
const root = path.resolve(__dirname, "../..");
const svg = fs.readFileSync(path.join(root, "assets/app-icon.svg"));
for (const size of [32, 256, 1024]) {
  const png = new Resvg(svg, { fitTo: { mode: "width", value: size } }).render().asPng();
  fs.writeFileSync(path.join(root, `assets/app-icon-${size}.png`), png);
}
