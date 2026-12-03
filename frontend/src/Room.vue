<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { History, Trophy, LogIn, ExternalLink, Monitor } from "@lucide/vue";
import { profile } from "./account";
import CompetitionPanel from "./CompetitionPanel.vue";
import RoundPanel from "./RoundPanel.vue";
import RoundMedia from "./RoundMedia.vue";
import QRCode from "qrcode";
import {
  api,
  act,
  page,
  slug,
  busy,
  error,
  hostKey,
  randomKey,
  type Room,
} from "./shared";
const room = ref<Room>(),
  name = ref(""),
  origin = ref(location.origin),
  joinQR = ref(""),
  hostQR = ref("");
const connected = ref(false),
  finishConfirm = ref(false),
  closeConfirm = ref(false),
  host = ref(localStorage.getItem(hostKey(slug)) || "");
const backFromClose = ref<HTMLButtonElement>();
watch(closeConfirm, (open) => {
  if (open) backFromClose.value?.focus();
}, { flush: "post" });
const player = ref(localStorage.getItem("partylab.player." + slug) || ""),
  amount = ref(1),
  reason = ref("");
const isHost = computed(() => page === "host" && room.value?.isHost);
const active = computed(() => room.value && !["finished", "cancelled"].includes(room.value.phase));
const myName = computed(
  () => room.value?.players.find((p) => p.id === player.value)?.name,
);
const winners = computed(() =>
  room.value?.standings
    .filter((e) => e.rank === 1)
    .map((e) => e.name)
    .join(", "),
);
const joinUrl = computed(() => origin.value + "/join/" + slug);
const displayUrl = computed(() => origin.value + "/display/" + slug);
const headers = (): Record<string, string> => {
  if (page === "host") return { "X-Host": host.value || "account" };
  if (page === "play")
    return { "X-Player": localStorage.getItem("partylab.join." + slug) || "" };
  return {};
};
function move(action: string, fields: Record<string, unknown> = {}) {
  const current = room.value;
  if (!current) return;
  act(async () => {
    try {
      await api(
        "rooms/" + slug + "/moves",
        {
          action,
          id: randomKey(),
          revision: current.revision,
          round: current.round,
          ...fields,
        },
        headers(),
      );
    } finally {
      await sync();
    }
  });
}
async function submit(answers: string[]) {
  const round = room.value?.round;
  await act(async () => {
    try {
      await api("rooms/" + slug + "/answers", { round, answers }, headers());
    } finally {
      await sync();
    }
  });
}
const status = {
  lobby: "Сбор игроков",
  playing: "Идёт игра",
  paused: "Пауза",
  finished: "Игра завершена",
  cancelled: "Комната закрыта",
};
let socket: WebSocket | undefined,
  retry: number | undefined,
  disposed = false;
let requested = 0,
  applied = 0;
