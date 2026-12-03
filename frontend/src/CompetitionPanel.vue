<script setup lang="ts">
import { computed, ref, watch } from "vue";
import NumericPad from "./NumericPad.vue";
import { busy, type Room } from "./shared";
const props = defineProps<{ room: Room; host: boolean; connected: boolean }>();
const emit = defineEmits<{
  command: [op: string, fields?: Record<string, unknown>];
  move: [op: string, fields?: Record<string, unknown>];
}>();
const b = computed(() => props.room.activity.board),
  h = computed(() => props.room.activity.stock);
const answer = ref("");
watch(() => [b.value?.current, b.value?.speaker, b.value?.phase], () => {
  if (b.value?.phase === "read" || b.value?.phase === "pick") answer.value = "";
});
const inactive = computed(
  () => busy.value || !props.connected || props.room.phase !== "playing",
);
const name = (id: string | null) =>
  props.room.standings.find((e) => e.id === id)?.name ?? "";
const topics = computed(() => [...new Set(b.value?.tiles.map((t) => t.topic))]);
const prices = computed(() =>
  [...new Set(b.value?.tiles.map((t) => t.price))].sort((a, b) => a - b),
);
const idx = (topic: string, price: number) =>
  b.value!.tiles.findIndex((t) => t.topic === topic && t.price === price);
const canPick = computed(
  () =>
    props.host ||
    (b.value?.entry === b.value?.chooser && props.room.activity.canSubmit),
);
function pick(tile: number) {
  if (props.host) emit("command", "pick", { tile });
  else emit("move", "pick", { tile });
}
const digits = ref(""),
  raiseTo = ref(0);
