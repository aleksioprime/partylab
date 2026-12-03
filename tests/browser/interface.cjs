const assert = require("node:assert/strict");
const { mkdirSync } = require("node:fs");
const { join } = require("node:path");

async function checkLayout(page, name) {
  await page.evaluate(async () => {
    await document.fonts.ready;
    await Promise.allSettled(document.getAnimations()
      .filter(animation => animation.playState === "running" &&
        Number.isFinite(animation.effect?.getComputedTiming().endTime))
      .map(animation => animation.finished));
  });
  const size = await page.evaluate(() => ({
    page: document.documentElement.scrollWidth,
    window: document.documentElement.clientWidth,
  }));
  assert(
    size.page <= size.window + 1,
    name + " выходит за границы экрана: " + JSON.stringify(size),
  );
  const crowded = await page.evaluate(() => {
    const controls = 'button, .btn, input, select, textarea, label, .notice, form';
    const parents = 'form, fieldset, .panel, .stack, details[open], .row, .join-content';
    const issues = [];
    for (const parent of document.querySelectorAll(parents)) {
      const children = [...parent.children].filter((el) => {
        const closed = el.closest('details:not([open])');
        return (el.tagName !== 'LEGEND') && (!closed || el.closest('summary')) &&
          el.getClientRects().length &&
          getComputedStyle(el).position !== 'absolute' &&
          el.getBoundingClientRect().height > 0;
      });
      for (let i = 1; i < children.length; i++) {
        const [before, after] = children.slice(i - 1, i + 1);
        if (![before, after].some(el => el.matches(controls) || el.querySelector(controls)))
          continue;
        const a = before.getBoundingClientRect();
        const b = after.getBoundingClientRect();
        const vertical = b.top > a.top + 1 &&
          a.left < b.right && b.left < a.right;
        const horizontal = b.left > a.left + 1 &&
          a.top < b.bottom && b.top < a.bottom;
        const gap = vertical ? b.top - a.bottom : horizontal ? b.left - a.right : null;
        if (gap !== null && gap < 7.5) {
          const label = el => (el.getAttribute('aria-label') || el.textContent).trim().replace(/\s+/g, ' ').slice(0, 55);
          issues.push(`${parent.tagName.toLowerCase()}.${parent.className}: «${label(before)}» → «${label(after)}» (${gap.toFixed(1)} px)`);
        }
      }
    }
    return issues;
  });
  assert.deepEqual(crowded, [], name + ": прилегающие элементы\n" + crowded.slice(0, 12).join("\n"));
  if (process.env.PARTYLAB_SCREENSHOTS) {
    mkdirSync(process.env.PARTYLAB_SCREENSHOTS, { recursive: true });
    await page.screenshot({
      path: join(process.env.PARTYLAB_SCREENSHOTS, name + ".png"),
    });
  }
}

