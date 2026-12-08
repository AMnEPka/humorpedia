/** @jest-environment node */
import fs from 'fs';
import path from 'path';
import postcss from 'postcss';

// Page classes are also present in classic pages and constructor previews.
// A shared stylesheet must never style those classes without the opt-in owner.
test.each(['DesignPilot.css', 'tokens.css'])('%s scopes every product rule to the public pilot or its owned portal', filename => {
  const stylesheet = postcss.parse(fs.readFileSync(path.join(__dirname, filename), 'utf8'));
  // Only the two scrollbar rules need to reach above the pilot's own element.
  const scrollbarSelectors = ['html:has(.hp-p4)', 'html:has(.hp-p4) body[data-scroll-locked]'];
  const leakingSelectors = [];
  stylesheet.walkRules(rule => {
    for (const selector of rule.selectors) {
      const value = selector.trim();
      if (filename === 'DesignPilot.css' && scrollbarSelectors.includes(value)) continue;
      if (!/^\.hp-p4(?:-portal)?(?=[\s[.:#>]|$)/.test(value)) leakingSelectors.push(selector);
    }
  });
  expect(leakingSelectors).toEqual([]);
});

function luminance(hex) {
  const channels = hex.slice(1).match(/../g).map(value => parseInt(value, 16) / 255)
    .map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
  return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
}

test.each(['light', 'dark'])('%s season status colors keep ordinary table text above 4.5:1 contrast', theme => {
  const tokens = {};
  postcss.parse(fs.readFileSync(path.join(__dirname, 'tokens.css'), 'utf8')).walkRules(rule => {
    if (rule.selector.includes("[data-theme='dark']") !== (theme === 'dark')) return;
    rule.walkDecls(declaration => { tokens[declaration.prop] = declaration.value; });
  });
  for (const status of ['success', 'warning', 'champion']) {
    const ink = tokens[`--hp-${status}-text`];
    const surface = tokens[`--hp-${status}-surface`];
    expect(ink).toMatch(/^#[0-9a-f]{6}$/i);
    expect(surface).toMatch(/^#[0-9a-f]{6}$/i);
    const values = [luminance(ink), luminance(surface)].sort((left, right) => right - left);
    expect((values[0] + 0.05) / (values[1] + 0.05)).toBeGreaterThanOrEqual(4.5);
  }
});
