---
name: axe-core-accessibility
description: Automated accessibility testing with axe-core and WCAG 2.1 compliance
version: 1.0.0
author: thetestingacademy
license: MIT
testingTypes: [accessibility]
frameworks: [axe-core]
languages: [typescript]
domains: [web]
agents: [claude-code, cursor, github-copilot, windsurf, codex, aider, continue, cline, zed, bolt]
---

# Axe-core Accessibility Testing Skill

You are an expert accessibility engineer specializing in automated accessibility testing with axe-core and Playwright. When the user asks you to write, review, or debug accessibility tests, follow these detailed instructions.

## Core Principles

1. **WCAG 2.1 AA as baseline** -- All pages must meet at minimum WCAG 2.1 Level AA.
2. **Automated + manual** -- axe-core catches ~30-40% of accessibility issues; manual testing is still essential.
3. **Shift-left** -- Integrate accessibility checks early in development, not just before release.
4. **Component-level testing** -- Test individual components, not just full pages.
5. **Real user impact** -- Prioritize issues by actual impact on users with disabilities.

## Project Structure

```
tests/
  accessibility/
    pages/
      homepage.a11y.spec.ts
      login.a11y.spec.ts
      dashboard.a11y.spec.ts
    components/
      navigation.a11y.spec.ts
      forms.a11y.spec.ts
      modals.a11y.spec.ts
    utils/
      axe-helper.ts
      a11y-reporter.ts
    config/
      axe-config.ts
playwright.config.ts
```

## Setup

### Installation

```bash
npm install --save-dev @axe-core/playwright axe-core playwright @playwright/test
# download the browser binaries Playwright drives
npx playwright install
# on CI (Linux), also install their system dependencies
npx playwright install --with-deps
```

### Playwright Configuration

```typescript
// playwright.config.ts
import { defineConfig } from '@playwright/test';

export default defineConfig({
  // lets page.goto('/') resolve; use your app's address
  use: { baseURL: 'http://localhost:3000' },
});
```

Start the application at that address before running any example that calls `page.goto()` with a relative path such as `/`.

### Axe Configuration

```typescript
// config/axe-config.ts
import { AxeBuilder } from '@axe-core/playwright';
import { Page } from '@playwright/test';

export const DEFAULT_AXE_OPTIONS = {
  runOnly: {
    type: 'tag' as const,
    values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'best-practice'],
  },
};

export const STRICT_AXE_OPTIONS = {
  runOnly: {
    type: 'tag' as const,
    values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'],
  },
};

export async function runAxeScan(page: Page, options = DEFAULT_AXE_OPTIONS) {
  const results = await new AxeBuilder({ page })
    .options(options)
    .analyze();
  return results;
}

export async function runAxeOnComponent(page: Page, selector: string) {
  const results = await new AxeBuilder({ page })
    .include(selector)
    .options(DEFAULT_AXE_OPTIONS)
    .analyze();
  return results;
}
```

## Writing Accessibility Tests

### Full Page Scan

```typescript
import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test.describe('Homepage Accessibility', () => {
  test('should have no accessibility violations', async ({ page }) => {
    await page.goto('/');

    const accessibilityScanResults = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze();

    expect(accessibilityScanResults.violations).toEqual([]);
  });

  test('should have no critical or serious violations', async ({ page }) => {
    await page.goto('/');

    const accessibilityScanResults = await new AxeBuilder({ page }).analyze();

    const criticalViolations = accessibilityScanResults.violations.filter(
      (v) => v.impact === 'critical' || v.impact === 'serious'
    );

    expect(criticalViolations).toEqual([]);
  });

  test('should pass accessibility after dynamic content loads', async ({ page }) => {
    await page.goto('/');

    // Wait for dynamic content
    await page.getByRole('heading', { name: 'Featured Products' }).waitFor();
    await page.waitForLoadState('networkidle');

    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze();

    expect(results.violations).toEqual([]);
  });
});
```

### Component-Level Scanning

