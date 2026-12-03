<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import {
  ArrowDown,
  ArrowRight,
  Clock3,
  Pencil,
  Printer,
  Search,
  UsersRound,
} from "@lucide/vue";
import { profile, canHost, loginLink } from "./account";
import { api, act, page, slug, busy, hostKey, type Game } from "./shared";
const games = ref<Game[]>([]),
  game = ref<Game>(),
  category = ref(""),
  query = ref(""),
  players = ref<number>(),
  minutes = ref<number>();
const teams = ref(false),
  rounds = ref(1);
const ready = ref(false),
  selected = ref<number[]>([]),
  print = () => window.print();
const active = ref("");
const settings = ref({ score_step: 1, chips: 100, ante: 1, trial_order: "manual", trial_points: 1 });
const has = (kind: string) => game.value?.cards.slice(0, rounds.value).some(c => c.kind === kind);
const printKey = ref<string[]>();
async function loadPrintKey() {
  if (printKey.value) printKey.value = undefined;
  else if (game.value) await act(async () => {
    printKey.value = await api<string[]>(`games/${game.value!.id}/print-key?version=${game.value!.version}`);
  });
}
const artwork: Record<string, string> = {
  Ассоциации: "words",
  Викторины: "dice",
  Испытания: "paper",
  "На слух": "record",
  "Мультимедийный квиз": "headphones",
  "Игра с кнопкой": "buzzer",
  "Торги фишками": "chips",
};
const cover = (category: string) =>
  "/art/" + (artwork[category] || "pawns") + ".webp";
