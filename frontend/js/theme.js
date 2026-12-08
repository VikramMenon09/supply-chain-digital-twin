// Colours come from CSS custom properties (css/theme.css, css/app.css); read once and cached.
const cache = new Map();
export function cssVar(name) {
  if (!cache.has(name)) cache.set(name, getComputedStyle(document.documentElement).getPropertyValue(name).trim());
  return cache.get(name);
}
export const lossRamp = () => [1, 2, 3, 4, 5].map((i) => cssVar(`--loss-${i}`));