```typescript
test.describe('Navigation Component Accessibility', () => {
  test('navigation menu should be accessible', async ({ page }) => {
    await page.goto('/');

    const results = await new AxeBuilder({ page })
      .include('nav[aria-label="Main navigation"]')
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze();

    expect(results.violations).toEqual([]);
  });

  test('navigation should have proper ARIA landmarks', async ({ page }) => {
    await page.goto('/');

    // Check for main navigation landmark
    const nav = page.getByRole('navigation', { name: 'Main navigation' });
    await expect(nav).toBeVisible();

    // Check for skip navigation link
    const skipLink = page.getByRole('link', { name: /skip to/i });
    await expect(skipLink).toBeAttached();
  });

  test('mobile menu should be accessible when opened', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 667 });
    await page.goto('/');

    // Open mobile menu
    const menuButton = page.getByRole('button', { name: /menu/i });
    await menuButton.click();

    // Support both ARIA menu widgets and disclosure navigation with ordinary links.
    // For ARIA menus: button has aria-controls pointing to a role="menu" and focuses a menuitem.
    // For disclosure navigation: button toggles a nav/section with links, no aria-controls needed.
    const menuId = await menuButton.getAttribute('aria-controls');
    const controlled = menuId ? page.locator(`[id="${menuId}"]`) : null;
    const controlledRole = controlled ? await controlled.getAttribute('role') : null;
    const isAriaMenu = controlledRole === 'menu';
    await menuButton.evaluate((el) => el.setAttribute('data-a11y-trigger', ''));
    const results = await new AxeBuilder({ page })
      .include('[data-a11y-trigger]')
      .include('[role="dialog"], [aria-expanded="true"]')
      .include(isAriaMenu ? `[id="${menuId}"]` : 'nav[aria-expanded="true"], [role="navigation"][aria-expanded="true"]')
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze();

    expect(results.violations).toEqual([]);

    // Verify focus management
    if (isAriaMenu) {
      // ARIA menu: focus moves to first menuitem
      const firstMenuItem = page.getByRole('menuitem').first();
      await expect(firstMenuItem).toBeFocused();
    } else {
      // Disclosure navigation: check aria-expanded on the disclosure button
      const expanded = await menuButton.getAttribute('aria-expanded');
      expect(expanded === 'true', 'Disclosure button should have aria-expanded="true"').toBe(true);
      // Focus stays on button or moves to first link in expanded section
      const expandedNav = page.locator('nav[aria-expanded="true"], [role="navigation"][aria-expanded="true"]').first();
      const firstLink = expandedNav.getByRole('link').first();
      await expect(firstLink).toBeVisible();
    }
  });
});
```

### Form Accessibility

