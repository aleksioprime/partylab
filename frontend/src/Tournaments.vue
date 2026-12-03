<script setup lang="ts">
import { loadProfile, profile, canHost, loginLink } from "./account";
import { Trophy, LogIn, ScrollText } from "@lucide/vue";
import BracketView from "./BracketView.vue";
import { ref, computed, onMounted, onUnmounted } from "vue";
import { act, api, busy, slug, hostKey, randomKey, type Game } from "./shared";
interface ListItem {
  id: string;
  title: string;
  mode: string;
  games: number;
  completed: number;
}
interface Fixture {
  stage: string;
  level: number;
  label: string;
  slots: { id: string | null; label: string }[];
  winner: string | null;
  ready: boolean;
  ranked: boolean;
  archived: {
    code: string;
    changes: { entry: string; score: number; reason: string }[];
  }[];
  seq: number;
  title: string;
  rounds: number;
  scale: number[] | null;
  phase: string;
  code: string | null;
  results: {
    entry: string;
    rank: number;
    place: number;
    score: number;
    original: number;
    award: number;
  }[];
  changes: { entry: string; score: number; reason: string }[];
}
interface Tournament {
  groups: {
    label: string;
    matches: number[];
    complete: boolean;
    pending: string[];
    signature: string;
    order: string[];
    rows: { entry: string; place: number; points: number; difference: number }[];
  }[];
  isOrganizer: boolean;
  format: string;
  rankStages: string[];
  champion: string | null;
  qualifiers: number;
  byes: { label: string; entry: string | null }[];
  id: string;
  title: string;
  mode: string;
  entries: { id: string; name: string; members: { name: string }[] }[];
  fixtures: Fixture[];
  table: { id: string; name: string; rank: number; points: number }[];
  completed: number;
  finished: boolean;
}
const list = ref<ListItem[]>([]),
  data = ref<Tournament>(),
  games = ref<Game[]>([]),
  ready = ref(false),
  offline = ref(false);
const title = ref(""),
  mode = ref("individual"),
  roster = ref([
    { name: "", members: "" },
    { name: "", members: "" },
  ]);
const format = ref("league"),
  groups = ref(2),
  groupMode = ref("shared"),
  qualifiers = ref(1),
  seeding = ref("ordered"),
  rankStages = ref(["group", "knockout"]);
const includeReplay = ref<Record<number, boolean>>({});
const plans = ref([
  { game: 0, scale: "5, 3, 1", raw: false, rounds: null as number | null },
  { game: 0, scale: "5, 3, 1", raw: false, rounds: null as number | null },
]);
const ownerKey = (id: string) => "partylab.organizer." + id;
const owner = localStorage.getItem(ownerKey(slug)) || "";
const completedOnly = ref(new URLSearchParams(location.search).has("finished"));
const items = computed(() =>
  list.value.filter((t) =>
    completedOnly.value ? t.completed === t.games : t.completed < t.games,
  ),
);
const corrections = ref<
  Record<number, { entry: string; score: number; reason: string }>
>({});
const names = computed(() =>
  Object.fromEntries((data.value?.entries || []).map((e) => [e.id, e.name])),
);
const phaseNames: Record<string, string> = {
  planned: "По расписанию",
  lobby: "Сбор игроков",
  playing: "Идёт игра",
  paused: "Пауза",
  finished: "Завершена",
};
const points = (n: number) =>
  n.toLocaleString("ru-RU", { maximumFractionDigits: 4 });
let timer = 0,
  stopped = false,
  request = 0;