const filtered = computed(() =>
  games.value.filter(
    (g) =>
      (!category.value || g.category === category.value) &&
      (!players.value ||
        (players.value >= g.minimum && players.value <= g.maximum)) &&
      (!minutes.value || minutes.value >= g.minutes) &&
      [g.title, g.description, g.equipment]
        .join(" ")
        .toLowerCase()
        .includes(query.value.toLowerCase()),
  ),
);
onMounted(() =>
  act(async () => {
    if (slug) {
      game.value = await api<Game>("games/" + slug);
      rounds.value = game.value.cards.length;
      selected.value = game.value.cards.map((_, i) => i);
    } else {
      games.value = await api("games");
      const code = localStorage.getItem("partylab.active");
      if (code) {
        const rooms = await api<
          { code: string; isHost: boolean; phase: string }[]
        >("library/rooms", {
          [code]: localStorage.getItem(hostKey(code)) || "account",
        });
        if (
          rooms.some(
            (r) => r.code === code && r.isHost && !["finished", "cancelled"].includes(r.phase),
          )
        )
          active.value = code;
      }
    }
    ready.value = true;
  }),
);
function create() {
  act(async () => {
    const r = await api<{ code: string; host: string }>("rooms", {
      game: game.value?.id,
      rounds: rounds.value,
      teams: teams.value,
      settings: settings.value,
    });
    localStorage.setItem(hostKey(r.code), r.host);
    localStorage.setItem("partylab.active", r.code);
    location.assign("/host/" + r.code);
  });
}
</script>
<template>
  <template v-if="game">
    <section class="hero game-hero">
      <img class="game-art" :src="cover(game.category)" alt="" />
      <p>{{ game.category }}</p>
      <h1>{{ game.title }}</h1>
      <p>{{ game.description }}</p>
      <div v-if="page !== 'print'" class="row hero-actions no-print">
        <a v-if="profile?.is_admin" class="btn" :href="'/editor/' + game.id"
          ><Pencil aria-hidden="true" />Редактировать игру</a
        >
        <a class="btn" :href="'/print/' + game.id"
          ><Printer aria-hidden="true" />Карточки для печати</a
        >
      </div>
    </section>
    <template v-if="page === 'print'"
      ><div class="row no-print">
        <button @click="print" :disabled="!selected.length">
          Печать на А4 · {{ selected.length }}</button
        ><span>Отметьте карточки для печати</span>
        <button v-if="canHost(game.id)" type="button" @click="loadPrintKey" :aria-pressed="!!printKey">
          {{ printKey ? "Убрать лист ведущего" : "Добавить лист ведущего" }}
        </button>
      </div>
      <div class="print-cards">
        <article
          v-for="(card, i) in game.cards"
          class="stack"
          :class="{ 'no-print': !selected.includes(i) }"
        >
          <label class="no-print"
            ><input type="checkbox" v-model="selected" :value="i" /> В
            набор</label
          >
          <p>
            <small>Карточка {{ i + 1 }}</small>
          </p>
          <h3>{{ card.prompt }}</h3>
          <div v-for="q in card.questions">
            <p>{{ q.text }}</p>
            <small>{{ q.options.join(" · ") }}</small>
          </div>
        </article>
      </div>
      <section v-if="printKey && selected.length" class="print-key panel">
        <h2>Лист ведущего</h2>
        <ol>
          <li v-for="i in selected.slice().sort((a,b) => a-b)" :key="i" :value="i + 1">
            {{ game.cards[i].prompt }} · {{ printKey[i] || "Ответ обсуждается устно" }}
          </li>
        </ol>
      </section>
      </template
    >
    <template v-else
      ><div class="grid">
        <article class="panel">
          <h2>Правила</h2>
          <p>{{ game.rules }}</p>
          <p><strong>Инвентарь</strong> · {{ game.equipment }}</p>
          <p>
            {{ game.minimum }}–{{ game.maximum }} игроков ·
            {{ game.minutes }} мин
          </p>
        </article>
        <form class="panel stack" @submit.prevent="create">
          <h2>Создать комнату</h2>
          <label
            >Зачёт<select v-model="teams">
              <option :value="false">Каждый за себя</option>
              <option :value="true">Две команды</option>
            </select></label
          ><label
            >Количество раундов<input
              type="number"
              v-model="rounds"
              min="1"
              :max="game.cards.length"
              required /></label>
          <details v-if="canHost(game.id)">
            <summary>Настроить счёт</summary>
            <div class="stack">
              <label>Шаг ручного начисления<input type="number" min="1" max="10000" required v-model.number="settings.score_step" /></label>
              <template v-if="has('trial')">
                <label>Лучший замер<select v-model="settings.trial_order">
                  <option value="manual">Определяет ведущий</option>
                  <option value="higher">Большее значение</option>
                  <option value="lower">Меньшее значение</option>
                </select></label>
                <label v-if="settings.trial_order !== 'manual'">Баллы за лучший замер<input type="number" min="1" max="10000" required v-model.number="settings.trial_points" /></label>
              </template>
              <template v-if="has('stock')">
                <label>Стартовый запас фишек<input type="number" min="1" max="10000" required v-model.number="settings.chips" /></label>
                <label>Взнос в банк<input type="number" min="1" :max="settings.chips" required v-model.number="settings.ante" /></label>
              </template>
            </div>
          </details>
          <button v-if="canHost(game.id)" class="primary" :disabled="busy">
            Создать комнату</button
          ><a v-else-if="!profile" class="btn primary" :href="loginLink()"
            >Войти для создания комнаты</a
          >
          <p v-else class="notice">
            Чтобы провести эту игру, запросите доступ у администратора.
          </p>
        </form>
      </div>
    </template>
  </template>
  <template v-else-if="!slug"
    ><section class="hero catalog-hero">
      <h1>Игры <span>для компании</span></h1>
      <p>
        Выберите игру, соберите друзей по QR-коду и откройте счёт на общем
        экране.
      </p>
      <a v-if="active" class="btn primary" :href="'/host/' + active"
        >Вернуться в комнату</a
      >
      <a v-else class="btn primary" href="#catalog"
        >Выбрать игру <ArrowDown aria-hidden="true"
      /></a>
    </section>
    <div class="catalog-heading row" id="catalog">
      <h2>Каталог игр</h2>
      <small v-if="ready" aria-live="polite"
        >{{ filtered.length }} из {{ games.length }}</small
      >
    </div>
    <div class="filters catalog-filters">
      <div class="search-field">
        <Search aria-hidden="true" /><input
          type="search"
          v-model="query"
          placeholder="Название или инвентарь"
          aria-label="Поиск по названию или инвентарю"
        />
      </div>
      <select v-model="category" aria-label="Категория">
        <option value="">Все категории</option>
        <option v-for="c in new Set(games.map((g) => g.category))">
          {{ c }}
        </option></select
      ><input
        type="number"
        v-model="players"
        placeholder="Игроков"
        aria-label="Количество игроков"
        min="1"
        max="64"
      /><input
        type="number"
        v-model="minutes"
        placeholder="Минут до"
        aria-label="Максимальная длительность"
        min="1"
      />
    </div>
    <div class="grid catalog-grid">
      <a class="card" v-for="g in filtered" :key="g.id" :href="'/games/' + g.id"
        ><div class="cover">
          <img
            :src="cover(g.category)"
            alt=""
            loading="lazy"
            width="512"
            height="384"
          />
          <small>{{ g.category }}</small>
        </div>
        <div class="content">
          <h3>{{ g.title }}</h3>
          <p>{{ g.description }}</p>
          <div class="card-facts">
            <span
              ><UsersRound aria-hidden="true" />{{ g.minimum }}–{{
                g.maximum
              }}
              игроков</span
            >
            <span><Clock3 aria-hidden="true" />{{ g.minutes }} мин</span
            ><ArrowRight class="card-arrow" aria-hidden="true" />
          </div></div
      ></a>
    </div>
    <p v-if="ready && !filtered.length" class="notice">
      По этим условиям игр нет.
    </p>
  </template>
</template>
<style scoped>
@media print {
  .print-key { break-before: page; }
  .print-key li { break-inside: avoid; }
}
</style>