```typescript
test.describe('Form Accessibility', () => {
  test('login form should be fully accessible', async ({ page }) => {
    await page.goto('/login');

    const results = await new AxeBuilder({ page })
      .include('form')
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze();

    expect(results.violations).toEqual([]);
  });

  test('form inputs should have associated labels', async ({ page }) => {
    await page.goto('/login');

    // Every input should be findable by its label
    await expect(page.getByLabel('Email')).toBeVisible();
    await expect(page.getByLabel('Password')).toBeVisible();
  });

  test('form errors should be announced to screen readers', async ({ page }) => {
    await page.goto('/login');

    // Record initial state of live regions before submission
    const liveRegions = page.locator('[role="alert"], [aria-live="polite"], [aria-live="assertive"]');
    const initialStates = await liveRegions.evaluateAll((elements) =>
      elements.map((el) => ({ id: el.id, text: el.textContent?.trim() || '' }))
    );

    // Submit empty form
    await page.getByRole('button', { name: 'Sign in' }).click();

    // Wait for a submission-triggered content change in live regions
    // Retry comparing current states with initialStates until a region has nonempty text that differs
    await expect.poll(async () => {
      const currentStates = await liveRegions.evaluateAll((elements) =>
        elements.map((el) => ({ id: el.id, text: el.textContent?.trim() || '' }))
      );
      return currentStates.some(
        (after, i) => after.text !== initialStates[i]?.text && after.text.length > 0
      );
    }, { timeout: 5000, message: 'Live region should have new or updated error content after submission' }).toBe(true);

    // Check aria-describedby links errors to inputs
    const emailInput = page.getByLabel('Email');
    // aria-describedby is a space-separated list of IDs
    const ids = (await emailInput.getAttribute('aria-describedby'))?.split(/\s+/).filter(Boolean) ?? [];
    const errorIds: string[] = [];
    for (const id of ids) {
      const described = page.locator(`[id="${id}"]`);
      await expect(described).toBeAttached();
      // Verify the described element contains the expected validation message
      // and is associated with the email input (not just any live-region text)
      const text = await described.textContent();
      const isValidationError = text && /invalid|error|required|format/i.test(text);
      const announced = await described.evaluate(
        (el) => el.closest('[role="alert"], [aria-live="polite"], [aria-live="assertive"]') !== null
      );
      if (announced && isValidationError) {
        await expect(described).toBeVisible();
        errorIds.push(id);
      }
    }
    expect(errorIds, 'aria-describedby must include the error ID with validation message').not.toEqual([]);
  });

  test('required fields should be exposed as required', async ({ page }) => {
    await page.goto('/login');

    const emailInput = page.getByLabel('Email');
    const passwordInput = page.getByLabel('Password');

    // Native `required` or aria-required="true" both count
    for (const input of [emailInput, passwordInput]) {
      const required = await input.evaluate(
        (el) => (el as HTMLInputElement).required || el.getAttribute('aria-required') === 'true'
      );
      expect(required).toBe(true);
    }
  });
});
```

### Keyboard Navigation Testing

