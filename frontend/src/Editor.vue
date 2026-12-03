<script setup lang="ts">
import { UsersRound } from "@lucide/vue";
import CardSettings from "./CardSettings.vue";
import { onMounted, ref } from "vue";
import { profile, loadProfile } from "./account";
import { api, act, busy, slug, type Game } from "./shared";
const game = ref<Game>();
const games = ref<Game[]>([]);
const ready = ref(false);
onMounted(() =>
  act(async () => {
    await loadProfile();
    if (profile.value?.is_admin) {
      if (slug) game.value = await api<Game>("games/" + slug + "?editing=true");
      else games.value = await api("games");
    }
    ready.value = true;
  }),
);
function save() {
  act(async () => {
    if (!game.value) return;
    await api(
      "games?id=" + game.value.id + "&version=" + game.value.version,
      game.value,
    );
    location.assign("/games/" + game.value.id);
  });
}
const labels = {
  title: "Название",
  category: "Категория",
  description: "Описание",
  rules: "Правила",
  equipment: "Инвентарь",
} as const;
const print = () => window.print();
</script>
<template>
  <header class="section-actions">
    <h1>Редактор каталога</h1>
    <a v-if="profile?.is_admin" class="btn no-print" href="/admin/users"
      ><UsersRound aria-hidden="true" />Управление пользователями</a
    >
  </header>
  <p class="notice" v-if="ready && !profile?.is_admin">
    Редактирование базы доступно администратору.
    <a v-if="!profile" class="btn" href="/profile?next=/editor">Войти</a>
  </p>
  <div class="grid" v-if="!slug && profile?.is_admin">
    <a class="card content" v-for="g in games" :href="'/editor/' + g.id"
      ><h2>{{ g.title }}</h2>
      <span>Редактировать базу</span></a
    >
  </div>
  <form class="panel stack no-print" v-if="game" @submit.prevent="save">
    <label v-for="(label, k) in labels"
      >{{ label
      }}<textarea
        v-if="k === 'rules' || k === 'description'"
        v-model.trim="game[k]"
        required
      ></textarea
      ><input v-else v-model.trim="game[k]" required
    /></label>
    <div class="row">
      <label
        >От игроков<input
          type="number"
          min="1"
          max="64"
          required
          v-model="game.minimum" /></label
      ><label
        >До игроков<input
          type="number"
          :min="game.minimum"
          max="64"
          required
          v-model="game.maximum" /></label
      ><label
        >Минут<input
          type="number"
          min="1"
          max="600"
          required
          v-model="game.minutes"
      /></label>
    </div>
    <h2>Банк карточек</h2>
    <fieldset v-for="(card, i) in game.cards" class="stack">
      <legend>Раунд {{ i + 1 }}</legend>
      <CardSettings v-model="game.cards[i]" />
      <label>Задание<input required v-model.trim="card.prompt" /></label
      ><label>Ответ для ведущего<input v-model="card.answer" /></label
      ><button
        type="button"
        class="field-action"
        v-if="game.cards.length > 1"
        @click="game.cards.splice(i, 1)"
      >
        Удалить карточку
      </button>
    </fieldset>
    <div class="row">
      <button
        type="button"
        @click="game.cards.push({ prompt: '', answer: '' })"
      >
        Добавить карточку</button
      ><button type="button" @click="print">Печать листа ведущего</button
      ><button class="primary" :disabled="busy">Опубликовать игру</button>
    </div>
  </form>
  <section class="answers" v-if="game">
    <h2>{{ game.title }} · Лист ведущего</h2>
    <p v-for="(c, i) in game.cards">
      {{ i + 1 }}. {{ c.prompt }} · {{ c.answer }}
    </p>
  </section>
</template>
<style scoped>
.answers {
  display: none;
}
@media print {
  .answers {
    display: block;
  }
  .panel,
  h1 {
    display: none;
  }
}
</style>
