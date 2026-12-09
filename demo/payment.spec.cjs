// Deterministic flaky-test demonstration, not an actual payment.
const { test, expect } = require('@playwright/test');

test('checkout becomes ready', async ({ request }, info) => {
  void request; // Start Playwright's trace fixture without a browser or network request.
  const checkout = await test.step('Load checkout', async () => ({
    ready: info.retry > 0,
  }));
  expect(checkout.ready, 'Checkout is ready').toBe(true);
  await test.step('Submit mock order', async () => {
    expect({ accepted: true }).toMatchObject({ accepted: true });
  });
});
