'use strict';
const fs = require('node:fs');
const path = require('node:path');
function prepareRuntime(resources, userData) {
  const source = path.join(resources, 'backend');
  const root = path.join(userData, 'library');
  const manifest = fs.readFileSync(path.join(source, 'runtime-manifest.json'), 'utf8');
  const marker = path.join(root, '.runtime-manifest.json');
  fs.mkdirSync(root, {recursive: true});
  if (!fs.existsSync(marker) || fs.readFileSync(marker, 'utf8') !== manifest) {
    fs.cpSync(source, root, {recursive: true});
    fs.writeFileSync(marker, manifest);
  }
  fs.mkdirSync(path.join(root, 'cache', 'matches'), {recursive: true});
  fs.mkdirSync(path.join(root, 'matches'), {recursive: true});
  fs.mkdirSync(path.join(root, 'state'), {recursive: true});
  const index = path.join(root, 'cache', 'index.json');
  if (!fs.existsSync(index)) fs.writeFileSync(index, JSON.stringify({schema: 'league-history/v1', updatedAt: new Date().toISOString(), matches: [], errorCount: 0}));
  return root;
}
module.exports = {prepareRuntime};
