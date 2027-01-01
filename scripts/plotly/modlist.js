// Prints the npm packages esbuild puts into the annzarro Plotly bundle, one name per line.
// Run by scripts/build-plotly-bundle.sh after the bundle build (lib/index-strict-annzarro.js exists then):
//   node modlist.js <plotly.js checkout>
// It bundles the same entry with plotly.js's own esbuild configuration, in memory, and reads the inputs that have bytes
// in the output. Not part of the bundle; only feeds scripts/plotly_licences.py.
const path = require('path');

const root = path.resolve(process.argv[2]);
process.chdir(root);
const { build } = require(path.join(root, 'node_modules', 'esbuild'));
const { esbuildConfig } = require(path.join(root, 'esbuild-config.js'));

build({
  ...esbuildConfig,
  entryPoints: [path.join(root, 'lib/index-strict-annzarro.js')],
  outfile: 'modlist.js',
  minify: true,
  write: false,
  metafile: true,
  logLevel: 'error'
}).then(({ metafile }) => {
  const found = new Set();
  for (const output of Object.values(metafile.outputs)) {
    for (const [file, { bytesInOutput }] of Object.entries(output.inputs)) {
      // the last node_modules folder of the path is the package's own (nested installs)
      const hit = file.match(/^.*node_modules\/((?:@[^/]+\/)?[^/]+)\//);
      if (hit && bytesInOutput > 0) found.add(hit[1]);
    }
  }
  console.log([...found].sort().join('\n'));
}).catch((err) => { console.error(err); process.exit(1); });