async function sync() {
  const request = ++requested;
  const s = await api<Room>("rooms/" + slug, undefined, headers());
  if (disposed) return;
  const previous = room.value;
  if (previous && previous.serverInstance === s.serverInstance) {
    if (
      s.revision < previous.revision ||
      (s.revision === previous.revision && request < applied)
    )
      return;
  } else if (request < applied) return;
  applied = Math.max(request, applied);
  if (!previous) amount.value = s.settings?.score_step ?? 1;
  room.value = s;
  if (!s.isHost) hostQR.value = "";
  if (
    ["finished", "cancelled"].includes(s.phase) &&
    localStorage.getItem("partylab.active") === slug
  )
    localStorage.removeItem("partylab.active");
}
async function refreshConnection() {
  await sync();
  if (["host", "display"].includes(page) && !joinQR.value) {
    origin.value = (await api<{ origin: string }>("network")).origin;
    joinQR.value = await QRCode.toDataURL(joinUrl.value, { width: 360 });
  }
}
function listen() {
  socket = new WebSocket(
    (location.protocol === "https:" ? "wss://" : "ws://") +
      location.host +
      (page === "play" ? "/api/rooms/" + slug + "/live" : "/api/live/" + slug),
  );
  socket.onmessage = () =>
    refreshConnection()
      .then(() => (connected.value = true))
      .catch(() => (connected.value = false));
  socket.onclose = () => {
    connected.value = false;
    if (!disposed) retry = window.setTimeout(listen, 1500);
  };
}
onMounted(() =>
  act(async () => {
    if (page === "play") {
      const response = await fetch("/api/rooms/" + slug + "/resume", {
        method: "POST",
        headers: headers(),
      });
      if (response.status === 403) {
        location.replace("/join/" + slug);
        return;
      }
      if (!response.ok)
        throw new Error("Не удалось восстановить участие в комнате");
      player.value = (await response.json()).player;
      localStorage.setItem("partylab.player." + slug, player.value);
    }
    const ticket = new URLSearchParams(location.hash.slice(1)).get("ticket");
    if (page === "host" && ticket) {
      const r = await api<{ host: string }>("rooms/" + slug + "/claim", {
        ticket,
      });
      host.value = r.host;
      localStorage.setItem(hostKey(slug), r.host);
      localStorage.setItem("partylab.active", slug);
      window.history.replaceState(null, "", location.pathname);
    }
    listen();
    try {
      await refreshConnection();
    } catch (e) {
      if (!(e instanceof TypeError)) throw e;
    }
  }),
);
onUnmounted(() => {
  disposed = true;
  clearTimeout(retry);
  socket?.close();
});
function invite() {
  act(async () => {
    const r = await api<{ ticket: string }>(
      "rooms/" + slug + "/invite",
      {},
      headers(),
    );
    hostQR.value = await QRCode.toDataURL(
      origin.value + "/host/" + slug + "#ticket=" + r.ticket,
      { width: 360 },
    );
  });
}
function command(action: string, fields: Record<string, unknown> = {}) {
  const revision = room.value?.revision;
  act(async () => {
    try {
      await api(
        "rooms/" + slug + "/commands",
        { action, revision, id: randomKey(), ...fields },
        headers(),
      );
      if (action === "player") name.value = "";
    } finally {
      await sync();
    }
  });
}
async function full() {
  if (document.documentElement.requestFullscreen)
    await act(() => document.documentElement.requestFullscreen());
}
</script>
<template>
  <p v-if="!room && !error" class="notice" role="status">
    Подключение к комнате…
  </p>
  <section v-if="room?.superseded" class="panel stack">
    <h1>Предыдущий протокол</h1>
    <p>{{ room.title }} · Комната {{ slug }} передана на переигровку.</p>
    <ol>
      <li v-for="e in room.standings">{{ e.name }} · {{ e.score }}</li>
    </ol>
    <ul>
      <li v-for="e in room.events">
        Раунд {{ e.round }} ·
        {{ room.standings.find((s) => s.id === e.entry)?.name }} ·
        {{ e.delta }} · {{ e.reason }}
      </li>
    </ul>
    <a v-if="profile" class="btn" :href="'/tournaments/' + room.tournament"
      ><Trophy aria-hidden="true" />К турниру</a
    >
  </section>
  <template v-else-if="room">
    <section class="hero room-hero">
      <p class="room-status" :data-phase="room.phase">
        {{ status[room.phase] }} · Комната {{ slug }}
      </p>
      <h1>{{ room.title }}</h1>
      <p v-if="room.round">Раунд {{ room.round }} из {{ room.rounds }}</p>
      <progress
        v-if="room.round"
        :value="room.round"
        :max="room.rounds"
        aria-label="Ход игры"
      ></progress>
      <p v-if="profile && room.tournament" class="hero-actions">
        <a v-if="profile" class="btn" :href="'/tournaments/' + room.tournament"
          ><Trophy aria-hidden="true" />Таблица турнира · встреча
          {{ room.fixture }}</a
        >
      </p>
      <p v-if="myName && page !== 'display'">Вы в игре · {{ myName }}</p>
    </section>
    <p
      v-if="!connected && active"
      class="notice"
      role="status"
    >
      Подключение к комнате…
    </p>
    <p v-if="page === 'host' && !isHost && active" class="notice">
      Пульт доступен на устройстве ведущего. Для передачи отсканируйте его
      персональный QR.
    </p>

    <div
      v-if="room.phase === 'lobby' && (isHost || page === 'display')"
      class="panel row"
    >
      <img v-if="joinQR" class="qr" :src="joinQR" alt="QR для входа игрока" />
      <div class="stack">
        <h2>Подключение игроков</h2>
        <p>Отсканируйте код камерой телефона</p>
        <a class="address-link" :href="joinUrl"
          >{{ joinUrl }} <ExternalLink aria-hidden="true" /></a
        ><a class="btn" href="/join"
          ><LogIn aria-hidden="true" />Ввести код вручную</a
        >
      </div>
    </div>
    <details
      v-if="isHost && active"
      :open="room.phase === 'lobby'"
      class="panel"
    >
      <summary>Подключение устройств</summary>
      <div class="row">
        <a class="btn" :href="displayUrl" target="_blank" rel="noopener"
          ><Monitor aria-hidden="true" />Открыть табло ТВ</a
        ><button @click="invite" :disabled="busy">Передать пульт по QR</button>
      </div>
      <p>
        Адрес для телевизора ·
        <a class="address-link" :href="displayUrl"
          >{{ displayUrl }} <ExternalLink aria-hidden="true"
        /></a>
      </p>
      <div v-if="hostQR" class="stack">
        <p>
          Личный QR ведущего действует 5 минут. После сканирования пульт
          перейдёт на новое устройство.
        </p>
        <img class="qr" :src="hostQR" alt="Персональный QR ведущего" /><button
          @click="hostQR = ''"
        >
          Скрыть QR
        </button>
      </div>
    </details>
    <button v-if="page === 'display'" class="fullscreen" @click="full">
      На весь экран
    </button>
    <section v-if="room.phase === 'lobby'" class="panel">
      <h2>Игроки · {{ room.players.length }}</h2>
      <p v-if="!room.players.length">Ожидаем первого игрока</p>
      <ul class="list">
        <li v-for="p in room.players" class="row">
          <b>{{ p.name }}</b
          ><select
            v-if="isHost && room.teams.length && !room.tournament"
            :aria-label="'Команда игрока ' + p.name"
            :value="p.team"
            @change="
              command('team', {
                entry: p.id,
                team: ($event.target as HTMLSelectElement).value,
              })
            "
          >
            <option v-for="t in room.teams">{{ t }}</option></select
          ><small v-else>{{ p.team }}</small
          ><small v-if="p.captain">Капитан</small
          ><button
            v-else-if="isHost && room.teams.length"
            @click="command('captain', { entry: p.id })"
          >
            Назначить капитаном
          </button>
        </li>
      </ul>
      <template v-if="isHost"
        ><form
          v-if="!room.tournament"
          class="row player-form"
          @submit.prevent="command('player', { name })"
        >
          <input
            aria-label="Имя игрока без телефона"
            v-model.trim="name"
            placeholder="Имя игрока без телефона"
            required
            maxlength="48"
          /><button :disabled="busy">Добавить игрока</button>
        </form>
        <div class="row">
          <button
            v-if="room.teams.length && !room.tournament"
            @click="command('shuffle')"
            :disabled="busy"
          >
            Перемешать команды</button
          ><button class="primary" @click="command('start')" :disabled="busy">
            Начать игру
          </button>
        </div></template
      >
      <p v-else-if="myName">Вы в составе. Ведущий запустит первый раунд.</p>
    </section>
    <section
      v-if="room.phase === 'playing' || room.phase === 'paused'"
      class="panel round-card"
      :key="room.round"
    >
      <h2>{{ room.prompt }}</h2>
      <p v-if="isHost && room.answer">
        <strong>Для ведущего</strong> · {{ room.answer }}
      </p>
      <RoundMedia :activity="room.activity" :host="!!isHost" :playing="room.phase === 'playing'"
        @command="command" />
      <CompetitionPanel
        v-if="room.activity.board || room.activity.stock"
        :room="room"
        :host="!!isHost"
        :connected="connected"
        @command="command"
        @move="move"
        :key="room.round"
      />
      <RoundPanel
        v-else
        :key="room.round"
        :room="room"
        :host="!!isHost"
        @command="command"
        @submit="submit"
      />
      <details>
        <summary>Правила игры</summary>
        <p>{{ room.rules }}</p>
      </details>
    </section>
    <section v-if="room.phase !== 'lobby' && room.phase !== 'cancelled'" class="panel score-panel">
      <h2>
        {{ room.phase === "finished" ? "Итоговый счёт" : "Текущий счёт" }}
      </h2>
      <p v-if="room.phase === 'finished'" class="notice">
        Первое место · {{ winners }}
      </p>
      <div
        v-if="
          isHost && room.phase === 'playing' && room.activity.kind !== 'stock'
        "
        class="row"
      >
        <label
          >Шаг начисления<input
            type="number"
            min="1"
            max="10000"
            v-model="amount" /></label
        ><label
          >Основание<input
            v-model="reason"
            placeholder="Решение ведущего"
            maxlength="180"
        /></label>
      </div>
      <ul class="list">
        <li class="row" v-for="s in room.standings" :data-rank="s.rank">
          <strong
            ><span class="rank-token">{{ s.rank }}</span> {{ s.name }}</strong
          ><span class="score" :key="s.score">{{ s.score }}</span
          ><template
            v-if="
              isHost &&
              room.phase === 'playing' &&
              room.activity.kind !== 'stock'
            "
            ><button
              :aria-label="'Списать баллы: ' + s.name"
              :disabled="busy || !(amount >= 1 && amount <= 10000)"
              @click="command('score', { entry: s.id, delta: -amount, reason })"
            >
              −{{ amount }}</button
            ><button
              class="primary"
              :aria-label="'Начислить баллы: ' + s.name"
              :disabled="busy || !(amount >= 1 && amount <= 10000)"
              @click="command('score', { entry: s.id, delta: amount, reason })"
            >
              +{{ amount }}
            </button></template
          >
        </li>
      </ul>
    </section>
    <section
      v-if="isHost && active"
      class="panel"
    >
      <div class="row" v-if="room.phase !== 'lobby'">
        <button
          v-if="
            room.phase === 'playing' &&
            room.activity.kind !== 'stock' &&
            room.events.some((e) => !e.automatic)
          "
          @click="command('undo')"
          :disabled="busy"
        >
          Отменить начисление</button
        ><button
          @click="command(room.phase === 'paused' ? 'resume' : 'pause')"
          :disabled="busy"
        >
          {{ room.phase === "paused" ? "Продолжить" : "Пауза" }}</button
        ><button
          class="primary"
          v-if="room.phase === 'playing' && room.round < room.rounds"
          @click="command('next')"
          :disabled="busy"
        >
          Следующий раунд</button
        ><button @click="finishConfirm = true; closeConfirm = false">Завершить игру</button>
      </div>
      <details
        v-if="room.advance && room.tieCandidates.length"
        :open="finishConfirm"
      >
        <summary>Тай-брейк на проходном месте</summary>
        <p>
          Проведите дополнительное испытание среди участников с одинаковым
          счётом. Отметьте победителя своей пары или группы равных результатов.
        </p>
        <div class="row">
          <button
            v-for="id in room.tieCandidates"
            :key="id"
            :disabled="busy"
            @click="command('tiebreak', { entry: id })"
          >
            Победитель · {{ room.standings.find((s) => s.id === id)?.name }}
          </button>
        </div>
      </details>
      <div v-if="finishConfirm" class="notice stack">
        <p>Сохранить текущий счёт как окончательный результат?</p>
        <div class="row">
          <button class="primary" @click="command('finish')" :disabled="busy">
            Сохранить результат</button
          ><button @click="finishConfirm = false">Продолжить игру</button>
        </div>
      </div>
      <div v-if="closeConfirm" class="notice stack">
        <p>{{ room.tournament
          ? "На телефонах игроков и табло появится статус закрытой комнаты. Эту встречу можно запустить заново из турнира."
          : "Игроки больше не смогут войти по этому коду. Итоговый счёт сохраняется через завершение игры." }}</p>
        <div class="row">
          <button @click="command('cancel_room')" :disabled="busy">Закрыть без результата</button>
          <button ref="backFromClose" @click="closeConfirm = false">Назад</button>
        </div>
      </div>
      <button v-else @click="closeConfirm = true; finishConfirm = false" :disabled="busy">Закрыть комнату</button>
    </section>
    <section v-if="room.phase === 'cancelled'" class="panel stack">
      <p>Ведущий закрыл комнату без сохранения результата.</p>
      <div class="row" v-if="profile">
        <a v-if="room.tournament" class="btn" :href="'/tournaments/' + room.tournament">К турниру</a>
        <a v-else class="btn" href="/my-games?finished=1">Открыть архив игр</a>
      </div>
    </section>
    <section v-if="room.phase === 'finished'" class="panel">
      <header class="section-actions">
        <h2>Протокол игры</h2>
        <a v-if="profile" class="btn" href="/my-games?finished=1"
          ><History aria-hidden="true" />Мои завершённые игры</a
        >
      </header>
      <p>
        Состав ·
        {{
          room.players
            .map((p) => (p.team ? p.name + " (" + p.team + ")" : p.name))
            .join(", ")
        }}
      </p>
      <div v-if="room.trials.length">
        <h3>Замеры испытаний</h3>
        <ul>
          <li v-for="m in room.trials">
            Раунд {{ m.round }} ·
            {{ room.standings.find((s) => s.id === m.entry)?.name }} ·
            {{ m.value }} {{ m.unit }}
          </li>
        </ul>
      </div>
      <details open>
        <summary>Начисления по раундам</summary>
        <ol class="list">
          <li v-for="e in room.events">
            Раунд {{ e.round }} ·
            {{ room.standings.find((s) => s.id === e.entry)?.name }} ·
            {{ e.delta > 0 ? "+" : "" }}{{ e.delta }} · {{ e.reason }}
          </li>
        </ol>
        <p v-if="!room.events.length">Начислений не было.</p>
      </details>
    </section>
  </template>
</template>
<style scoped>
.player-form input {
  flex: 1 1 14rem;
}
</style>