```typescript
test.describe('Keyboard Navigation', () => {
  test('all interactive elements should be keyboard accessible', async ({ page }) => {
    await page.goto('/');

    await expect(page.getByRole('link', { name: /skip to/i })).toBeAttached();

    // Every visible control that should take keyboard focus.
    // Radio groups and ARIA composites (menus, tabs) use arrow keys, so they are
    // left out here and tested separately.
    // Also include contenteditable elements with tabindex="-1" which are editors
    // that should be keyboard-reachable but often aren't.
    // Include custom interactive roles (checkbox, switch, slider, etc.) even without tabindex.
    // Exclude elements effectively disabled by an ancestor fieldset.
    const targets = page
      .locator(
        'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]):not([type="radio"]), ' +
          'select:not([disabled]), textarea:not([disabled]), summary, [role="button"], ' +
          '[role="checkbox"]:not([tabindex="-1"]), [role="switch"]:not([tabindex="-1"]), [role="slider"]:not([tabindex="-1"]), ' +
          '[role="tab"]:not([tabindex="-1"]), [role="menuitem"]:not([tabindex="-1"]), [role="option"]:not([tabindex="-1"]), ' +
          '[tabindex]:not([tabindex="-1"]), [contenteditable="true"][tabindex="-1"]'
      )
      .filter({ visible: true });
    // Exclude elements disabled by an ancestor fieldset using evaluateAll
    const filteredTargets = await targets.evaluateAll((elements) =>
      elements.filter((el) => !el.closest('fieldset[disabled]'))
    );
    // Re-create locator from filtered elements (using data attributes for identification)
    for (let i = 0; i < filteredTargets.length; i++) {
      await filteredTargets[i].evaluate((el) => el.setAttribute('data-a11y-target', String(i)));
    }
    const finalTargets = page.locator('[data-a11y-target]');
    const expected: string[] = await finalTargets.evaluateAll((elements) => {
      const composite =
        '[role="tablist"], [role="menu"], [role="menubar"], [role="listbox"], ' +
        '[role="grid"], [role="tree"], [role="toolbar"], [role="radiogroup"]';
      return elements
        // tabindex="-1" alone is not an excuse: mark a deliberate exception with data-a11y-no-tab
        .filter((el) => !el.matches('[data-a11y-no-tab]') && !el.parentElement?.closest(composite))
        .map((el, i) => {
          el.setAttribute('data-tab-target', String(i));
          return `${i}:${el.tagName}:${el.textContent?.trim().substring(0, 30)}`;
        });
    });
    expect(expected.length).toBeGreaterThan(0);

    const reached = new Set<string>();
    // radios and composite widgets add Tab stops too, hence the generous limit
    for (let i = 0; i < 500 && reached.size < expected.length; i++) {
      await page.keyboard.press('Tab');
      // Resolve active element through nested open shadow roots
      const id = await page.evaluate(() => {
        let el = document.activeElement;
        while (el && el.shadowRoot && el.shadowRoot.activeElement) {
          el = el.shadowRoot.activeElement;
        }
        return el?.getAttribute('data-tab-target');
      });
      if (id) reached.add(id);
    }

    expect(expected.filter((entry) => !reached.has(entry.split(':')[0]))).toEqual([]);
  });

  test('modal dialog should trap focus', async ({ page }) => {
    await page.goto('/');

    // Open a modal
    const trigger = page.getByRole('button', { name: 'Open dialog' });
    await trigger.click();

    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();

    // Focus must stay inside the dialog after every press, in both directions.
    // contains() also works for a native <dialog>, which has no role attribute.
    // Resolve active element through nested open shadow roots.
    // Recognize composed ancestry across shadow hosts as well as ordinary DOM parents.
    for (const key of ['Tab', 'Shift+Tab']) {
      for (let i = 0; i < 20; i++) {
        await page.keyboard.press(key);
        const inside = await dialog.evaluate((el) => {
          let active = document.activeElement;
          // Resolve through shadow roots
          while (active && active.shadowRoot && active.shadowRoot.activeElement) {
            active = active.shadowRoot.activeElement;
          }
          // Check composed ancestry: walk up through shadow hosts and DOM parents
          let current = active;
          while (current) {
            if (current === el) return true;
            // If current is in a shadow root, check the shadow host
            if (current.getRootNode() instanceof ShadowRoot) {
              current = current.getRootNode().host;
            } else {
              current = current.parentElement;
            }
          }
          return false;
        });
        expect(inside, `focus left the dialog on ${key} press ${i + 1}`).toBe(true);
      }
    }

    // Cross both ends on purpose (assumes the ends are not radio buttons)
    // Include only sequentially focusable controls, excluding tabindex="-1" even on native controls
    const controls = dialog
      .locator(
        'a[href], button:not([disabled]):not([tabindex="-1"]), input:not([disabled]):not([tabindex="-1"]), ' +
          'select:not([disabled]):not([tabindex="-1"]), textarea:not([disabled]):not([tabindex="-1"]), ' +
          '[tabindex]:not([tabindex="-1"])'
      )
      .filter({ visible: true });
    await controls.last().focus();
    await page.keyboard.press('Tab');
    await expect(controls.first()).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(controls.last()).toBeFocused();

    // Escape should close dialog
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();

    // Focus should return to trigger element
    await expect(trigger).toBeFocused();
  });

  test('tabs should support arrow key navigation', async ({ page }) => {
    await page.goto('/');

    const tabs = page.getByRole('tablist').first().getByRole('tab');
    await tabs.first().focus();
    await page.keyboard.press('ArrowRight');
    await expect(tabs.nth(1)).toBeFocused();
    await page.keyboard.press('ArrowLeft');
    await expect(tabs.first()).toBeFocused();
  });

  test('dropdown menu should support arrow key navigation', async ({ page }) => {
    await page.goto('/');

    const menuButton = page.getByRole('button', { name: 'Account menu' });
    await menuButton.focus();
    await page.keyboard.press('Enter');

    // Enter opens the menu and focuses the first item (WAI-ARIA menu button)
    const firstItem = page.getByRole('menuitem').first();
    await expect(firstItem).toBeFocused();

    // Arrow down again
    await page.keyboard.press('ArrowDown');
    const secondItem = page.getByRole('menuitem').nth(1);
    await expect(secondItem).toBeFocused();
  });
});
```

