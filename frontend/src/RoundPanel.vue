<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { busy, page, slug, type Room } from "./shared";
const props = defineProps<{ room: Room; host: boolean }>();
const emit = defineEmits<{
  command: [action: string, fields?: Record<string, unknown>];
  submit: [answers: string[]];
}>();
const a = computed(() => props.room.activity);
const active = computed(() => props.room.phase === "playing");
const now = ref(0);
let offset = 0,
  tick: number;
watch(
  () => a.value.serverTime,
  (serverTime) => {
    offset = serverTime - performance.now() / 1000;
    now.value = serverTime;
  },
  { immediate: true },
);
onMounted(() => {
  tick = window.setInterval(
    () => (now.value = offset + performance.now() / 1000),
    150,
  );
});
onUnmounted(() => clearInterval(tick));
const left = computed(() =>
  Math.max(
    0,
    Math.ceil(
      a.value.remaining ??
        (a.value.deadline === null
          ? a.value.seconds
          : a.value.deadline - now.value),
    ),
  ),
);
const clock = computed(
  () =>
    Math.floor(left.value / 60) +
    ":" +
    String(left.value % 60).padStart(2, "0"),
);
const closed = computed(
  () => a.value.closed || (a.value.deadline !== null && left.value === 0),
);
const playerView = computed(() => page === "play" || page === "join");
const draftKey =
  "partylab.sheet." +
  slug +
  "." +
  props.room.round +
  "." +
  localStorage.getItem("partylab.player." + slug);
function initialAnswers() {
  if (a.value.mySheet) return a.value.mySheet.answers;
  try {
    const saved = JSON.parse(localStorage.getItem(draftKey) || "null");
    if (Array.isArray(saved) && saved.length === a.value.questions.length)
      return saved as string[];
  } catch {}
  return a.value.questions.map(() => "");
}
const draft = ref(initialAnswers());
watch(
  draft,
  (v) => {
    if (playerView.value) localStorage.setItem(draftKey, JSON.stringify(v));
  },
  { deep: true },
);
const points = ref<Record<string, number>>({});
const entry = ref(props.room.standings[0]?.id || "");
const measure = ref<number>();
const name = (id: string) =>
  props.room.standings.find((s) => s.id === id)?.name;
