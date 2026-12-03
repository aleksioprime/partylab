<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import {
  CircleUserRound,
  Dice5,
  LayoutGrid,
  Layers,
  Trophy,
} from "@lucide/vue";
import { page, slug, error, api } from "./shared";
import Tournaments from "./Tournaments.vue";
import MyGames from "./MyGames.vue";
import Catalog from "./Catalog.vue";
import RoomView from "./Room.vue";
import JoinGame from "./JoinGame.vue";
import SignIn from "./SignIn.vue";
import ProfileView from "./Profile.vue";
import { profile, loadProfile, avatarUrl } from "./account";
import Users from "./Users.vue";
import Editor from "./Editor.vue";
const guestRoom = page === "play" && /^[0-9]{6}$/.test(slug);
const sessionReady = ref(false);
let timer = 0,
  checkSequence = 0;
function signedOut() {
  checkSequence++;
  profile.value = null;
  error.value = "";
}
async function recheck() {
  if (!profile.value || document.hidden) return;
  const n = ++checkSequence;
  try {
    const current = await api<typeof profile.value | null>("account");
    if (n === checkSequence) {
      if (current && profile.value && current.id !== profile.value.id) {
        location.reload();
        return;
      }
      profile.value = current;
    }
  } catch {
    /* Keep the current room visible during a network interruption. */
  }
}
function accountChanged(e: StorageEvent) {
  if (e.key === "partylab.auth-change") location.reload();
}
onMounted(async () => {
  window.addEventListener("storage", accountChanged);
  window.addEventListener("partylab:signout", signedOut);
  window.addEventListener("pageshow", recheck);
  document.addEventListener("visibilitychange", recheck);
  timer = window.setInterval(recheck, 30000);
  try {
    await loadProfile();
  } catch {
    error.value = "Не удалось подключиться к серверу. Обновите страницу.";
  } finally {
    sessionReady.value = true;
  }
});
onUnmounted(() => {
  clearInterval(timer);
  window.removeEventListener("storage", accountChanged);
  window.removeEventListener("partylab:signout", signedOut);
  window.removeEventListener("pageshow", recheck);
  document.removeEventListener("visibilitychange", recheck);
});
const localPlayer = localStorage.getItem("partylab.join." + slug);
const inRoom = ["host", "display", "play", "results"].includes(page) && !!slug;
</script>
<template>
  <JoinGame
    v-if="sessionReady && (page === 'join' || (guestRoom && !localPlayer))"
  />
  <SignIn v-else-if="sessionReady && !profile && !guestRoom" />
  <div v-else-if="sessionReady" class="shell">
    <header class="topbar no-print" v-if="profile && page !== 'display'">
      <a class="brand" href="/"
        ><span class="brand-mark"><Dice5 aria-hidden="true" /></span>PartyLab</a
      >
      <nav class="nav" aria-label="Главное меню">
        <a href="/" :class="{ active: !page || page === 'games' }"
          ><LayoutGrid aria-hidden="true" />Каталог</a
        >
        <a
          href="/my-games"
          :class="{ active: page === 'my-games' || page === 'history' }"
          ><Layers aria-hidden="true" />Мои игры</a
        >
        <a href="/tournaments" :class="{ active: page === 'tournaments' }"
          ><Trophy aria-hidden="true" />Мои турниры</a
        >
      </nav>
      <a
        class="account-link"
        href="/profile"
        aria-label="Личный кабинет"
        title="Личный кабинет"
        ><img
          v-if="profile?.avatar"
          :src="avatarUrl()"
          alt=""
        /><CircleUserRound v-else aria-hidden="true" /><span
          >Личный кабинет</span
        ></a
      >
    </header>
    <main :class="page === 'display' ? 'board stack' : 'page'">
      <p v-if="error" class="notice" role="alert">{{ error }}</p>
      <RoomView v-if="inRoom" />
      <Tournaments v-else-if="page === 'tournaments'" />
      <MyGames v-else-if="page === 'my-games' || page === 'history'" />
      <ProfileView v-else-if="page === 'profile'" />
      <Users v-else-if="page === 'admin' && slug === 'users'" />
      <Editor v-else-if="page === 'editor'" />
      <Catalog v-else-if="['', 'games', 'print'].includes(page)" />
      <div v-else class="panel stack">
        <h1>Страница не найдена</h1>
        <div>
          <a class="btn" href="/"><LayoutGrid aria-hidden="true" />В каталог</a>
        </div>
      </div>
    </main>
  </div>
</template>