async function checkInterface(page, origin, request) {
  await page.setViewportSize({ width: 1440, height: 980 });
  await page.goto(origin);
  await page.locator(".catalog-grid img").first().waitFor();
  await page.waitForFunction(
    () => document.querySelector(".catalog-grid img")?.naturalWidth > 0,
  );
  await checkLayout(page, "catalog-desktop");
  assert.equal(
    (await page.locator("nav a").first().innerText()).trim(),
    "Каталог",
  );
  assert.equal(await page.getByText("Добавить свою игру").count(), 0);
  await page.getByRole("link", { name: "Выбрать игру" }).click();
  await page.waitForFunction(
    () =>
      Math.abs(
        document.getElementById("catalog").getBoundingClientRect().top - 16,
      ) < 3,
  );
  await page.emulateMedia({ reducedMotion: "reduce" });
  assert.equal(
    await page.evaluate(
      () => getComputedStyle(document.documentElement).scrollBehavior,
    ),
    "auto",
  );
  await page.evaluate(() => scrollTo(0, 0));
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.setViewportSize({ width: 360, height: 800 });
  await checkLayout(page, "catalog-mobile");
  const category = page.getByLabel("Категория");
  await category.click();
  await checkLayout(page, "category-options");
  await page.keyboard.press("Home");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    () => document.querySelectorAll(".catalog-grid .card").length === 1,
  );
  await category.selectOption("");
  for (const [url, selector, view] of [
    ["/games/1", ".game-hero", "game"],
    ["/print/1", ".print-cards", "print"],
    ["/my-games", ".filters", "my-games"],
    ["/tournaments", ".filters", "my-tournaments"],
    ["/join", "form", "join-code"],
    ["/editor/1", "fieldset", "editor"],
    ["/editor/5", "fieldset", "editor-quiz"],
    ["/editor/6", "fieldset", "editor-field"],
    ["/editor/7", "fieldset", "editor-stock"],
    ["/admin/users", "summary", "users"],
    ["/tournaments/new", ".tournament-form", "new-tournament"],
  ]) {
    await page.goto(origin + url);
    await page.locator(selector).first().waitFor();
    if (url === "/print/1") {
      const checks = page.locator(".print-cards input[type=checkbox]");
      const first = checks.first();
      await page.evaluate(() => document.fonts.ready);
      const verticalOffset = () =>
        first.evaluate((el) => {
          const input = el.getBoundingClientRect();
          const label = el.parentElement.getBoundingClientRect();
          return input.top + input.height / 2 - label.top - label.height / 2;
        });
      const checked = await verticalOffset();
      await first.uncheck();
      assert(
        Math.abs(checked) < 1 && Math.abs(await verticalOffset()) < 1,
        "Центры подписи и флажка должны совпадать",
      );
      await page.getByRole("button", { name: "Добавить лист ведущего" }).click();
      await page.locator(".print-key li").first().waitFor();
      assert.equal(await page.locator(".print-key li").count(), (await checks.count()) - 1);
      assert.equal(await page.locator(".print-key li").first().getAttribute("value"), "2");
      await page.getByRole("button", { name: "Убрать лист ведущего" }).click();
      await first.check();
    }
    if (url === "/editor/6") {
      await page.getByText("Добавить вложение к ячейке", { exact: true }).first().click();
      await page.getByLabel("Как отвечают").first().selectOption("choice");
    }
    if (url === "/editor/1") {
      await page.getByRole("button", { name: "Удалить карточку" }).first().scrollIntoViewIfNeeded();
    }
    if (url === "/admin/users") {
      await page.getByText("Добавить пользователя", { exact: true }).first().click();
    }
    await checkLayout(page, view);
    await page.setViewportSize({ width: 768, height: 900 });
    await checkLayout(page, view + "-tablet");
    await page.setViewportSize({ width: 1440, height: 980 });
    await checkLayout(page, view + "-desktop");
    await page.setViewportSize({ width: 360, height: 800 });
  }
  await page.getByLabel("Формат турнира").selectOption("groups");
  await page.getByLabel("Число групп").waitFor();
  await page.getByLabel("Встречи в группе").selectOption("round_robin");
  await checkLayout(page, "group-settings");
  const plan = { game: 2, rounds: 1, scale: [5, 2] };
  const cup = await request("/api/tournaments", {
    title: "Проверка сетки",
    format: "groups",
    mode: "individual",
    groups: 2,
    group_mode: "round_robin",
    qualifiers: 2,
    entries: Array.from({ length: 6 }, (_, i) => ({
      name: "Игрок " + (i + 1),
      members: [],
    })),
    fixtures: [plan, plan],
  });
  await page.goto(origin + "/tournaments/" + cup.id);
  await page.locator(".draw-match").first().waitFor();
  assert.equal(await page.locator(".group-ranks tbody tr").count(), 6);
  await checkLayout(page, "bracket-mobile");
  await page.setViewportSize({ width: 1280, height: 850 });
  await checkLayout(page, "bracket-desktop");
  for (const [game, selector, view] of [
    [6, ".game-board", "field"],
    [7, ".numeric-pad", "stock"],
  ]) {
    const room = await request("/api/rooms", { game, rounds: 1 });
    const base = "/api/rooms/" + room.code;
    const key = crypto.randomUUID();
    const player = await request(base + "/join", { name: "Алёна", key });
    await request(base + "/join", { name: "Денис", key: crypto.randomUUID() });
    const state = await request(base);
    await request(
      base + "/commands",
      {
        action: "start",
        revision: state.revision,
        id: crypto.randomUUID().replaceAll("-", ""),
      },
      { "X-Host": room.host },
    );
    await page.evaluate(
      ({ code, player, key }) => {
        localStorage.setItem("partylab.player." + code, player.player);
        localStorage.setItem("partylab.join." + code, key);
      },
      { code: room.code, player, key },
    );
    await page.setViewportSize({ width: 360, height: 800 });
    await page.goto(origin + "/play/" + room.code);
    await page.locator(selector).first().waitFor();
    await checkLayout(page, view);
  }

  const lobby = await request("/api/rooms", { game: 1, rounds: 1 });
  await page.goto(origin + "/host/" + lobby.code);
  await page.getByRole("button", { name: "Закрыть комнату", exact: true }).click();
  await checkLayout(page, "close-room-confirmation");
  await page.getByRole("button", { name: "Закрыть без результата" }).click();
  await page.getByText("Ведущий закрыл комнату без сохранения результата.").waitFor();
  await page.goto(origin + "/join/" + lobby.code);
  await page.getByText("Комната закрыта ведущим.").waitFor();
  await page.goto(origin + "/my-games?finished=1");
  await page.getByText(new RegExp("Закрыта без результата.*" + lobby.code)).waitFor();
}
module.exports = { checkInterface, checkLayout };
