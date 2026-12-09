# Trace Delta for Playwright

**The test failed. The retry passed. Which step changed?**

Give Trace Delta two Playwright Test trace ZIPs. It aligns their recorded
steps and reports the first observable differences without opening two
timelines or uploading an artifact. No runtime dependencies beyond Python 3.10+.

```text
Trace Delta | 8 -> 9 steps
4 change(s), in aligned start order:
! [5:5] Checkout is ready  failed -> passed
+ [-:6] Submit mock order  passed
+ [-:7] Expect "toMatchObject"  passed
- [8:-] Worker Cleanup  passed
```

## Try it with the included example

```sh
python3 trace_delta.py demo/traces/failed.zip demo/traces/retry.zip
```

The example was captured with Playwright Test 1.58.2. The fixture ZIPs
contain only the minimal step events from that demo, not the original
trace resources. On Windows, use `py -3` in place of `python3` if needed.

## Compare your own attempts

1. In Playwright Test, enable one retry and collect both attempts. For a
   one-off run: `npx playwright test path/to/test.spec.ts --retries=1 --trace=on`.
   If your version supports it, use
   [`retain-on-failure-and-retries`](https://playwright.dev/docs/api/class-testoptions#test-options-trace)
   for regular CI. `on-first-retry` alone won't capture the initial failure.
2. Find the two `trace.zip` files under the test results or download the
   matching CI artifacts.
3. Put the failing attempt first and the passing retry second:

```sh
python3 trace_delta.py failed/trace.zip retry/trace.zip
python3 trace_delta.py failed/trace.zip retry/trace.zip --json
python3 trace_delta.py failed/trace.zip retry/trace.zip --min-ms 500 --min-pct 25
```

**How to read it:** `[5:5]` is step 5 in each recording, not a source
line. `!` is a changed outcome, `+` an added step, `-` a removed step,
and `~` a timing delta. Timing uses both thresholds (defaults: 250 ms
and 50% of baseline). Incomplete steps aren't treated as passes. Text
shows the first 20 changes; JSON includes all changes with schema
version 1. The command is diagnostic: exit 0 on a valid comparison,
including when differences are found; exit 2 for invalid input.

Only the `test.trace` member is read. The tool does not extract the ZIP,
read screenshots or network resources, output error bodies or arguments,
or make a network request. **Step titles can still contain private
data. Review them before sharing reports.**

## What it doesn't do

Trace Delta complements the [official Trace Viewer](https://playwright.dev/docs/trace-viewer),
which remains the place to inspect DOM snapshots, console errors and
network traffic. It compares **Playwright Test step recordings**, not
standalone `context.tracing` archives, videos, HAR files or screenshots.
It doesn't identify root cause or certify whether a test is flaky.
Repeated identical names and concurrent or nested steps may align
ambiguously, so compare the same test and project first. Input caps:
512 MiB per ZIP, 32 MiB for `test.trace`, 1 MiB per line, and 2,000 steps.

## Reproduce the demo

Requires Node.js and npm for this demo only; no browser installation is
needed. In a disposable checkout:

```sh
cd demo
npm install --no-save --no-package-lock @playwright/test@1.58.2
npx playwright test --config playwright.config.cjs
cd ..
python3 trace_delta.py demo/test-results/payment-checkout-becomes-ready/trace.zip demo/test-results/payment-checkout-becomes-ready-retry1/trace.zip
```

The demo deliberately fails once and passes on retry. It does not place a real order.

[Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
