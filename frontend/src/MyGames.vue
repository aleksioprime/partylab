<script setup lang="ts">
import { Layers } from "@lucide/vue";
import { computed, onMounted, ref } from "vue";
import { act, api, page } from "./shared";
interface Item {
  code: string;
  title: string;
  phase: string;
  isHost: boolean;
  finished: string | null;
  closedAt: string | null;
  superseded: boolean;
  tournament: string | null;
}
const rooms = ref<Item[]>([]),
  history = ref(
    page === "history" || new URLSearchParams(location.search).has("finished"),
  ),
  ready = ref(false);
const filtered = computed(() =>
  rooms.value.filter(
    (r) => (["finished", "cancelled"].includes(r.phase) || r.superseded) === history.value,
  ),
);
const phases: Record<string, string> = {
  lobby: "Сбор игроков",
  playing: "Идёт игра",
  paused: "Пауза",
  finished: "Завершена",
  cancelled: "Закрыта без результата",
};
onMounted(() =>
  act(async () => {
    const keys = Object.keys(localStorage).filter((k) =>
      k.startsWith("partylab.host."),
    );
    const credentials = Object.fromEntries(
      keys.map((k) => [
        k.slice("partylab.host.".length),
        localStorage.getItem(k),
      ]),
    );
    rooms.value = await api("library/rooms", credentials);
    ready.value = true;
  }),
);
</script>
<template>
  <section class="hero">
    <Layers class="library-emblem" aria-hidden="true" />
    <h1>Мои игры</h1>
    <p>Ваши комнаты, текущие игры и сохранённые результаты.</p>
    <a class="btn primary" href="/">Выбрать игру</a>
  </section>
  <div class="filters">
    <button :aria-pressed="!history" @click="history = false">Текущие</button
    ><button :aria-pressed="history" @click="history = true">
      Архив
    </button>
  </div>
  <p class="panel" v-if="ready && !filtered.length">
    {{ history ? "Архив игр пока пуст." : "Текущих игр пока нет." }}
  </p>
  <div class="grid">
    <a
      v-for="r in filtered"
      class="card content"
      :href="
        (history ? '/results/' : r.isHost ? '/host/' : '/display/') + r.code
      "
      ><small
        >{{ r.superseded ? "Предыдущий протокол" : phases[r.phase] }} ·
        {{ r.code }}</small
      >
      <h2>{{ r.title }}</h2>
      <span v-if="r.tournament">Турнирная встреча</span
      ><small v-if="r.finished || r.closedAt">{{
        new Date((r.finished || r.closedAt)!).toLocaleString("ru-RU")
      }}</small></a
    >
  </div>
</template>
