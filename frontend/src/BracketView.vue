<script setup lang="ts">
import { ArrowDownRight } from "@lucide/vue";
import { computed, ref } from "vue";
import { busy } from "./shared";

interface Slot {
  id: string | null;
  label: string;
}

interface DrawFixture {
  seq: number;
  stage?: string;
  label?: string;
  level?: number;
  slots?: Slot[];
  phase: string;
  winner?: string | null;
  results: { entry: string; rank: number; place: number; score: number }[];
}

const props = defineProps<{
  fixtures: DrawFixture[];
  byes: { label: string; entry: string | null }[];
  names: Record<string, string>;
  qualifiers: number;
  roundRobin: {
    label: string;
    matches: number[];
    complete: boolean;
    pending: string[];
    rows: { entry: string; place: number; points: number; difference: number }[];
  }[];
}>();
const emit = defineEmits<{ tiebreak: [index: number, entry: string] }>();
const chosenTiebreak = ref<Record<number, string>>({});

const groups = computed(() =>
  props.fixtures.filter((f) => f.stage === "group"),
);
const rounds = computed(() => {
  const knockout = props.fixtures.filter((f) => f.stage === "knockout");
  const levels = [...new Set(knockout.map((f) => f.level ?? 1))].sort(
    (a, b) => a - b,
  );
  return levels.map((level, index) => {
    const roundsToFinal = levels.length - index - 1;
    const label =
      ["Финал", "Полуфиналы", "Четвертьфиналы"][roundsToFinal] ??
      `1/${2 ** roundsToFinal} финала`;
    return {
      level,
      label,
      matches: knockout.filter((f) => (f.level ?? 1) === level),
    };
  });
});

const chosen = ref<number>();
const currentLevel = computed(
  () =>
    chosen.value ??
    rounds.value.find((r) =>
      r.matches.some(
        (f) => f.phase !== "finished" && f.slots?.every((s) => s.id),
      ),
    )?.level ??
    rounds.value.find((r) => r.matches.some((f) => f.phase !== "finished"))
      ?.level ??
    rounds.value.at(-1)?.level,
);

function slotName(slot: Slot) {
  return (slot.id && props.names[slot.id]) || slot.label || "Ожидаем участника";
}

function groupRows(group: DrawFixture) {
  if (!group.results.length) {
    return (group.slots || []).map((s) => ({
      name: slotName(s),
      place: "—",
      score: "—",
      qualified: false,
      pending: false,
    }));
  }
  return group.results
    .slice()
    .sort((a, b) => a.place - b.place)
    .map((r) => {
      const tied = group.results.filter((x) => x.place === r.place).length;
      const inZone = r.place <= props.qualifiers;
      const pending = inZone && r.place + tied - 1 > props.qualifiers;
      return {
        name: props.names[r.entry],
        place: String(r.place),
        score: String(r.score),
        qualified: inZone && !pending,
        pending,
      };
    });
}

function matchStatus(f: DrawFixture) {
  if (f.phase === "finished")
    return f.winner ? "Завершена" : "Требуется тай-брейк";
  if (f.phase === "lobby") return "Сбор игроков";
  if (f.phase === "playing") return "Идёт игра";
  if (f.phase === "paused") return "Пауза";
  return f.slots?.every((s) => s.id) ? "Можно начинать" : "Ожидает результатов";
}
</script>

