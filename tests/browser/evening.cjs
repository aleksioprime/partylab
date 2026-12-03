const { checkInterface, checkLayout } = require("./interface.cjs");
const assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");
const { once } = require("node:events");
const { mkdtempSync, readFileSync, rmSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join, resolve } = require("node:path");
const { chromium } = require("playwright-core");
const { PNG } = require("pngjs");
const jsQR = require("jsqr");

const root = resolve(__dirname, "../..");
const python = process.env.PARTYLAB_PYTHON || join(root, ".venv/bin/python");
const tmp = mkdtempSync(join(tmpdir(), "partylab-evening-"));
let server,
  browser,
  port = 0,
  origin,
  folder = join(tmp, "live");
async function start() {
  if (!port) {
    const reservation = require("node:net").createServer();
    reservation.listen(0, "127.0.0.1");
    await once(reservation, "listening");
    port = reservation.address().port;
    await new Promise((ok) => reservation.close(ok));
    origin = "http://127.0.0.1:" + port;
  }
  server = spawn(
    python,
    [
      "-m",
      "uvicorn",
      "backend.main:app",
      "--host",
      "127.0.0.1",
      "--port",
      String(port),
      "--no-access-log",
    ],
    {
      cwd: root,
      env: {
        ...process.env,
        PARTYLAB_DATA: folder,
        PARTYLAB_PUBLIC_URL: origin,
      },
      stdio: ["ignore", "ignore", "pipe"],
    },
  );
  await new Promise((ok, fail) => {
    const timeout = setTimeout(
      () => fail(new Error("Сервер не запустился")),
      15000,
    );
    server.once("error", (err) => {
      clearTimeout(timeout);
      fail(err);
    });
    server.once("exit", () => {
      clearTimeout(timeout);
      fail(new Error("Сервер остановлен"));
    });
    server.stderr.on("data", (chunk) => {
      const match = String(chunk).match(
        /Uvicorn running on http:\/\/127\.0\.0\.1:(\d+)/,
      );
      if (match) {
        port = Number(match[1]);
        origin = "http://127.0.0.1:" + port;
        clearTimeout(timeout);
        ok();
      }
    });
  });
}
async function stop() {
  if (!server || server.exitCode !== null || server.signalCode !== null) return;
  const exited = once(server, "exit");
  server.kill("SIGTERM");
  await exited;
}
function backup(action, ...args) {
  execFileSync(python, ["-m", "backend.backup", action, ...args], {
    cwd: root,
  });
}
async function decode(img) {
  await img.waitFor();
  const png = PNG.sync.read(
    Buffer.from((await img.getAttribute("src")).split(",")[1], "base64"),
  );
  const value = jsQR(new Uint8ClampedArray(png.data), png.width, png.height);
  assert(value, "QR должен декодироваться");
  return value.data;
}
async function tab(width, height) {
  const ctx = await browser.newContext({ viewport: { width, height } });
  return ctx.newPage();
}
async function request(path, body, headers = {}) {
  const r = await fetch(origin + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  assert.equal(r.ok, true, path + " HTTP " + r.status);
  return r.json();
}

async function evening() {
  await start();
  browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH || undefined,
    headless: true,
  });
  const setup = await tab(1000, 800),
    host = await tab(820, 1180),
    player = await tab(390, 844),
    other = await tab(375, 812),
    tv = await tab(1920, 1080);
  const adminPage = await tab(1280, 920);
  const adminPassword = crypto.randomUUID(),
    memberPassword = crypto.randomUUID(),
    newPassword = crypto.randomUUID();
  execFileSync(
    python,
    [
      "-m",
      "backend.create_admin",
      "--name",
      "Администратор вечера",
      "--email",
      "admin@example.test",
      "--password-stdin",
    ],
    {
      cwd: root,
      env: { ...process.env, PARTYLAB_DATA: folder },
      input: adminPassword + "\n",
    },
  );
  async function signIn(p, url, email, password) {
    await p.goto(url);
    await p.getByRole("heading", { name: "Вход в игротеку" }).waitFor();
    assert.equal(await p.locator("nav").count(), 0);
    assert.equal(await p.getByText("Регистрация", { exact: true }).count(), 0);
    await p.getByLabel("Почта", { exact: true }).fill(email);
    await p.getByLabel("Пароль", { exact: true }).fill(password);
    await p.getByRole("button", { name: "Войти", exact: true }).click();
    await p.locator(".auth-window").waitFor({ state: "detached" });
  }
  await signIn(
    adminPage,
    origin + "/profile",
    "admin@example.test",
    adminPassword,
  );
  const cookieHeaders = async (p) => ({
    Cookie: (await p.context().cookies(origin))
      .map((c) => c.name + "=" + c.value)
      .join("; "),
  });
  const editorHeaders = await cookieHeaders(adminPage);
  await checkInterface(adminPage, origin, (path, body, headers) =>
    request(path, body, { ...editorHeaders, ...headers }),
  );
  await adminPage.goto(origin + "/admin/users");
  await adminPage.getByText("Добавить пользователя", { exact: true }).click();
  const form = adminPage.locator("details[open] form").first();
  await form.getByLabel("ФИО").fill("Ведущий вечера");
  await form.getByLabel("Почта").fill("host@example.test");
  await form.getByLabel("Начальный пароль").fill(memberPassword);
  await form.getByRole("button", { name: "Создать пользователя" }).click();
  await adminPage.getByText("Создан пользователь · Ведущий вечера").waitFor();
  await signIn(setup, origin + "/profile", "host@example.test", memberPassword);
  await setup
    .getByLabel("Изменить аватар")
    .setInputFiles(join(root, "frontend/public/quiz-media/mosaic.png"));
  await setup.getByText("Аватар обновлён").waitFor();
  await setup.getByLabel("ФИО", { exact: true }).fill("Ведущий Петров");
  await setup.getByLabel("Почта", { exact: true }).fill("host2@example.test");
  await setup.getByLabel("Текущий пароль для смены почты").fill(memberPassword);
  await setup.getByText("Сохранить профиль").click();
  await setup.getByText("Данные профиля сохранены").waitFor();
  await setup.getByText("Изменить пароль", { exact: true }).click();
  await setup
    .getByLabel("Текущий пароль", { exact: true })
    .fill(memberPassword);
  await setup.getByLabel("Новый пароль", { exact: true }).fill(newPassword);
  await setup.getByLabel("Повторите пароль").fill(newPassword);
  await setup.getByText("Сохранить пароль").click();
  await setup.getByText("Пароль изменён").waitFor();
  await checkLayout(setup, "profile");
  await adminPage.goto(origin + "/admin/users");
  await adminPage.getByText("Ведущий Петров · host2@example.test").click();
  const memberDetails = adminPage.locator("details[open]").last();
  await memberDetails.getByLabel("КВИЗ ПЛИЗ").check();
  await memberDetails.getByText("Сохранить изменения").click();
  await adminPage.getByText("Сохранено · Ведущий Петров").waitFor();
  const source = await request(
    "/api/games/5?editing=true",
    undefined,
    editorHeaders,
  );
  const bytes = readFileSync(
    join(root, "frontend/public/quiz-media/pulse.wav"),
  );
  const uploaded = await fetch(origin + "/api/media", {
    method: "POST",
    headers: { ...editorHeaders, "Content-Type": "audio/wav" },
    body: bytes,
  });
  assert.equal(uploaded.status, 200);
  const media = await uploaded.json();
  source.cards[2].media = media;

  const { id } = await request(
    "/api/games?id=5&version=" + source.version,
    source,
    editorHeaders,
  );
  await setup.goto(origin + "/games/" + id);
  await setup.getByRole("button", { name: "Создать комнату" }).click();
  await setup.waitForURL("**/host/*");
  const code = setup.url().split("/").pop(),
    base = "/api/rooms/" + code;
  const joinURL = await decode(setup.getByAltText("QR для входа игрока"));
  assert.equal(joinURL, origin + "/join/" + code);
  await tv.goto(origin + "/display/" + code);
  await tv.getByRole("heading", { name: "Вход в игротеку" }).waitFor();
  await checkLayout(tv, "login-screen");
  await signIn(
    tv,
    origin + "/display/" + code,
    "host2@example.test",
    newPassword,
  );
  const viewerHeaders = await cookieHeaders(tv);
  const view = () => request(base, undefined, viewerHeaders);

  await setup.getByText("Передать пульт по QR").click();
  const hostURL = await decode(setup.getByAltText("Персональный QR ведущего"));
  await signIn(host, hostURL, "host2@example.test", newPassword);
  await host.getByText("Начать игру").waitFor();
  assert.equal(new URL(host.url()).hash, "");
  await setup
    .getByText("Пульт доступен на устройстве ведущего.", { exact: false })
    .waitFor();
  for (const [p, n] of [
    [player, "Лена"],
    [other, "Саша"],
  ]) {
    if (p === player) {
      await p.goto(joinURL);
    } else {
      await p.goto(origin);
      await p.getByRole("link", { name: "Войти в игру по коду" }).click();
      await p.getByLabel("Код игры с экрана").fill(code);
      await checkLayout(p, "join-code-mobile");
      await p.getByText("Продолжить", { exact: true }).click();
    }
    await p.getByLabel("Ваше имя").waitFor();
    await checkLayout(p, "join-room-mobile");
    assert.equal(await p.locator("nav").count(), 0);
    await p.getByLabel("Ваше имя").fill(n);
    await p.getByRole("button", { name: "Войти в игру" }).click();
    await p.waitForURL("**/play/*");
  }
  await host.getByText("Саша", { exact: true }).waitFor();
  await checkLayout(host, "host-lobby");
  await host.getByText("Начать игру").click();
  await host.getByText("Запустить таймер").click();
  await tv.getByText("До конца раунда").waitFor();
  await host.getByText("Пауза", { exact: true }).click();
  await player.getByText("На паузе", { exact: true }).waitFor();
  await checkLayout(tv, "tv-round");
  await checkLayout(player, "player-trial");
  const checkpoint = join(tmp, "checkpoint");
  backup("create", checkpoint, "--data", folder);
  const paused = await view();
  await stop();
  await start();
  const restarted = await view();
  assert.equal(restarted.revision, paused.revision);
  assert.equal(restarted.activity.remaining, paused.activity.remaining);
  await host.getByText("Продолжить", { exact: true }).click();
  await tv.getByText("До конца раунда").waitFor();
  await stop();
  folder = join(tmp, "recovered");
  backup("restore", checkpoint, folder);
  await start();
  await player.getByText("На паузе", { exact: true }).waitFor();
  await host.getByText("Продолжить", { exact: true }).click();
  await host.getByLabel("Результат, складок").fill("8");
  await host.getByText("Записать замер").click();
  await tv.getByText("Лена · 8 складок").waitFor();
  for (const [i, answer] of [
    [1, "3"],
    [2, "четыре"],
    [3, "круг"],
  ]) {
    await host.getByText("Следующий раунд").click();
    if (i === 1) {
      await tv.waitForFunction(
        () => document.querySelector(".media-frame img")?.naturalWidth > 0,
      );
      await player.getByRole("radio", { name: "3", exact: true }).check();
      await player.reload();
      await player.getByRole("radio", { name: "3", exact: true }).waitFor();
      assert(
        await player.getByRole("radio", { name: "3", exact: true }).isChecked(),
      );
    } else if (i === 2) {
      await tv.waitForFunction(
        () => document.querySelector("audio")?.duration > 0,
      );
      await player.getByLabel("Сколько ударов прозвучало?").fill(answer);
    } else {
      await tv.waitForFunction(
        () => document.querySelector("video")?.videoWidth > 0,
      );
      await host.getByRole("button", { name: "С начала на ТВ" }).click();
      const unlock = tv.getByRole("button", { name: "Разрешить воспроизведение на ТВ" });
      await tv.waitForFunction(() => {
        const video = document.querySelector("video");
        return video?.currentTime > 0 ||
          [...document.querySelectorAll("button")].some(b => b.textContent.includes("Разрешить воспроизведение"));
      });
      if (await unlock.isVisible()) await unlock.click();
      await tv.waitForFunction(() => document.querySelector("video")?.currentTime > 0);
      await host.getByRole("button", { name: "Пауза на ТВ" }).click();
      await tv.waitForFunction(() => document.querySelector("video")?.paused);
      await player
        .getByRole("radio", { name: "По часовой стрелке", exact: true })
        .check();
      await player.getByLabel("Какую траекторию описала фишка?").fill(answer);
    }
    await player.getByText("Сдать бланк").click();
    await host.getByText("Сдано бланков · 1 из 2").waitFor();
    const publicView = await view();
    assert.equal(publicView.answer, "");
    assert.deepEqual(publicView.activity.sheets, []);
    assert.equal(publicView.activity.mySheet, null);
    await host.getByText("Закрыть приём").click();
    await host.getByText("Подтвердить оценку").click();
    await player.getByText("Бланк проверен.", { exact: false }).waitFor();
  }
  await host.getByText("Завершить игру").click();
  await host.getByText("Сохранить результат").click();
  await tv.getByText("Первое место · Лена").waitFor();
  assert.equal((await player.request.get(origin + "/api/games")).status(), 401);
  const result = await view();
  assert.deepEqual(
    result.standings.map((e) => e.score),
    [3, 0],
  );
  const finalCopy = join(tmp, "final");
  backup("create", finalCopy, "--data", folder);
  await stop();
  folder = join(tmp, "final-restored");
  backup("restore", finalCopy, folder);
  await start();
  const restored = await view();
  for (const key of [
    "players",
    "standings",
    "events",
    "trials",
    "finished",
    "revision",
  ])
    assert.deepEqual(restored[key], result[key]);
  assert.deepEqual(
    Buffer.from(
      await (
        await fetch(origin + media.url, { headers: viewerHeaders })
      ).arrayBuffer(),
    ),
    bytes,
  );
  assert(
    "answer" in
      (
        await request(
          "/api/games/" + id + "?editing=true",
          undefined,
          editorHeaders,
        )
      ).cards[0],
  );
  await host.goto(origin + "/my-games?finished=1");
  await host.getByText(source.title).click();
  await host.getByText("Протокол игры").waitFor();
  await checkLayout(host, "protocol");
  const memberHeaders = await cookieHeaders(setup);
  assert.equal(
    (await request("/api/account", undefined, memberHeaders)).name,
    "Ведущий Петров",
  );
  assert.equal(
    (await fetch(origin + "/api/account/avatar", { headers: memberHeaders }))
      .status,
    200,
  );
  await adminPage.goto(origin + "/admin/users");
  await adminPage.getByText("Ведущий Петров · host2@example.test").click();
  const row = adminPage.locator("details[open]").last();
  await row.getByLabel("Доступ заблокирован").check();
  await row.getByText("Сохранить изменения").click();
  await adminPage.getByText("Сохранено · Ведущий Петров").waitFor();
  assert.equal(await request("/api/account", undefined, memberHeaders), null);
  console.log(
    "Пройдено: управление пользователями, два QR, передача пульта, таймер, перезапуск, откат копии в открытых вкладках, три бланка, протокол, восстановление результатов и вложения.",
  );
}
(async () => {
  try {
    await evening();
  } finally {
    if (browser) await browser.close();
    await stop();
    rmSync(tmp, { recursive: true, force: true });
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
