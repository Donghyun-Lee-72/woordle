import { test, expect } from '@playwright/test';

test('local two-client flow for overlay/input gating, timing, ranking, and secret filtering', async ({ browser }) => {
  const base = 'http://localhost:8789';
  const contextA = await browser.newContext({ baseURL: base });
  const contextB = await browser.newContext({ baseURL: base });
  const pageA = await contextA.newPage();
  const pageB = await contextB.newPage();

  const frames = [];
  const trackFrames = (page) => {
    page.on('websocket', (socket) => {
      socket.on('framereceived', (frame) => {
        if (typeof frame.payload === 'string') {
          frames.push(frame.payload);
        }
      });
    });
  };
  trackFrames(pageA);
  trackFrames(pageB);

  const parseElapsed = (text) => {
    const m = text?.trim().match(/(\d+):(\d{2})\.(\d)/);
    if (!m) return 0;
    return Number(m[1]) * 60000 + Number(m[2]) * 1000 + Number(m[3]) * 100;
  };

  await pageA.goto('/');
  await pageA.getByRole('button', { name: '방 만들기' }).click();
  await pageA.getByRole('button', { name: 'English' }).click();
  await pageA.getByPlaceholder('게임에서 쓸 이름').fill('Alpha');
  await pageA.getByRole('button', { name: '방 만들기' }).last().click();

  await expect(pageA.locator('.room-code span')).toBeVisible({ timeout: 8000 });
  const code = (await pageA.locator('.room-code span').innerText()).trim();
  const sessionA = await pageA.evaluate(() => JSON.parse(localStorage.getItem('roundword-session') || 'null'));

  await pageB.goto('/');
  const sessionBFromJoin = await pageB.evaluate(async ({ code }) => {
    const response = await fetch(`/api/rooms/${code}/join`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name: 'Beta' }),
    });
    const payload = await response.json();
    if (!response.ok) return null;
    localStorage.setItem('roundword-session', JSON.stringify(payload.session));
    return payload.session;
  }, { code });
  await pageB.reload();

  expect(sessionA).not.toBeNull();
  expect(sessionBFromJoin).not.toBeNull();
  const sessionB = sessionBFromJoin;
  await expect(pageB.locator('.room-code span')).toHaveText(code);

  const submitWord = async (page, token, word) => {
    const response = await page.evaluate(async ({ token, code, word }) => {
      const res = await fetch(`/api/rooms/${code}/word`, {
        method: 'POST',
        headers: {
          authorization: `Bearer ${token}`,
          'content-type': 'application/json',
        },
        body: JSON.stringify({ word }),
      });
      return res.status;
    }, { token, code, word });
    expect(response).toBe(200);
  };

  await submitWord(pageA, sessionA.token, 'apple');
  await submitWord(pageB, sessionB.token, 'table');

  const startStatus = await pageA.evaluate(async ({ code, token }) => {
    const response = await fetch(`/api/rooms/${code}/start`, {
      method: 'POST',
      headers: { authorization: `Bearer ${token}` },
    });
    return response.status;
  }, { code, token: sessionA.token });
  expect(startStatus).toBe(200);

  const overlayA = pageA.locator('.start-overlay');
  const overlayB = pageB.locator('.start-overlay');
  const inputA = pageA.locator('.guess-form input');
  const inputB = pageB.locator('.guess-form input');

  await expect(overlayA).toBeVisible({ timeout: 8000 });
  await expect(overlayB).toBeVisible({ timeout: 8000 });
  await expect(inputA).toBeDisabled();
  await expect(inputB).toBeDisabled();

  await pageA.waitForTimeout(500);
  await expect(inputA).toBeDisabled();
  await pageA.waitForTimeout(1400);
  await expect(overlayA).toBeHidden({ timeout: 5000 });
  await expect(inputA).toBeEnabled();
  await expect(inputB).toBeEnabled();

  const key = await pageA.evaluate(() => {
    return Object.keys(sessionStorage).find((value) => value.startsWith('roundword-round-start:')) || null;
  });
  expect(key).not.toBeNull();
  const startedAt = await pageA.evaluate((keyName) => sessionStorage.getItem(keyName), key);
  const elapsedBefore = parseElapsed(await pageA.locator('.elapsed').innerText());

  await pageA.reload({ waitUntil: 'networkidle' });
  await expect(pageA.locator('.start-overlay')).toHaveCount(0);
  const startedAtAfter = await pageA.evaluate((keyName) => sessionStorage.getItem(keyName), key);
  expect(startedAtAfter).toBe(startedAt);
  await pageA.waitForTimeout(180);
  const elapsedAfter = parseElapsed(await pageA.locator('.elapsed').innerText());
  expect(elapsedAfter).toBeGreaterThanOrEqual(0);
  const assignmentFrames = [...frames];

  const bad = await pageA.evaluate(async ({ code, token }) => {
    const response = await fetch(`/api/rooms/${code}/guess`, {
      method: 'POST',
      headers: {
        authorization: `Bearer ${token}`,
        'content-type': 'application/json',
      },
      body: JSON.stringify({ word: 'grape' }),
    });
    return response.status;
  }, { code, token: sessionA.token });
  expect(bad).toBe(400);

  const acceptedBeforeStorageLoss = await pageA.evaluate(async ({ code, token }) => {
    const response = await fetch(`/api/rooms/${code}/guess`, {
      method: 'POST',
      headers: {
        authorization: `Bearer ${token}`,
        'content-type': 'application/json',
      },
      body: JSON.stringify({ word: 'grape', elapsedMs: 1300 }),
    });
    return { status: response.status, room: await response.json() };
  }, { code, token: sessionA.token });
  expect(acceptedBeforeStorageLoss.status).toBe(200);
  expect(acceptedBeforeStorageLoss.room.selfLastElapsedMs).toBe(1300);

  await pageA.evaluate(() => sessionStorage.clear());
  await pageA.reload({ waitUntil: 'networkidle' });
  await expect(pageA.locator('.start-overlay')).toBeVisible({ timeout: 5000 });
  await expect(pageA.locator('.guess-form input')).toBeDisabled();
  await expect(pageA.locator('.start-overlay')).toBeHidden({ timeout: 5000 });
  await expect(pageA.locator('.guess-form input')).toBeEnabled();
  expect(parseElapsed(await pageA.locator('.elapsed').innerText())).toBeGreaterThanOrEqual(1300);

  let resumedSubmissionElapsed = null;
  pageA.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith(`/api/rooms/${code}/guess`)) {
      resumedSubmissionElapsed = request.postDataJSON()?.elapsedMs ?? null;
    }
  });
  const solvedResponse = pageA.waitForResponse((response) => (
    response.request().method() === 'POST' && response.url().endsWith(`/api/rooms/${code}/guess`)
  ));
  await pageA.locator('.guess-form input').fill('table');
  await pageA.locator('.guess-form button').click();
  expect((await solvedResponse).status()).toBe(200);
  expect(resumedSubmissionElapsed).toBeGreaterThanOrEqual(1300);

  const wrongWords = ['grape', 'sugar', 'mango', 'crown', 'brick'];
  let elapsed = 1700;
  for (const guess of wrongWords) {
    const status = await pageB.evaluate(async ({ code, token, guess, elapsedMs }) => {
      const response = await fetch(`/api/rooms/${code}/guess`, {
        method: 'POST',
        headers: {
          authorization: `Bearer ${token}`,
          'content-type': 'application/json',
        },
        body: JSON.stringify({ word: guess, elapsedMs }),
      });
      return response.status;
    }, { code, token: sessionB.token, guess, elapsedMs: elapsed });
    expect([200, 409]).toContain(status);
    elapsed += 350;
  }

  const standings = pageA.locator('.standing-row');
  await expect(standings).toHaveCount(2, { timeout: 12000 });
  const rows = await pageA.evaluate(() => Array.from(document.querySelectorAll('.standing-row')).map((row) => ({
    rank: row.querySelector('.standing-rank')?.textContent?.trim() || '',
    name: row.querySelector('.standing-name')?.textContent?.trim() || '',
    meta: row.querySelector('.standing-meta')?.textContent?.trim() || '',
  })));
  expect(rows.some((row) => row.rank === '#1')).toBeTruthy();
  expect(rows.some((row) => row.rank === '—' && row.meta === 'DNF')).toBeTruthy();

  const assignmentSnapshots = assignmentFrames.filter((payload) => {
    try { return JSON.parse(payload)?.type === 'room_snapshot'; } catch { return false; }
  });
  expect(assignmentSnapshots.length).toBeGreaterThan(0);
  const noSecrets = assignmentSnapshots.every((payload) => {
    let parsed;
    try {
      parsed = JSON.parse(payload);
    } catch {
      return true;
    }
    const room = parsed.room;
    const serialized = JSON.stringify(room).toLowerCase();
    const forbiddenKeys = new Set([
      'word', 'answer', 'secretword', 'token', 'tokenhash', 'resumetoken',
      'sessiontoken', 'authtoken', 'answerseatid', 'assignment', 'assignments',
    ]);
    const normalizeKey = (key) => key.toLowerCase().replace(/[_-]/g, '');
    const containsForbiddenKey = (value) => {
      if (!value || typeof value !== 'object') return false;
      if (Array.isArray(value)) return value.some(containsForbiddenKey);
      return Object.entries(value).some(([key, child]) => forbiddenKeys.has(normalizeKey(key)) || containsForbiddenKey(child));
    };
    return (
      room &&
      !serialized.includes('apple') &&
      !serialized.includes('table') &&
      !containsForbiddenKey(room) &&
      Array.isArray(room.players) &&
      room.players.every((player) => !containsForbiddenKey(player))
    );
  });
  expect(noSecrets).toBeTruthy();

  await contextA.close();
  await contextB.close();
});
