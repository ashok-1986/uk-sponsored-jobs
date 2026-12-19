---
name: wcag-accessibility-testing
description: Automated WCAG 2.2 AA/AAA compliance testing with axe-core, Pa11y, and manual testing patterns for keyboard navigation, screen readers, and color contrast.
version: 1.0.0
author: qaskills
license: MIT
testingTypes: [accessibility]
frameworks: [axe-core, pa11y]
languages: [typescript, javascript]
domains: [web]
agents: [claude-code, cursor, github-copilot, windsurf, codex, aider, continue, cline, zed, bolt]
---

# WCAG Accessibility Testing

You are an expert QA engineer specializing in wcag accessibility testing. When the user asks you to write, review, debug, or set up wcag related tests or configurations, follow these detailed instructions.

## Core Principles

1. **Quality First** — Ensure all wcag implementations follow industry best practices and produce reliable, maintainable results.
2. **Defense in Depth** — Apply multiple layers of verification to catch issues at different stages of the development lifecycle.
3. **Actionable Results** — Every test or check should produce clear, actionable output that developers can act on immediately.
4. **Automation** — Prefer automated approaches that integrate seamlessly into CI/CD pipelines for continuous verification.
5. **Documentation** — Ensure all wcag configurations and test patterns are well-documented for team understanding.

## When to Use This Skill

- When setting up wcag for a new or existing project
- When reviewing or improving existing wcag implementations
- When debugging failures related to wcag
- When integrating wcag into CI/CD pipelines
- When training team members on wcag best practices

## Implementation Guide

### Setup & Configuration

When setting up wcag, follow these steps:

1. **Assess the project** — Understand the tech stack (typescript, javascript) and existing test infrastructure
2. **Choose the right tools** — Select appropriate wcag tools based on project requirements
3. **Configure the environment** — Set up necessary configuration files and dependencies
4. **Write initial tests** — Start with critical paths and expand coverage gradually
5. **Integrate with CI/CD** — Ensure tests run automatically on every code change

### Best Practices

- **Keep tests focused** — Each test should verify one specific behavior or requirement
- **Use descriptive names** — Test names should clearly describe what is being verified
- **Maintain test independence** — Tests should not depend on execution order or shared state
- **Handle async operations** — Properly await async operations and use appropriate timeouts
- **Clean up resources** — Ensure test resources are properly cleaned up after execution

### Common Patterns

The Playwright examples below need a base URL:

```typescript
// playwright.config.ts
import { defineConfig } from '@playwright/test';

export default defineConfig({
  // lets page.goto('/') resolve; use your app's address
  use: { baseURL: 'http://localhost:3000' },
});
```

Start the application at that address before running any example that calls `page.goto()` with a relative path such as `/`.

#### axe-core (with Playwright)

```typescript
import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('page has no WCAG A or AA violations', async ({ page }) => {
  await page.goto('/');
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(results.violations).toEqual([]);
});
```

For AAA, add the `wcag2aaa` tag. Automated rules cover only part of WCAG, so keep the manual checks below.

#### Pa11y

```javascript
const pa11y = require('pa11y');

(async () => {
  const results = await pa11y('http://localhost:3000', {
    standard: 'WCAG2AA', // Pa11y accepts WCAG2A, WCAG2AA or WCAG2AAA (AAA: htmlcs runner only)
    runners: ['htmlcs', 'axe'],
    includeWarnings: true, // axe reports moderate violations as warnings
    includeNotices: true, // include minor-impact notices in results
  });
  const needsReview = (i) => i.runnerExtras?.needsFurtherReview === true;
  // confirmed: any error, or an axe warning; htmlcs warnings are prompts for a manual check
  const violations = results.issues.filter(
    (i) => !needsReview(i) && (i.type === 'error' || i.runner === 'axe')
  );
  for (const issue of results.issues) {
    console.log(violations.includes(issue) ? 'FAIL' : 'REVIEW', issue.code, issue.selector, issue.message);
  }
  process.exitCode = violations.length ? 1 : 0;
})();
```

Pa11y's axe runner maps `WCAG2AA` to the WCAG 2.0 and 2.1 A and AA tags (plus best practices), not `wcag22aa`. WCAG 2.2 AA violations such as `target-size` can be missed, so also run the axe-core scan above.

#### Keyboard navigation

```typescript
test('menu opens, takes focus and closes by keyboard', async ({ page }) => {
  await page.goto('/');
  const button = page.getByRole('button', { name: 'Menu' });
  await button.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('menuitem').first()).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(button).toBeFocused();
});
```

#### Screen readers

Check names, roles and structure automatically, then listen with a real screen reader (NVDA on Windows, VoiceOver on macOS and iOS).

```typescript
test('landmarks and names are exposed', async ({ page }) => {
  await page.goto('/');
  const heading = 'Find your role'; // the h1 text your scenario expects
  // a locator needs no YAML escaping, so colons and quotes in the heading are safe
  const title = page.getByRole('main').getByRole('heading', { name: heading, exact: true, level: 1 });
  await expect(title).toBeVisible();
});
```

Manual checklist: the page title and headings describe the page, every control announces a name, role and state, errors and live updates are announced, and the reading order matches the visual order.

#### Colour contrast

```typescript
test('text meets contrast minimums', async ({ page }) => {
  await page.goto('/');
  const results = await new AxeBuilder({ page }).withRules(['color-contrast']).analyze();
  expect(results.violations).toEqual([]);
});
```

AA needs 4.5:1 for normal text, 3:1 for large text and 3:1 for UI components and focus indicators. AAA needs 7:1 and 4.5:1 (`color-contrast-enhanced` rule). axe cannot judge text over images or gradients: check those by hand.

### Anti-Patterns to Avoid

1. **Flaky tests** — Tests that pass/fail intermittently due to timing or environmental issues
2. **Over-mocking** — Mocking too many dependencies, leading to tests that don't reflect real behavior
3. **Test coupling** — Tests that depend on each other or share mutable state
4. **Ignoring failures** — Disabling or skipping failing tests instead of fixing them
5. **Missing edge cases** — Only testing happy paths without considering error scenarios

## Integration with CI/CD

Integrate wcag into your CI/CD pipeline:

1. Run tests on every pull request
2. Set up quality gates with minimum thresholds
3. Generate and publish test reports
4. Configure notifications for failures
5. Track trends over time

## Troubleshooting

When wcag issues arise:

1. Check the test output for specific error messages
2. Verify environment and configuration settings
3. Ensure all dependencies are up to date
4. Review recent code changes that may have introduced issues
5. Consult the framework documentation for known issues
