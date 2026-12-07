// Exports the dspace-iplweb appearance engine's data for Turbo:
//   turbo/wyglad/presets.json  — the default theme, all presets, fonts
//   tests/dane/wyglad_wektory.json — colours per preset and mode, and the
//                                    contrast pairs, to check the Python port
// Run from the appearance build directory of dspace-iplweb (it has tsx):
//   make appearance-export ENGINE=~/path/to/overlay/src/app/appearance/engine
import { writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const engine = resolve(process.argv[2]);
const out = resolve(process.argv[3]);
const load = (name: string) => import(join(engine, `${name}.ts`));

const { PRESETS } = await load('presets');
const { DEFAULT_THEME } = await load('theme.model');
const { FONTS } = await load('fonts');
const { schemeColors, defaultScheme } = await load('palette');
const { contrastPairs } = await load('render');
const { validateTheme } = await load('validate');

writeFileSync(join(out, 'turbo/wyglad/presets.json'), JSON.stringify({
  default: DEFAULT_THEME,
  presets: PRESETS.map((p: { id: string, theme: unknown }) => ({ id: p.id, theme: p.theme })),
  fonts: FONTS,
}, null, 1) + '\n');

// the pairs Turbo paints too (turbo/wyglad/css.py)
const KEEP = ['text', 'muted text', 'links', 'links (hover)', 'text on surfaces (facets, table head, breadcrumbs, input addons)',
  'links on surfaces (breadcrumbs)', 'muted text on surfaces', 'header text', 'header links (hover)', 'menu text',
  'footer text', 'primary buttons', 'badges (primary)', 'badges (secondary)', 'pagination (current page)'];
const live = process.argv[4] ? [{ id: 'panel', theme: validateTheme(JSON.parse(process.argv[4])).theme }] : [];
const vectors = [...PRESETS, ...live].map((p: { id: string, theme: any }) => ({
  id: p.id,
  default: defaultScheme(p.theme),
  modes: Object.fromEntries(['light', 'dark'].map((mode) => [mode, {
    colors: schemeColors(p.theme, mode),
    pairs: contrastPairs(p.theme, mode).filter((x: any) => KEEP.includes(x.what)).map((x: any) => [x.what, x.fg, x.bg, x.min, Math.round(x.ratio * 1000) / 1000]),
  }])),
}));
writeFileSync(join(out, 'tests/dane/wyglad_wektory.json'), JSON.stringify(vectors) + '\n');
console.log(`presets: ${PRESETS.length}, vectors: ${vectors.length}`);
