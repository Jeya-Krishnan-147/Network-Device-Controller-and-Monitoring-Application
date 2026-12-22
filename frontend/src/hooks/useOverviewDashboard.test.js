import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createAutoRefreshBinding,
  hasRefreshIntervalElapsed,
} from './useOverviewDashboard.js';

function createFakeDocument(initialState = 'visible') {
  const listeners = new Map();
  return {
    visibilityState: initialState,
    listenerCount(eventName) {
      return (listeners.get(eventName) ?? new Set()).size;
    },
    addEventListener(eventName, handler) {
      if (!listeners.has(eventName)) {
        listeners.set(eventName, new Set());
      }
      listeners.get(eventName).add(handler);
    },
    removeEventListener(eventName, handler) {
      listeners.get(eventName)?.delete(handler);
    },
    dispatchVisibility(nextState) {
      this.visibilityState = nextState;
      for (const handler of listeners.get('visibilitychange') ?? []) {
        handler();
      }
    },
  };
}

test('hasRefreshIntervalElapsed checks positive interval and last attempt timestamp', () => {
  assert.equal(hasRefreshIntervalElapsed(0, 30, 50_000), false);
  assert.equal(hasRefreshIntervalElapsed(10_000, 0, 100_000), false);
  assert.equal(hasRefreshIntervalElapsed(10_000, 30, 39_999), false);
  assert.equal(hasRefreshIntervalElapsed(10_000, 30, 40_000), true);
  assert.equal(hasRefreshIntervalElapsed(10_000, 15, 25_000), true);
});

test('createAutoRefreshBinding polls on selected interval and resets when interval changes', (t) => {
  let currentNow = 1_000;
  let lastAttemptAt = 1_000;
  let refreshCount = 0;
  const doc = createFakeDocument('visible');

  t.mock.timers.enable({ apis: ['setInterval'], now: currentNow });

  const cleanup15 = createAutoRefreshBinding({
    intervalSeconds: 15,
    onRefresh: () => {
      refreshCount += 1;
      lastAttemptAt = currentNow;
    },
    getLastAttemptAt: () => lastAttemptAt,
    now: () => currentNow,
    timerApi: globalThis,
    doc,
  });

  currentNow += 14_999;
  t.mock.timers.tick(14_999);
  assert.equal(refreshCount, 0);

  currentNow += 1;
  t.mock.timers.tick(1);
  assert.equal(refreshCount, 1);

  cleanup15();
  assert.equal(doc.listenerCount('visibilitychange'), 0);

  // Switch from 15s to 60s and confirm old 15s timer does not fire
  const cleanup60 = createAutoRefreshBinding({
    intervalSeconds: 60,
    onRefresh: () => {
      refreshCount += 1;
      lastAttemptAt = currentNow;
    },
    getLastAttemptAt: () => lastAttemptAt,
    now: () => currentNow,
    timerApi: globalThis,
    doc,
  });

  currentNow += 30_000;
  t.mock.timers.tick(30_000);
  assert.equal(refreshCount, 1);

  currentNow += 30_000;
  t.mock.timers.tick(30_000);
  assert.equal(refreshCount, 2);

  cleanup60();
  assert.equal(doc.listenerCount('visibilitychange'), 0);
});

test('createAutoRefreshBinding disables polling and visibility refresh when interval is Off (0)', (t) => {
  let refreshCount = 0;
  const doc = createFakeDocument('hidden');
  t.mock.timers.enable({ apis: ['setInterval'], now: 1_000 });

  const cleanup = createAutoRefreshBinding({
    intervalSeconds: 0,
    onRefresh: () => {
      refreshCount += 1;
    },
    getLastAttemptAt: () => 1_000,
    now: () => 100_000,
    timerApi: globalThis,
    doc,
  });

  assert.equal(doc.listenerCount('visibilitychange'), 0);
  t.mock.timers.tick(120_000);
  doc.dispatchVisibility('visible');
  assert.equal(refreshCount, 0);

  cleanup();
});

test('returning to visible tab triggers immediate refresh only after interval elapses and prevents duplicates', (t) => {
  let currentNow = 10_000;
  let lastAttemptAt = 10_000;
  let inFlight = false;
  let refreshCount = 0;
  const doc = createFakeDocument('visible');

  t.mock.timers.enable({ apis: ['setInterval'], now: currentNow });

  const onRefresh = () => {
    if (inFlight) {
      return;
    }
    inFlight = true;
    lastAttemptAt = currentNow;
    refreshCount += 1;
  };

  const cleanup = createAutoRefreshBinding({
    intervalSeconds: 30,
    onRefresh,
    getLastAttemptAt: () => lastAttemptAt,
    now: () => currentNow,
    timerApi: globalThis,
    doc,
  });

  // Hide tab and return before 30s elapsed -> no refresh
  doc.dispatchVisibility('hidden');
  currentNow += 20_000;
  doc.dispatchVisibility('visible');
  assert.equal(refreshCount, 0);

  // Hide again and return after 30s elapsed -> immediate single catch-up refresh
  doc.dispatchVisibility('hidden');
  currentNow += 15_000; // total 35s since lastAttemptAt (10_000 -> 45_000)
  doc.dispatchVisibility('visible');
  assert.equal(refreshCount, 1);

  // Repeated visibility events before completion or interval do not trigger duplicates
  doc.dispatchVisibility('visible');
  doc.dispatchVisibility('hidden');
  doc.dispatchVisibility('visible');
  assert.equal(refreshCount, 1);

  // In-flight request protection blocks interval tick too until request finishes
  currentNow += 30_000;
  t.mock.timers.tick(30_000);
  assert.equal(refreshCount, 1);

  inFlight = false;
  currentNow += 30_000;
  t.mock.timers.tick(30_000);
  assert.equal(refreshCount, 2);

  cleanup();
  assert.equal(doc.listenerCount('visibilitychange'), 0);

  // After cleanup, visibility events and ticks no longer trigger refresh
  currentNow += 60_000;
  doc.dispatchVisibility('visible');
  t.mock.timers.tick(60_000);
  assert.equal(refreshCount, 2);
});