<template>
  <section v-if="roundRobin.length" class="panel draw">
    <h2>Групповой этап · каждый с каждым</h2>
    <p class="muted">Мест в плей-офф от каждой группы · {{ qualifiers }}</p>
    <div class="group-grid">
      <article v-for="(group, index) in roundRobin" :key="group.label" class="stack">
        <h3>{{ group.label }}</h3>
        <table class="group-ranks">
          <thead><tr><th>Место</th><th>Участник</th><th>Баллы</th><th>Разница счёта</th></tr></thead>
          <tbody>
            <tr v-for="r in group.rows" :key="r.entry">
              <td>{{ r.place }}</td>
              <th scope="row">
                {{ names[r.entry] }}
                <small v-if="group.pending.includes(r.entry)">Тай-брейк</small>
                <small v-else-if="group.complete && r.place <= qualifiers">В плей-офф</small>
              </th>
              <td>{{ r.points }}</td><td>{{ r.difference }}</td>
            </tr>
          </tbody>
        </table>
        <form v-if="group.pending.length" class="stack"
          @submit.prevent="emit('tiebreak', index, chosenTiebreak[index])">
          <label>Кто выиграл тай-брейк
            <select v-model="chosenTiebreak[index]" required>
              <option disabled value="">Выберите участника</option>
              <option v-for="entry in group.pending" :key="entry" :value="entry">{{ names[entry] }}</option>
            </select>
          </label>
          <button :disabled="busy || !group.pending.includes(chosenTiebreak[index])">Записать победителя</button>
        </form>
        <details>
          <summary>Встречи группы · {{ group.matches.length }}</summary>
          <ul>
            <li v-for="seq in group.matches" :key="seq">
              <a :href="'#fixture-' + seq">{{ fixtures[seq - 1].slots?.map(slotName).join(' — ') }}</a>
            </li>
          </ul>
        </details>
      </article>
    </div>
  </section>
  <section v-else-if="groups.length" class="panel draw">
    <h2>Групповой этап</h2>
    <p class="muted">Мест в плей-офф от каждой группы · {{ qualifiers }}</p>
    <div class="group-grid">
      <article v-for="group in groups" :key="group.seq" class="stack">
        <h3>
          <a class="btn" :href="'#fixture-' + group.seq"
            >{{ group.label || "Группа" }} <ArrowDownRight aria-hidden="true"
          /></a>
        </h3>
        <table class="group-ranks">
          <thead>
            <tr>
              <th>Место</th>
              <th>Участник</th>
              <th>Счёт</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in groupRows(group)" :key="row.name">
              <td>{{ row.place }}</td>
              <th scope="row">
                {{ row.name }}
                <small v-if="row.qualified">В плей-офф</small>
                <small v-else-if="row.pending">На границе отбора</small>
              </th>
              <td>{{ row.score }}</td>
            </tr>
          </tbody>
        </table>
      </article>
    </div>
  </section>
  <section v-if="rounds.length" class="panel draw">
    <h2>Сетка плей-офф</h2>
    <div v-if="byes.length" class="passes">
      <strong>Свободный проход</strong>
      <span>{{
        byes.map((b) => (b.entry && names[b.entry]) || b.label).join(", ")
      }}</span>
    </div>
    <nav v-if="rounds.length > 1" class="round-nav" aria-label="Круг сетки">
      <button
        v-for="r in rounds"
        :key="r.level"
        type="button"
        :aria-pressed="currentLevel === r.level"
        @click="chosen = r.level"
      >
        {{ r.label }}
      </button>
    </nav>
    <div class="draw-scroll" tabindex="0" aria-label="Встречи плей-офф">
      <div class="rounds">
        <section
          v-for="r in rounds"
          :key="r.level"
          class="round"
          :class="{ current: r.level === currentLevel }"
        >
          <h3>{{ r.label }}</h3>
          <div class="match-column">
            <a
              v-for="f in r.matches"
              :key="f.seq"
              class="draw-match"
              :href="'#fixture-' + f.seq"
            >
              <small>Встреча {{ f.seq }} · {{ matchStatus(f) }}</small>
              <div
                v-for="(slot, i) in f.slots"
                :key="i"
                class="side"
                :class="{ winner: !!slot.id && f.winner === slot.id }"
              >
                <span
                  >{{ slotName(slot)
                  }}<small v-if="slot.id && f.winner === slot.id"
                    >Победитель</small
                  ></span
                >
                <strong>{{
                  f.results.find((x) => x.entry === slot.id)?.score ?? "—"
                }}</strong>
              </div>
            </a>
          </div>
        </section>
      </div>
    </div>
  </section>
</template>

<style scoped>
.draw {
  min-width: 0;
}
.group-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(18rem, 100%), 1fr));
  gap: 1.5rem;
}
.group-ranks {
  border-collapse: collapse;
  width: 100%;
}
.group-ranks th,
.group-ranks td {
  border-bottom: 1px solid var(--line);
  padding: 0.5rem 0.3rem;
  text-align: left;
}
.group-ranks tr > :last-child {
  text-align: right;
}
.group-ranks tbody th,
.side span {
  overflow-wrap: anywhere;
}
.group-ranks small,
.winner small {
  display: block;
  color: var(--green);
  font-size: 0.82rem;
}
.rounds {
  display: flex;
  gap: 1.25rem;
}
.round {
  flex: 1 0 12rem;
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.round h3 {
  margin: 0 0 0.75rem;
}
.match-column {
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: space-around;
  gap: 0.75rem;
}
.draw-match {
  position: relative;
  display: block;
  color: inherit;
  text-decoration: none;
  border: 1px solid var(--line);
  border-radius: 0.65rem;
  background: var(--paper);
}
.draw-match:hover,
.draw-match:focus-visible {
  border-color: var(--green);
}
.round:not(:last-child) .draw-match::after {
  content: "";
  position: absolute;
  top: 50%;
  left: 100%;
  width: 0.65rem;
  border-top: 1px solid var(--line);
}
.draw-match > small {
  display: block;
  padding: 0.45rem 0.65rem 0.15rem;
  color: var(--dim);
}
.side {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 0.75rem;
  margin: 0 0.65rem;
  padding: 0.35rem 0;
  font-variant-numeric: tabular-nums;
}
.side + .side {
  border-top: 1px solid var(--line);
}
.winner {
  color: var(--green);
  font-weight: 700;
}
.passes {
  border-inline-start: 0.2rem solid var(--green);
  padding: 0.3rem 0.7rem;
}
.passes span {
  display: block;
  overflow-wrap: anywhere;
}
.draw-scroll {
  overflow-x: auto;
  padding: 0.2rem 0.15rem 0.65rem;
}
.round-nav {
  display: none;
}
@media (max-width: 45rem) {
  .round-nav {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }
  .round-nav button {
    min-height: 44px;
    padding: 0.35rem 0.65rem;
  }
  .round-nav button[aria-pressed="true"] {
    color: white;
    background: var(--green);
  }
  .round:not(.current) {
    display: none;
  }
  .round:not(:last-child) .draw-match::after {
    display: none;
  }
}
</style>