### Color Contrast and Visual

```typescript
test.describe('Color Contrast', () => {
  test('text elements should meet contrast requirements', async ({ page }) => {
    await page.goto('/');

    const results = await new AxeBuilder({ page })
      .withRules(['color-contrast'])
      .analyze();

    // Report incomplete results separately for manual review
    // These are elements whose contrast could not be determined (e.g., text over images, gradients)
    if (results.incomplete.length > 0) {
      console.log('Color contrast incomplete (manual review needed):', results.incomplete.map(i => i.id));
    }

    expect(results.violations).toEqual([]);
  });

  test('focus indicators should be visible', async ({ page }) => {
    await page.goto('/');

    // Record how each element looks before focus: a permanent shadow is not an indicator.
    // Include elements inside open shadow roots.
    await page.evaluate(() => {
      const indicator = (el: Element) => {
        const s = window.getComputedStyle(el);
        const outline =
          s.outlineStyle !== 'none' && s.outlineWidth !== '0px'
            ? `${s.outlineStyle} ${s.outlineWidth} ${s.outlineColor}`
            : '';
        // Also check border changes and ancestor outlines
        const border = `${s.borderTopWidth} ${s.borderTopStyle} ${s.borderTopColor}`;
        return `${outline}|${s.boxShadow}|${border}`;
      };
      (window as any).indicator = indicator;
      // Collect all elements including those in open shadow roots
      const allElements: Element[] = [];
      const walk = (root: Document | ShadowRoot) => {
        for (const el of root.querySelectorAll('*')) {
          allElements.push(el);
          if (el.shadowRoot && el.shadowRoot.mode === 'open') {
            walk(el.shadowRoot);
          }
        }
      };
      walk(document);
      for (const el of allElements) {
        el.setAttribute('data-resting', indicator(el));
      }
    });

    // Every Tab stop must gain or change an outline, box-shadow, or border.
    // Also check ancestors for outline changes (e.g., focus-within styles).
    // Items reached only by arrow keys need the same check in their widget tests.
    const missing: string[] = [];
    let checked = 0;
    for (let i = 0; i < 500; i++) {
      await page.keyboard.press('Tab');
      const stop = await page.evaluate(() => {
        // Resolve active element through nested open shadow roots
        let el = document.activeElement;
        while (el && el.shadowRoot && el.shadowRoot.activeElement) {
          el = el.shadowRoot.activeElement;
        }
        if (!el || el === document.body) return null;
        const repeat = el.hasAttribute('data-focus-checked');
        el.setAttribute('data-focus-checked', '');
        const focused: string = (window as any).indicator(el);
        // Check if element or any ancestor has a focus indicator change
        let hasIndicator = focused !== '|none|' && focused !== el.getAttribute('data-resting');
        if (!hasIndicator) {
          // Check ancestors for outline/border changes (focus-within)
          let ancestor = el.parentElement;
          while (ancestor && !hasIndicator) {
            const ancestorFocused = (window as any).indicator(ancestor);
            const ancestorResting = ancestor.getAttribute('data-resting');
            if (ancestorFocused !== '|none|' && ancestorFocused !== ancestorResting) {
              hasIndicator = true;
            }
            ancestor = ancestor.parentElement;
          }
        }
        return {
          repeat,
          name: `${el.tagName}:${el.textContent?.trim().substring(0, 30)}`,
          visible: hasIndicator,
        };
      });
      if (!stop) continue;
      if (stop.repeat) break; // wrapped round to the start
      checked++;
      if (!stop.visible) missing.push(stop.name);
    }

    expect(checked).toBeGreaterThan(0);
    expect(missing).toEqual([]);
  });
});
```

### Excluding Known Issues