</script>
<template>
  <div class="stack round-tools">
    <template v-if="a.kind === 'private'"
      ><p>Карточку получает {{ a.recipient }}</p>
      <p v-if="a.personal" class="notice">
        <b>Ваше задание</b> · {{ a.personal }}
      </p></template
    >
    <div
      class="row"
      v-if="
        a.seconds && !(a.closed && a.deadline === null && a.remaining === null)
      "
    >
      <span class="round-clock" role="timer" aria-label="Оставшееся время">{{
        clock
      }}</span>
      <span>{{
        !active
          ? "На паузе"
          : closed
            ? "Время завершено"
            : a.deadline
              ? "До конца раунда"
              : "Лимит времени"
      }}</span>
      <button
        v-if="host && a.kind === 'trial'"
        :disabled="busy || !active"
        @click="emit('command', 'timer')"
      >
        {{ a.deadline === null ? "Запустить таймер" : "Начать новую попытку" }}
      </button>
    </div>
    <template v-if="a.kind === 'trial'">
      <form
        v-if="host && !a.trialAwarded"
        class="row"
        @submit.prevent="emit('command', 'measure', { entry, value: measure })"
      >
        <label
          >Участник<select v-model="entry">
            <option v-for="s in room.standings" :value="s.id">
              {{ s.name }}
            </option>
          </select></label
        ><label
          >Результат, {{ a.unit
          }}<input
            type="number"
            step="any"
            min="0"
            max="1000000000"
            required
            v-model="measure" /></label
        ><button :disabled="busy || !active">Записать замер</button>
      </form>
      <ul class="list" v-if="a.measurements.length">
        <li v-for="m in a.measurements">
          {{ name(m.entry) }} · {{ m.value }} {{ m.unit }}
        </li>
      </ul>
      <button v-if="host && room.settings?.trial_order && room.settings.trial_order !== 'manual' &&
        a.measurements.length && !a.trialAwarded"
        :disabled="busy || !active" @click="emit('command', 'award_trial')">
        Начислить за лучший замер · {{ room.settings.trial_points }}
      </button>
      <p v-if="a.trialAwarded" class="notice">Баллы за лучший замер начислены</p>
    </template>
    <template v-if="a.kind === 'quiz'">
      <form
        v-if="playerView && a.canSubmit && !a.mySheet"
        class="stack"
        @submit.prevent="emit('submit', draft.slice())"
      >
        <fieldset
          v-for="(q, i) in a.questions"
          :disabled="busy || closed || !active"
        >
          <legend>{{ q.text }}</legend>
          <div class="stack" v-if="q.options.length">
            <label v-for="v in q.options" class="answer-choice"
              ><input
                type="radio"
                :name="'q' + i"
                :value="v"
                v-model="draft[i]"
                required
              />
              {{ v }}</label
            >
          </div>
          <textarea
            v-else
            :aria-label="q.text"
            v-model="draft[i]"
            maxlength="500"
            required
          ></textarea>
        </fieldset>
        <button
          class="primary"
          :disabled="busy || closed || !active || draft.some((v) => !v.trim())"
        >
          {{ closed ? "Приём закрыт" : "Сдать бланк" }}
        </button>
      </form>
      <template v-else
        ><div v-for="(q, i) in a.questions">
          <h3>{{ q.text }}</h3>
          <p v-if="a.mySheet">Ваш ответ · {{ a.mySheet.answers[i] }}</p>
          <p v-else-if="q.options.length">{{ q.options.join(" · ") }}</p>
        </div></template
      >
      <p v-if="playerView && a.mySheet" class="notice">
        {{
          a.mySheet.points === null
            ? "Бланк принят. Ожидайте проверки."
            : "Бланк проверен. Баллы: " + a.mySheet.points
        }}
      </p>
      <p v-else-if="playerView && !a.canSubmit && room.teams.length">
        Бланк сдаёт представитель команды.
      </p>
      <template v-if="host">
        <div class="row">
          <h3>
            Сдано бланков · {{ a.sheets.length }} из {{ room.standings.length }}
          </h3>
          <button
            v-if="!closed"
            @click="emit('command', 'close')"
            :disabled="busy || !active"
          >
            Закрыть приём
          </button>
        </div>
        <section
          v-for="sheet in a.sheets"
          :key="sheet.entry"
          class="panel stack"
        >
          <h3>{{ name(sheet.entry) }}</h3>
          <p v-for="(answer, i) in sheet.answers">
            {{ a.questions[i].text }} · <strong>{{ answer }}</strong>
          </p>
          <p v-if="sheet.points !== null">Начислено · {{ sheet.points }}</p>
          <form
            v-else-if="closed"
            class="row"
            @submit.prevent="
              emit('command', 'review', {
                entry: sheet.entry,
                delta: points[sheet.entry] ?? 1,
              })
            "
          >
            <label
              >Баллы за бланк<input
                type="number"
                required
                min="-10000"
                max="10000"
                step="1"
                :value="points[sheet.entry] ?? 1"
                @input="
                  points[sheet.entry] = (
                    $event.target as HTMLInputElement
                  ).valueAsNumber
                " /></label
            ><button class="primary" :disabled="busy || !active">
              Подтвердить оценку
            </button>
          </form>
        </section>
      </template>
    </template>
  </div>
</template>
<style scoped>
.round-tools:empty {
  display: none;
}

.round-clock {
  padding: 0.25em 0.48em;
  border-radius: 0.5rem;
  color: #ffe0b9;
  background: #33253b;
  font-variant-numeric: tabular-nums;
  font:
    700 clamp(1.7rem, 5vw, 3rem)/1.1 ui-monospace,
    monospace;
  letter-spacing: -0.04em;
}
</style>
