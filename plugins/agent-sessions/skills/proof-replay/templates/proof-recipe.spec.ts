// proof-recipe: 1
// ticket: TT-0000
// fact: <the one fact, same sentence as the ticket>
// expected: <the one observation that proves it>
// where: dev | staging | prod | other (<which>)
// persona: <persona name, never an e-mail or a password; "none" if anonymous>
// preconditions: <shape of the data needed, e.g. "at least one issued invoice">
// env: BASE_URL, TEST_USER_EMAIL, TEST_USER_PASSWORD
// mutation: none | own-data (creates and cleans its own data) | mutates
// playwright: 1.56.0
// first-run: <YYYY-MM-DD>, version <deployed tag or SHA>
import { test, expect } from '@playwright/test';

test('<the fact>', async ({ page }) => {
  await page.goto(process.env.BASE_URL!);
  // Sign in with process.env.TEST_USER_EMAIL / TEST_USER_PASSWORD, never a literal.
  // Then the path that was actually walked, with role and test-id locators.
  await expect(page.getByRole('heading')).toBeVisible();
  await page.screenshot({ path: 'proof.png', fullPage: true });
  console.log('observed at', page.url());
});