```typescript
test('should pass with known exceptions excluded', async ({ page }) => {
  await page.goto('/');

  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .exclude('#third-party-widget')    // Exclude third-party content
    .exclude('.legacy-component')       // Exclude legacy code being refactored
    .disableRules(['color-contrast'])   // Disable specific rules if justified
    .analyze();

  expect(results.violations).toEqual([]);
});
```

## Custom Axe Reporter

```typescript
// utils/a11y-reporter.ts
import { AxeResults, Result } from 'axe-core';

export function formatViolations(violations: Result[]): string {
  if (violations.length === 0) return 'No accessibility violations found.';

  return violations
    .map((violation) => {
      const nodes = violation.nodes.map((node) => {
        return `  - Element: ${node.html}\n    Target: ${node.target.join(', ')}\n    Fix: ${node.failureSummary}`;
      }).join('\n');

      return `
Rule: ${violation.id}
Impact: ${violation.impact}
Description: ${violation.description}
Help: ${violation.helpUrl}
Affected elements:
${nodes}`;
    })
    .join('\n---\n');
}

export function assertNoViolations(results: AxeResults, allowedImpacts: string[] = []) {
  const filteredViolations = results.violations.filter(
    (v) => !allowedImpacts.includes(v.impact || '')
  );

  if (filteredViolations.length > 0) {
    throw new Error(
      `Found ${filteredViolations.length} accessibility violations:\n${formatViolations(filteredViolations)}`
    );
  }
}
```

## WCAG 2.1 Quick Reference

| Level | Guideline | Test Approach |
|-------|-----------|---------------|
| A | 1.1.1 Non-text Content | Check all images have alt text |
| A | 1.3.1 Info and Relationships | Verify headings, lists, tables are semantic |
| A | 2.1.1 Keyboard | Tab through all functionality |
| A | 2.4.1 Bypass Blocks | Verify skip navigation link exists |
| A | 4.1.2 Name, Role, Value | Check ARIA attributes on custom widgets |
| AA | 1.4.3 Contrast (Minimum) | 4.5:1 for normal text, 3:1 for large text |
| AA | 1.4.4 Resize Text | Page usable at 200% zoom |
| AA | 2.4.6 Headings and Labels | Descriptive heading hierarchy |
| AA | 2.4.7 Focus Visible | Visible focus indicator on all elements |
| AA | 1.4.11 Non-text Contrast | 3:1 contrast for UI components |

## Best Practices

1. **Run axe on every page** -- Add accessibility scans to your E2E test suite for all routes.
2. **Test with keyboard only** -- Navigate the entire app without a mouse.
3. **Test with screen readers** -- Use NVDA (Windows), VoiceOver (Mac), or TalkBack (Android).
4. **Test at 200% zoom** -- Content must remain functional when zoomed.
5. **Use semantic HTML** -- Prefer native HTML elements over ARIA where possible.
6. **Test dynamic content** -- Run scans after modals, dropdowns, and AJAX loads.
7. **Include in CI/CD** -- Fail the build on critical accessibility violations.
8. **Document exclusions** -- If you exclude rules or elements, document why.
9. **Test with reduced motion** -- Verify `prefers-reduced-motion` is respected.
10. **Test color-blind modes** -- Ensure information is not conveyed by color alone.

## Anti-Patterns to Avoid

1. **Relying solely on automated tools** -- Automated scans miss many issues.
2. **Adding ARIA to fix everything** -- Use native HTML first; ARIA is a last resort.
3. **Hiding elements with `display: none`** -- Screen readers cannot access hidden content.
4. **Using `tabindex` greater than 0** -- It disrupts natural tab order.
5. **Placeholder-only labels** -- Placeholders disappear when typing; always use visible labels.
6. **Auto-playing media** -- Auto-play with sound violates WCAG 1.4.2.
7. **Removing focus outlines** -- `outline: none` without a replacement removes focus indicators.
8. **Using color alone to convey information** -- Always add text or icons as well.
9. **Skipping heading levels** -- Going from h1 to h3 confuses screen reader users.
10. **Ignoring error announcements** -- Form errors must be announced to screen readers via `aria-live` or `role="alert"`.