watch(
  () => h.value?.price,
  (p) => (raiseTo.value = (p ?? 0) + 1),
  { immediate: true },
);
const myTurn = computed(
  () =>
    !!h.value?.entry &&
    h.value.entry === h.value.turn &&
    props.room.activity.canSubmit,
);
const due = computed(() =>
  h.value?.entry ? h.value.price - (h.value.paidIn[h.value.entry] ?? 0) : 0,
);
const betNames: Record<string, string> = {
  check: "чек",
  call: "уравнивание",
  raise: "повышение",
  fold: "пас",
};
</script>
<template>
  <div v-if="b" class="stack">
    <template v-if="b.phase === 'pick' || b.phase === 'done'">
      <p class="phase-note" role="status">
        {{
          b.phase === "done" ? "Поле сыграно" : "Выбирает " + name(b.chooser)
        }}
      </p>
      <div class="field-scroll">
        <table class="game-board">
          <caption class="muted">
            Темы и стоимость вопросов
          </caption>
          <tbody>
            <tr v-for="topic in topics">
              <th scope="row">{{ topic }}</th>
              <td v-for="price in prices">
                <button
                  v-if="idx(topic, price) >= 0"
                  class="board-cell"
                  :class="{ used: b.used.includes(idx(topic, price)) }"
                  :aria-label="topic + ' · ' + price"
                  :disabled="
                    inactive ||
                    !canPick ||
                    b.phase !== 'pick' ||
                    b.used.includes(idx(topic, price))
                  "
                  @click="pick(idx(topic, price))"
                >
                  {{ price }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <template v-else-if="b.current !== null">
      <p class="muted">
        {{ b.tiles[b.current].topic }} · {{ b.tiles[b.current].price }} очков
      </p>
      <h2>{{ b.question }}</h2>
      <p class="phase-note" role="status">
        {{
          b.phase === "judge"
            ? "Отвечает " + (b.speaker || name(b.responder))
            : b.phase === "open"
              ? "Кнопка открыта"
              : b.phase === "reveal"
                ? b.verdict
                : "Ведущий читает вопрос"
        }}
      </p>
      <button
        v-if="b.entry && b.phase !== 'reveal'"
        class="buzz-button"
        :disabled="inactive || b.phase !== 'open' || b.missed.includes(b.entry)"
        @click="emit('move', 'buzz')"
      >
        {{
          b.missed.includes(b.entry)
            ? "Попытка использована"
            : b.phase === "open"
              ? "Ответить"
              : "Кнопка закрыта"
        }}
      </button>
      <p v-if="b.answer">
        <b>{{
          b.phase === "reveal" ? "Правильный ответ" : "Эталон для ведущего"
        }}</b>
        · {{ b.answer }}
      </p>
      <form v-if="b.phase === 'judge' && b.canAnswer && b.mode !== 'oral' && !b.submission"
        class="stack" @submit.prevent="emit('move', 'board_answer', { answer })">
        <label v-if="b.mode === 'text'">Ваш ответ
          <input v-model.trim="answer" required maxlength="500" />
        </label>
        <fieldset v-else class="stack">
          <legend>Выберите ответ</legend>
          <label v-for="option in b.options" :key="option" class="answer-choice">
            <input type="radio" name="board-answer" required :value="option" v-model="answer" /> {{ option }}
          </label>
        </fieldset>
        <button class="primary" :disabled="inactive || !answer">Отправить ответ</button>
      </form>
      <p v-if="b.submission" class="notice"><b>{{ host ? "Ответ игрока" : "Ответ принят" }}</b> · {{ b.submission }}</p>
      <div v-if="host" class="row">
        <button
          v-if="b.phase === 'read'"
          class="primary"
          :disabled="inactive"
          @click="emit('command', 'open_buzz')"
        >
          Открыть кнопку
        </button>
        <template v-if="b.phase === 'judge'"
          ><button
            class="primary"
            :disabled="inactive || (b.mode !== 'oral' && !b.submission)"
            @click="emit('command', 'correct')"
          >
            Верно · +{{ b.tiles[b.current].price }}</button
          ><button :disabled="inactive" @click="emit('command', 'wrong')">
            Ошибка · −{{ b.tiles[b.current].price }}
          </button></template
        >
        <button
          v-if="b.phase === 'read' || b.phase === 'open'"
          :disabled="inactive"
          @click="emit('command', 'skip_cell')"
        >
          Снять вопрос
        </button>
        <button
          v-if="b.phase === 'reveal'"
          :disabled="inactive"
          class="primary"
          @click="emit('command', 'back_board')"
        >
          Вернуться к полю
        </button>
      </div>
    </template>
  </div>
  <div v-if="h" class="stack">
    <div class="row">
      <div class="pot-total">Банк · {{ h.pot }}</div>
      <strong v-if="h.entry">Ваш запас · {{ h.wallets[h.entry] }}</strong>
    </div>
    <template v-if="h.phase === 'numbers'"
      ><p class="phase-note">
        Закрытые ответы · {{ h.submitted.length }} из {{ h.eligible.length }}
      </p>
      <NumericPad
        v-if="
          h.entry &&
          h.eligible.includes(h.entry) &&
          room.activity.canSubmit &&
          h.mine === null
        "
        v-model="digits"
        :disabled="inactive"
        @submit="emit('move', 'number', { number: Number(digits) })"
      />

      <button
        v-if="host"
        class="primary"
        :disabled="inactive || !h.submitted.length"
        @click="emit('command', 'open_trade')"
      >
        Закрыть ответы и собрать взносы
      </button>
      <small v-if="host && h.submitted.length < h.eligible.length"
        >В розыгрыш войдут участники, которые уже сдали число.</small
      ></template
    >
    <p v-if="h.mine !== null">Ваше число зафиксировано · {{ h.mine }}</p>
    <ol v-if="h.hints.length" class="list">
      <li v-for="(hint, i) in h.hints">
        <strong>Подсказка {{ i + 1 }}</strong> · {{ hint }}
      </li>
    </ol>
    <p v-if="h.phase === 'hint'" class="phase-note">
      Ожидаем следующую подсказку
    </p>
    <button
      v-if="host && h.phase === 'hint'"
      :disabled="inactive"
      class="primary"
      @click="emit('command', 'hint')"
    >
      Открыть подсказку и начать торги
    </button>
    <template v-if="h.phase === 'trade'">
      <p role="status" class="phase-note">
        Ходит {{ name(h.turn) }} · текущий вклад {{ h.price }}
      </p>
      <div v-if="myTurn" class="stack">
        <div class="row">
          <button
            class="primary"
            :disabled="inactive"
            @click="emit('move', due ? 'call' : 'check')"
          >
            {{ due ? "Уравнять · " + due : "Чек" }}</button
          ><button :disabled="inactive" @click="emit('move', 'fold')">
            Пас
          </button>
        </div>
        <form
          v-if="h.limit > h.price"
          class="row"
          @submit.prevent="emit('move', 'raise', { amount: raiseTo })"
        >
          <label
            >Повысить общий вклад до<input
              v-model.number="raiseTo"
              type="number"
              step="1"
              :min="h.price + 1"
              :max="h.limit"
              required /></label
          ><button :disabled="inactive">Повысить</button>
        </form>
      </div>
      <button v-if="host" :disabled="inactive" @click="emit('command', 'fold')">
        Принять пас за {{ name(h.turn) }}
      </button></template
    >
    <template v-if="h.phase === 'showdown'"
      ><p class="phase-note">Торги завершены</p>
      <button
        v-if="host"
        :disabled="inactive"
        class="primary"
        @click="emit('command', 'payout')"
      >
        Вскрыть числа и разыграть банк
      </button></template
    >
    <template v-if="h.phase === 'paid'"
      ><h3>
        {{
          Object.keys(h.payout).length
            ? "Банк разыгран"
            : "Остался один участник с фишками"
        }}
      </h3>
      <p v-if="Object.keys(h.payout).length">Эталон · {{ h.target }}</p>
      <div v-for="(chips, id) in h.payout" class="notice">
        {{ name(id) }} · выигрыш {{ chips }}
      </div></template
    >
    <ul class="list hand-stacks">
      <li v-for="(chips, id) in h.wallets">
        <strong>{{ name(id) }}</strong> · запас {{ chips }} · вклад
        {{ h.paidIn[id] ?? 0
        }}<span
          v-if="
            h.submitted.includes(id) &&
            h.phase !== 'numbers' &&
            !h.active.includes(id)
          "
        >
          · пас</span
        ><span v-if="id in h.guesses"> · ответ {{ h.guesses[id] }}</span>
      </li>
    </ul>
    <details v-if="h.log.length">
      <summary>История торгов</summary>
      <ol>
        <li v-for="l in h.log">
          Круг {{ l.hint }} · {{ name(l.entry) }} · {{ betNames[l.action] }} ·
          вклад {{ l.total }}
        </li>
      </ol>
    </details>
  </div>
</template>
<style scoped>
.field-scroll {
  overflow: auto;
}
.game-board td {
  min-width: 3rem;
}
.game-board {
  width: max-content;
  min-width: 100%;
  table-layout: auto;
}
.stack h2 {
  overflow-wrap: anywhere;
}
</style>
