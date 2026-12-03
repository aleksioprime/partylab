<script setup lang="ts">
import { onMounted, ref } from "vue";
import { act, api, busy, type Game } from "./shared";
import { loadProfile, profile } from "./account";
interface User {
  id: string;
  name: string;
  email: string;
  is_admin: boolean;
  blocked: boolean;
  revision: number;
  games: number[];
  password?: string;
}
const users = ref<User[]>([]),
  games = ref<Game[]>([]),
  notice = ref(""),
  ready = ref(false);
const blank = () => ({
  name: "",
  email: "",
  password: "",
  is_admin: false,
  games: [] as number[],
});
const draft = ref(blank());
async function load() {
  users.value = (await api<User[]>("admin/users")).map((u) => ({
    ...u,
    is_admin: !!u.is_admin,
    blocked: !!u.blocked,
  }));
}
onMounted(() =>
  act(async () => {
    await loadProfile();
    if (profile.value?.is_admin) {
      games.value = await api("games");
      await load();
    }
    ready.value = true;
  }),
);
function create() {
  act(async () => {
    await api("admin/users", draft.value);
    notice.value = "Создан пользователь · " + draft.value.name;
    draft.value = blank();
    await load();
  });
}
function save(u: User) {
  act(async () => {
    await api("admin/users/" + u.id, {
      ...u,
      password: u.password || undefined,
    });
    notice.value = "Сохранено · " + u.name;
    await load();
  });
}
</script>
<template>
  <header class="section-actions">
    <h1>Пользователи</h1>
    <a class="btn" href="/profile">Личный кабинет</a>
  </header>
  <p v-if="ready && !profile?.is_admin" class="notice">
    Управление пользователями доступно администратору.
  </p>
  <template v-if="profile?.is_admin"
    ><p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <details class="panel">
      <summary>Добавить пользователя</summary>
      <form class="stack" @submit.prevent="create">
        <label
          >ФИО<input v-model.trim="draft.name" required maxlength="64" /></label
        ><label
          >Почта<input
            type="email"
            v-model.trim="draft.email"
            required
            maxlength="254"
        /></label>
        <label
          >Начальный пароль<input
            type="password"
            v-model="draft.password"
            minlength="8"
            maxlength="256"
            autocomplete="new-password"
            required
        /></label>
        <label
          ><input
            type="checkbox"
            v-model="draft.is_admin"
          />Администратор</label
        >
        <fieldset v-if="!draft.is_admin" class="grant-list">
          <legend>Доступ к играм</legend>
          <label v-for="g in games" :key="g.id"
            ><input type="checkbox" :value="g.id" v-model="draft.games" />{{
              g.title
            }}</label
          >
        </fieldset>
        <button class="primary" :disabled="busy">Создать пользователя</button>
      </form>
    </details>
    <div class="section-actions">
      <h2>Учётные записи</h2>
      <button @click="act(load)" :disabled="busy">Обновить список</button>
    </div>
    <details v-for="u in users" :key="u.id" class="panel">
      <summary>{{ u.name }} · {{ u.email || "Почта не указана" }}</summary>
      <form class="stack" @submit.prevent="save(u)">
        <label>ФИО<input v-model.trim="u.name" required maxlength="64" /></label
        ><label
          >Почта<input
            type="email"
            required
            maxlength="254"
            v-model.trim="u.email"
        /></label>
        <div class="row">
          <label
            ><input v-model="u.is_admin" type="checkbox" />Администратор</label
          ><label
            ><input v-model="u.blocked" type="checkbox" />Доступ
            заблокирован</label
          >
        </div>
        <fieldset v-if="!u.is_admin" class="grant-list">
          <legend>Разрешено проводить</legend>
          <label v-for="g in games" :key="g.id"
            ><input type="checkbox" :value="g.id" v-model="u.games" />{{
              g.title
            }}</label
          >
        </fieldset>
        <label
          >Новый пароль<input
            v-model="u.password"
            type="password"
            minlength="8"
            maxlength="256"
            autocomplete="new-password"
            placeholder="Для замены пароля"
        /></label>
        <button :disabled="busy" class="primary">Сохранить изменения</button>
      </form>
    </details></template
  >
</template>
