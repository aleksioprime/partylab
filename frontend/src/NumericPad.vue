<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{ disabled?: boolean }>();
const model = defineModel<string>({ required: true });
const emit = defineEmits<{ submit: [] }>();
const limit = 1_000_000_000_000;

const error = computed(() => {
  const text = model.value;
  if (!text || text === "-") return "";
  if (!/^-?\d+$/.test(text)) return "Введите целое число.";
  if (Math.abs(Number(text)) > limit)
    return "Допустимый диапазон от −1 000 000 000 000 до 1 000 000 000 000.";
  return "";
});
const ready = computed(
  () => !props.disabled && /^-?\d+$/.test(model.value) && !error.value,
);

function toggleSign() {
  model.value = model.value.startsWith("-")
    ? model.value.slice(1)
    : "-" + model.value;
}
function digit(value: number) {
  model.value = model.value.replace(/^(-?)0$/, "$1") + value;
}
function submit() {
  if (ready.value) emit("submit");
}
</script>

<template>
  <div class="numeric-pad">
    <label>
      Ваше число
      <input
        v-model.trim="model"
        type="text"
        inputmode="none"
        enterkeyhint="done"
        autocomplete="off"
        spellcheck="false"
        placeholder="Введите число"
        :disabled="disabled"
        :aria-invalid="!!error"
        @keydown.enter.prevent="submit"
      />
    </label>
    <div class="numeric-keys" role="group" aria-label="Цифровая клавиатура">
      <button
        v-for="n in 9"
        :key="n"
        type="button"
        :disabled="disabled"
        @click="digit(n)"
      >
        {{ n }}
      </button>
      <button
        type="button"
        aria-label="Изменить знак"
        :disabled="disabled"
        @click="toggleSign"
      >
        ±
      </button>
      <button type="button" :disabled="disabled" @click="digit(0)">0</button>
      <button
        type="button"
        aria-label="Стереть последнюю цифру"
        :disabled="disabled || !model"
        @click="model = model.slice(0, -1)"
      >
        ⌫
      </button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <button class="primary" type="button" :disabled="!ready" @click="submit">
      Зафиксировать число
    </button>
  </div>
</template>

<style scoped>
.numeric-pad {
  display: grid;
  gap: 0.65rem;
  width: min(100%, 22rem);
}
.numeric-pad input {
  text-align: right;
  font-size: clamp(1.2rem, 3vw, 1.65rem);
  font-variant-numeric: tabular-nums;
}
.numeric-keys {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.45rem;
}
.numeric-keys button {
  min-height: 3rem;
  border-radius: 0.45rem;
  font-variant-numeric: tabular-nums;
  font-size: 1.2rem;
  font-weight: 600;
}
</style>
