<script setup lang="ts">
import { type Card, type Tile } from "./shared";
import MediaFields from "./MediaFields.vue";
const card = defineModel<Card>({ required: true });
function choose(kind: Card["kind"]) {
  card.value.kind = kind;
  if (kind === "board" && !card.value.tiles?.length)
    card.value.tiles = [{ topic: "", price: 100, prompt: "", answer: "" }];
  if (kind === "stock" && !card.value.hints?.length) card.value.hints = [""];

  if (kind === "trial") {
    card.value.seconds ||= 60;
    card.value.unit ||= "раз";
  } else if (kind !== "quiz") card.value.seconds = 0;
  if (kind === "quiz") card.value.seconds ??= 0;
  if (kind === "quiz" && !card.value.questions?.length)
    card.value.questions = [{ text: "", options: [] }];
}
</script>
<template>
  <div class="stack">
    <label
      >Тип раунда<select
        :value="card.kind || 'manual'"
        @change="
          choose(($event.target as HTMLSelectElement).value as Card['kind'])
        "
      >
        <option value="manual">Очное задание</option>
        <option value="trial">Испытание на время</option>
        <option value="quiz">Квиз с бланком</option>
        <option value="board">Поле с кнопкой</option>
        <option value="stock">Торги фишками</option>
        <option value="private">Личная карточка</option>
      </select></label
    >
    <template v-if="card.kind === 'board'"
      ><fieldset v-for="(tile, i) in card.tiles" class="stack">
        <legend>Ячейка {{ i + 1 }}</legend>
        <label
          >Тема<input
            v-model.trim="tile.topic"
            maxlength="64"
            required /></label
        ><label
          >Цена<input
            type="number"
            v-model.number="tile.price"
            min="1"
            max="10000"
            required /></label
        ><label
          >Вопрос<input
            v-model.trim="tile.prompt"
            maxlength="600"
            required /></label
        ><label
          >Эталон ответа<input
            v-model.trim="tile.answer"
            maxlength="300"
            required /></label
        >
        <label>Как отвечают<select :value="tile.mode ?? 'oral'"
          @change="tile.mode = ($event.target as HTMLSelectElement).value as Tile['mode']">
          <option value="oral">Устно</option>
          <option value="text">Текстом с телефона</option>
          <option value="choice">Выбирают вариант на телефоне</option>
        </select></label>
        <label v-if="tile.mode === 'choice'">Варианты ответа, каждый с новой строки
          <textarea :value="tile.options?.join('\n')" required
            @input="tile.options = ($event.target as HTMLTextAreaElement).value.split('\n')" />
        </label>
        <details>
          <summary>{{ tile.media ? 'Вложение ячейки добавлено' : 'Добавить вложение к ячейке' }}</summary>
          <MediaFields v-model="tile.media" />
        </details>
        <button
          v-if="card.tiles!.length > 1"
          type="button"
          class="field-action"
          @click="card.tiles!.splice(i, 1)"
        >
          Удалить ячейку
        </button>
      </fieldset>
      <button
        v-if="card.tiles!.length < 60"
        type="button"
        @click="
          card.tiles!.push({ topic: '', price: 100, prompt: '', answer: '' })
        "
      >
        Добавить ячейку
      </button></template
    >
    <template v-if="card.kind === 'stock'"
      ><label
        >Числовой эталон<input
          type="number"
          step="1"
          min="-1000000000000"
          max="1000000000000"
          v-model.number="card.target"
          required
      /></label>
      <div v-for="(_, i) in card.hints" class="stack">
        <label
          >Подсказка {{ i + 1
          }}<input
            v-model.trim="card.hints![i]"
            required
            maxlength="300" /></label
        ><button
          type="button"
          class="field-action"
          v-if="card.hints!.length > 1"
          @click="card.hints!.splice(i, 1)"
        >
          Удалить подсказку
        </button>
      </div>
      <button
        type="button"
        v-if="card.hints!.length < 8"
        @click="card.hints!.push('')"
      >
        Добавить подсказку
      </button></template
    >
    <p v-if="card.kind === 'private'">
      Поле «Ответ для ведущего» содержит личное задание. Его также увидит
      выбранный по очереди игрок.
    </p>
    <label v-if="card.kind === 'trial' || card.kind === 'quiz'"
      >Лимит, сек. {{ card.kind === "quiz" ? "(0 — без ограничения)" : ""
      }}<input
        type="number"
        v-model="card.seconds"
        :min="card.kind === 'trial' ? 1 : 0"
        max="3600"
        step="1"
        required
    /></label>
    <label v-if="card.kind === 'trial'"
      >Единица замера<input v-model.trim="card.unit" required maxlength="24"
    /></label>
    <template v-if="card.kind === 'quiz'">
      <fieldset v-for="(q, j) in card.questions" class="stack">
        <legend>Вопрос {{ j + 1 }}</legend>
        <label
          >Текст вопроса<input v-model.trim="q.text" required maxlength="400"
        /></label>
        <label
          >Способ ответа<select
            :value="q.options.length ? 'choice' : 'text'"
            @change="
              q.options =
                ($event.target as HTMLSelectElement).value === 'choice'
                  ? ['', '']
                  : []
            "
          >
            <option value="text">Свободный ответ</option>
            <option value="choice">Один из вариантов</option>
          </select></label
        >
        <div v-if="q.options.length" class="stack">
          <label v-for="(_, k) in q.options"
            >Вариант {{ k + 1
            }}<input v-model.trim="q.options[k]" required maxlength="180"
          /></label>
          <div class="row">
            <button
              type="button"
              v-if="q.options.length < 12"
              @click="q.options.push('')"
            >
              Добавить вариант</button
            ><button
              type="button"
              v-if="q.options.length > 2"
              @click="q.options.pop()"
            >
              Убрать последний вариант
            </button>
          </div>
        </div>
        <button
          type="button"
          class="field-action"
          v-if="card.questions!.length > 1"
          @click="card.questions!.splice(j, 1)"
        >
          Удалить вопрос
        </button>
      </fieldset>
      <button
        type="button"
        v-if="card.questions!.length < 20"
        @click="card.questions!.push({ text: '', options: [] })"
      >
        Добавить вопрос в бланк
      </button>
    </template>
    <MediaFields v-model="card.media" />
  </div>
</template>