async function sync() {
  const stamp = ++request;
  const next = await api<Tournament>("tournaments/" + slug, undefined, {
    "X-Organizer": owner,
  });
  if (stamp !== request || stopped) return;
  data.value = next;
  offline.value = false;
  for (const f of next.fixtures)
    if (
      !corrections.value[f.seq] ||
      (f.results.length &&
        !f.results.some((r) => r.entry === corrections.value[f.seq].entry))
    )
      corrections.value[f.seq] = {
        entry: f.results[0]?.entry || next.entries[0].id,
        score: 0,
        reason: "",
      };
}
async function poll() {
  try {
    await sync();
  } catch {
    offline.value = true;
  } finally {
    if (!stopped) timer = window.setTimeout(poll, 2000);
  }
}
onMounted(() =>
  act(async () => {
    if (slug === "new") {
      await loadProfile();
      games.value = (await api<Game[]>("games")).filter((g) => canHost(g.id));
      for (const [i, p] of plans.value.entries())
        p.game = (games.value[i] || games.value[0])?.id || 0;
    } else if (slug) {
      await sync();
      timer = window.setTimeout(poll, 2000);
    } else {
      const owned = Object.fromEntries(
        Object.keys(localStorage)
          .filter((k) => k.startsWith("partylab.organizer."))
          .map((k) => [k.slice("partylab.organizer.".length), localStorage.getItem(k)]),
      );
      list.value = await api("tournaments/mine", owned);
    }
    ready.value = true;
  }),
);
onUnmounted(() => {
  stopped = true;
  clearTimeout(timer);
});
function create() {
  act(async () => {
    const chosen =
      format.value === "league"
        ? plans.value
        : plans.value.slice(0, format.value === "groups" ? 2 : 1);
    const fixtures = chosen.map((p) => {
      const values = p.scale.trim().split(/[,;\s]+/);
      if (!p.raw && values.some((v) => !/^\d+$/.test(v)))
        throw new Error("Введите целые баллы за места через запятую");
      return {
        game: p.game,
        scale: p.raw ? null : values.map(Number),
        rounds: p.rounds || null,
      };
    });
    const r = await api<{ id: string; organizer: string }>("tournaments", {
      format: format.value,
      groups: groups.value,
      group_mode: groupMode.value,
      qualifiers: qualifiers.value,
      seeding: seeding.value,
      rank_stages: rankStages.value.filter(
        (s) => format.value === "groups" || s === "knockout",
      ),
      title: title.value,
      mode: mode.value,
      entries: roster.value.map((e) => ({
        name: e.name,
        members:
          mode.value === "team"
            ? e.members.split(",").map((s) => s.trim())
            : [],
      })),
      fixtures,
    });
    localStorage.setItem(ownerKey(r.id), r.organizer);
    location.assign("/tournaments/" + r.id);
  });
}
function resolveGroup(index: number, entry: string) {
  const group = data.value?.groups[index];
  if (!group) return;
  act(async () => {
    await api(`tournaments/${slug}/groups/${index + 1}/tiebreak`,
      { entry, signature: group.signature, revision: group.order.length },
      { "X-Organizer": owner });
    await sync();
  });
}
function openRoom(f: Fixture) {
  act(async () => {
    const r = await api<{ code: string; host: string | null }>(
      "tournaments/" + slug + "/games/" + f.seq + "/open",
      {},
      { "X-Organizer": owner },
    );
    if (r.host) {
      localStorage.setItem(hostKey(r.code), r.host);
      localStorage.setItem("partylab.active", r.code);
    }
    const local = localStorage.getItem(hostKey(r.code));
    const authorized =
      r.host ||
      (local &&
        (
          await api<{ isHost: boolean }>("rooms/" + r.code, undefined, {
            "X-Host": local,
          })
        ).isHost);
    location.assign((authorized ? "/host/" : "/display/") + r.code);
  });
}
function correct(f: Fixture) {
  act(async () => {
    try {
      await api(
        "tournaments/" + slug + "/games/" + f.seq + "/correct",
        {
          ...corrections.value[f.seq],
          id: randomKey(),
          revision: f.changes.length,
          code: f.code,
          replay: !!includeReplay.value[f.seq],
        },
        { "X-Organizer": owner },
      );
      corrections.value[f.seq].reason = "";
      includeReplay.value[f.seq] = false;
    } finally {
      await sync();
    }
  });
}
</script>
<template>
  <template v-if="slug === 'new'">
    <h1>Новый турнир</h1>
    <div v-if="ready && !games.length" class="panel stack">
      <p>
        {{
          profile
            ? "У вас пока нет доступа к играм для турнира."
            : "Войдите, чтобы включить свои игры в турнир."
        }}
      </p>
      <div><a class="btn" :href="loginLink()">Личный кабинет</a></div>
    </div>
    <form
      v-if="games.length"
      class="stack tournament-form"
      @submit.prevent="create"
    >
      <section class="panel stack">
        <h2>Параметры турнира</h2>
        <label
          >Название турнира<input
            v-model.trim="title"
            maxlength="48"
            required /></label
        ><label
          >Зачёт<select v-model="mode">
            <option value="individual">Индивидуальный</option>
            <option value="team">Командный</option>
          </select></label
        >
        <label
          >Формат турнира<select v-model="format" aria-label="Формат турнира">
            <option value="league">Общий рейтинг</option>
            <option value="knockout">Плей-офф</option>
            <option value="groups">Группы и плей-офф</option>
          </select></label
        >
        <template v-if="format !== 'league'"
          ><label
            >Посев<select v-model="seeding">
              <option value="ordered">По порядку заявок</option>
              <option value="random">Жеребьёвка</option>
            </select></label
          >
          <div v-if="format === 'groups'" class="row">
            <label
              >Число групп<input
                v-model.number="groups"
                type="number"
                min="2"
                max="32"
                required /></label
            ><label
              >Проходят из группы<input
                v-model.number="qualifiers"
                type="number"
                min="1"
                max="32"
                required
            /></label>
          </div>
          <label v-if="format === 'groups'">Встречи в группе<select v-model="groupMode">
            <option value="shared">Одна общая сессия в группе</option>
            <option value="round_robin">Каждый с каждым</option>
          </select></label>
          <p v-if="format === 'groups' && groupMode === 'round_robin'">
            За победу — 3 балла, за ничью — 1. При равенстве учитывается разница счёта.
          </p>
          <fieldset class="stack">
            <legend>Включить в параллельный рейтинг</legend>
            <label v-if="format === 'groups'"
              ><input v-model="rankStages" value="group" type="checkbox" />
              Групповой этап </label
            ><label
              ><input v-model="rankStages" value="knockout" type="checkbox" />
              Плей-офф</label
            >
          </fieldset></template
        >
      </section>
      <section class="panel stack roster-fields">
        <h2>Состав турнира</h2>
        <div class="row" v-for="(e, i) in roster">
          <label
            >{{ mode === "team" ? "Команда" : "Игрок" }} {{ i + 1
            }}<input required maxlength="48" v-model.trim="e.name" /></label
          ><label v-if="mode === 'team'"
            >Игроки через запятую<input
              required
              v-model="e.members"
              placeholder="Ева, Макс" /></label
          ><button
            type="button"
            v-if="roster.length > 2"
            @click="roster.splice(i, 1)"
          >
            Убрать
          </button>
        </div>
        <button
          type="button"
          v-if="roster.length < 64"
          @click="roster.push({ name: '', members: '' })"
        >
          Добавить в состав
        </button>
      </section>
      <section class="panel stack tournament-program">
        <h2>Программа игр</h2>
        <fieldset
          v-for="(p, i) in format === 'league'
            ? plans
            : plans.slice(0, format === 'groups' ? 2 : 1)"
          class="stack"
        >
          <legend>
            {{
              format === "league"
                ? "Встреча " + (i + 1)
                : format === "groups" && i === 0
                  ? "Игра группового этапа"
                  : "Игра для пар плей-офф"
            }}
          </legend>
          <label
            >Игра<select v-model="p.game" aria-label="Игра">
              <option v-for="g in games" :value="g.id">{{ g.title }}</option>
            </select></label
          ><label
            >Количество раундов<input
              v-model.number="p.rounds"
              type="number"
              min="1"
              max="100"
              placeholder="Все раунды"
          /></label>
          <label
            >Начисление<select v-model="p.raw">
              <option :value="false">Баллы за места</option>
              <option :value="true">Игровой счёт</option>
            </select></label
          ><label v-if="!p.raw"
            >Баллы за 1-е, 2-е и следующие места<input
              v-model="p.scale"
              required
              placeholder="5, 3, 1" /></label
          ><button
            type="button"
            v-if="format === 'league' && plans.length > 2"
            @click="plans.splice(i, 1)"
          >
            Удалить встречу
          </button>
        </fieldset>
        <small
          >Остальные места получают 0. При ничьей игроки делят баллы занятых
          мест поровну.</small
        ><button
          type="button"
          v-if="format === 'league' && plans.length < 40 && games.length"
          @click="
            plans.push({
              game: games[0].id,
              scale: '5, 3, 1',
              raw: false,
              rounds: null,
            })
          "
        >
          Добавить игру
        </button>
      </section>
      <button class="primary" :disabled="busy || !games.length">
        Создать турнир
      </button>
    </form></template
  >
  <template v-else-if="!slug"
    ><section class="hero">
      <Trophy class="library-emblem" aria-hidden="true" />
      <h1>Мои турниры</h1>

      <a class="btn primary" href="/tournaments/new">Создать турнир</a>
    </section>
    <div class="filters">
      <button :aria-pressed="!completedOnly" @click="completedOnly = false">
        Текущие</button
      ><button :aria-pressed="completedOnly" @click="completedOnly = true">
        Завершённые
      </button>
    </div>
    <p v-if="ready && !items.length" class="panel">
      {{
        completedOnly ? "Завершённых турниров пока нет." : "Пока нет турниров."
      }}
    </p>
    <div class="grid">
      <a v-for="t in items" class="card content" :href="'/tournaments/' + t.id"
        ><small>{{
          t.completed === t.games
            ? "Завершён"
            : t.mode === "team"
              ? "Командный зачёт"
              : "Индивидуальный зачёт"
        }}</small>
        <h2>{{ t.title }}</h2>
        <p>Завершено игр · {{ t.completed }} из {{ t.games }}</p></a
      >
    </div></template
  >
  <template v-else-if="data"
    ><section class="hero">
      <p>
        {{ data.mode === "team" ? "Командный зачёт" : "Индивидуальный зачёт" }}
        · {{ data.finished ? "Турнир завершён" : "Турнир" }}
      </p>
      <h1>{{ data.title }}</h1>
      <p>Завершено игр · {{ data.completed }} из {{ data.fixtures.length }}</p>
    </section>
    <p v-if="offline" role="status" class="notice">
      Связь потеряна. Восстанавливаем таблицу…
    </p>
    <p v-if="data.champion" class="notice">
      <b>Победитель финала</b> · {{ names[data.champion] }}
    </p>
    <BracketView
      v-if="data.format !== 'league'"
      :fixtures="data.fixtures"
      :byes="data.byes"
      :names="names"
      :qualifiers="data.qualifiers"
      :round-robin="data.groups"
      @tiebreak="resolveGroup"
    />
    <section v-if="data.rankStages.length" class="panel">
      <h2>Общая таблица</h2>
      <p v-if="data.finished">
        Лидер общего зачёта ·
        {{
          data.table
            .filter((e) => e.rank === 1)
            .map((e) => e.name)
            .join(", ")
        }}
      </p>
      <table class="ranking">
        <thead>
          <tr>
            <th>Место</th>
            <th>{{ data.mode === "team" ? "Команда" : "Игрок" }}</th>
            <th>Баллы</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in data.table">
            <td>{{ data.completed ? r.rank : "·" }}</td>
            <th scope="row">{{ r.name }}</th>
            <td>{{ points(r.points) }}</td>
          </tr>
        </tbody>
      </table>
    </section>
    <section class="stack">
      <h2>Игры турнира</h2>
      <article
        class="panel"
        v-for="f in data.fixtures"
        :id="'fixture-' + f.seq"
      >
        <p class="muted">Встреча {{ f.seq }} · {{ phaseNames[f.phase] }}</p>
        <h3>{{ f.label ? f.label + " · " : "" }}{{ f.title }}</h3>
        <p v-if="f.slots.length">
          {{ f.slots.map((s) => s.label).join(" · ") }}
        </p>
        <p>
          {{
            !f.ranked
              ? "Вне общего зачёта"
              : f.scale
                ? "Баллы за места · " + f.scale.join(" / ")
                : "В зачёт идёт игровой счёт"
          }}
          · Раундов {{ f.rounds }}
        </p>
        <div class="row">
          <button
            v-if="data.isOrganizer && f.phase !== 'finished'"
            class="primary"
            :disabled="busy || !f.ready"
            @click="openRoom(f)"
          >
            {{
              !f.ready
                ? "Ожидает результатов"
                : f.code
                  ? "Открыть комнату"
                  : "Создать комнату встречи"
            }}</button
          ><a
            class="btn"
            v-if="f.code && f.phase !== 'finished'"
            :href="'/join/' + f.code"
            ><LogIn aria-hidden="true" />Войти игроком</a
          ><a
            class="btn"
            v-if="f.phase === 'finished'"
            :href="'/results/' + f.code"
            ><ScrollText aria-hidden="true" />Игровой протокол</a
          >
        </div>
        <details v-if="f.archived.length">
          <summary>Предыдущие протоколы</summary>
          <div v-for="a in f.archived">
            <a class="btn" :href="'/results/' + a.code"
              ><ScrollText aria-hidden="true" />Комната {{ a.code }}</a
            >
            <p v-for="change in a.changes">
              {{ names[change.entry] }} · {{ change.score }} ·
              {{ change.reason }}
            </p>
          </div>
        </details>
        <details v-if="f.results.length">
          <summary>Места и начисления</summary>
          <ul class="list">
            <li v-for="r in f.results">
              {{ r.rank }}. {{ names[r.entry] }} · счёт {{ r.score }}
              <span v-if="r.score !== r.original"
                >(исходный {{ r.original }})</span
              >
              · в зачёт {{ points(r.award) }}
            </li>
          </ul>
        </details>
        <details v-if="f.changes.length">
          <summary>История исправлений</summary>
          <ul>
            <li v-for="c in f.changes">
              {{ names[c.entry] }} · счёт {{ c.score }} · {{ c.reason }}
            </li>
          </ul>
        </details>
        <details v-if="data.isOrganizer && f.phase === 'finished'">
          <summary>Исправить зачётный результат</summary>
          <form class="stack" @submit.prevent="correct(f)">
            <label
              >Участник<select v-model="corrections[f.seq].entry">
                <option v-for="r in f.results" :value="r.entry">
                  {{ names[r.entry] }}
                </option>
              </select></label
            ><label
              >Исправленный игровой счёт<input
                v-model.number="corrections[f.seq].score"
                type="number"
                required /></label
            ><label
              >Причина<input
                v-model.trim="corrections[f.seq].reason"
                maxlength="180"
                required /></label
            ><label v-if="data.format !== 'league'"
              ><input type="checkbox" v-model="includeReplay[f.seq]" />
              Разрешить переигровку начатых встреч, если меняется состав</label
            ><button :disabled="busy">Пересчитать зачёт</button>
          </form>
        </details>
      </article>
    </section>
    <details class="panel">
      <summary>Заявки и состав</summary>
      <ul>
        <li v-for="e in data.entries">
          {{ e.name
          }}<span v-if="data.mode === 'team'">
            · {{ e.members.map((m) => m.name).join(", ") }}</span
          >
        </li>
      </ul>
    </details></template
  >
</template>
<style scoped>
.roster-fields {
  align-self: start;
}
.roster-fields label {
  flex: 1 1 11rem;
}
.roster-fields .row {
  align-items: end;
}
.tournament-program fieldset {
  background: #f9f6f7;
}
@media (min-width: 55rem) {
  .tournament-form {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-items: start;
  }
  .tournament-program,
  .tournament-form > button {
    grid-column: 1/-1;
  }
  .tournament-program fieldset {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .tournament-form > button {
    justify-self: start;
  }
}

.ranking {
  width: 100%;
  border-collapse: collapse;
  font-variant-numeric: tabular-nums;
}
.ranking td,
.ranking th {
  text-align: left;
  padding: 0.65rem 0.35rem;
  border-bottom: 1px solid var(--line);
}
.ranking tr > :last-child {
  text-align: right;
}
.ranking thead {
  color: var(--dim);
}
.ranking tbody tr:first-child {
  background: var(--active);
}
</style>
