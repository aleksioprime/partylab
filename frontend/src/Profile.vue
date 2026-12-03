<script setup lang="ts">
import { ref, onMounted } from "vue";
import {
  CircleUserRound,
  LogOut,
  UsersRound,
  Shield,
  Gamepad2,
} from "@lucide/vue";
import { api, act, busy, type Game } from "./shared";
import {
  profile,
  loadProfile,
  avatarUrl,
  canHost,
  type Profile,
} from "./account";
const fullName = ref(""),
  email = ref(""),
  current = ref(""),
  replacement = ref(""),
  confirmation = ref(""),
  notice = ref(""),
  games = ref<Game[]>([]);
function apply(p: Profile) {
  profile.value = p;
  fullName.value = p.name;
  email.value = p.email;
  current.value = "";
  replacement.value = "";
  confirmation.value = "";
}
onMounted(() =>
  act(async () => {
    await loadProfile();
    games.value = await api("games");
    if (profile.value) apply(profile.value);
  }),
);
function logout() {
  act(async () => {
    await api("account/logout", {});
    localStorage.setItem("partylab.auth-change", String(Date.now()));
    location.assign("/profile");
  });
}
function details() {
  act(async () => {
    apply(
      await api("account/profile", {
        name: fullName.value,
        email: email.value,
        revision: profile.value?.revision,
        current_password: current.value,
      }),
    );
    notice.value = "Данные профиля сохранены";
  });
}
function changePassword() {
  act(async () => {
    if (replacement.value !== confirmation.value)
      throw new Error("Пароли не совпадают");
    apply(
      await api("account/password", {
        current_password: current.value,
        password: replacement.value,
      }),
    );
    notice.value = "Пароль изменён";
  });
}
function photo(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  act(async () => {
    try {
      if (file.size > 4194304) throw new Error("Выберите изображение до 4 МБ");
      const response = await fetch("/api/account/avatar", {
        method: "POST",
        body: file,
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail);
      profile.value = data;
      notice.value = "Аватар обновлён";
    } finally {
      input.value = "";
    }
  });
}
</script>
<template>
  <header class="section-actions">
    <h1>Личный кабинет</h1>
    <button v-if="profile" @click="logout">
      <LogOut aria-hidden="true" />Выйти
    </button>
  </header>
  <template v-if="profile">
    <p v-if="notice" role="status" class="notice">{{ notice }}</p>
    <div class="grid profile-grid">
      <section class="panel stack">
        <div class="profile-heading">
          <img
            v-if="profile.avatar"
            :src="avatarUrl()"
            class="avatar"
            alt="Ваш аватар"
          /><CircleUserRound v-else class="avatar" aria-hidden="true" />
          <div>
            <h2>{{ profile.name }}</h2>
            <p class="muted">
              {{ profile.is_admin ? "Администратор" : "Пользователь" }}
            </p>
          </div>
        </div>
        <label
          >Изменить аватар<input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            :disabled="busy"
            @change="photo"
        /></label>
        <form class="stack" @submit.prevent="details">
          <label
            >ФИО<input
              v-model.trim="fullName"
              required
              maxlength="64"
              autocomplete="name" /></label
          ><label
            >Почта<input
              v-model.trim="email"
              required
              type="email"
              maxlength="254"
              autocomplete="email" /></label
          ><label v-if="email !== profile.email"
            >Текущий пароль для смены почты<input
              type="password"
              v-model="current"
              required
              autocomplete="current-password" /></label
          ><button class="primary" :disabled="busy">Сохранить профиль</button>
        </form>
        <details>
          <summary>Изменить пароль</summary>
          <form class="stack" @submit.prevent="changePassword">
            <label
              >Текущий пароль<input
                v-model="current"
                autocomplete="current-password"
                type="password"
                required /></label
            ><label
              >Новый пароль<input
                v-model="replacement"
                type="password"
                minlength="8"
                maxlength="256"
                required
                autocomplete="new-password" /></label
            ><label
              >Повторите пароль<input
                v-model="confirmation"
                type="password"
                minlength="8"
                maxlength="256"
                autocomplete="new-password"
                required /></label
            ><button :disabled="busy">Сохранить пароль</button>
          </form>
        </details>
      </section>
      <section class="panel stack">
        <h2>Доступ к играм</h2>
        <p v-if="!games.some((g) => canHost(g.id))" class="muted">
          Администратор может открыть вам игры для проведения.
        </p>
        <div class="row">
          <a
            class="btn"
            v-for="game in games.filter((g) => canHost(g.id))"
            :key="game.id"
            :href="'/games/' + game.id"
            ><Gamepad2 aria-hidden="true" />{{ game.title }}</a
          >
        </div>
        <a v-if="profile.is_admin" class="btn" href="/admin/users"
          ><UsersRound aria-hidden="true" />Управление пользователями</a
        ><a v-if="profile.is_admin" class="btn" href="/editor"
          ><Shield aria-hidden="true" />Редактор каталога</a
        >
      </section>
    </div></template
  >
</template>
