<script setup lang="ts">
import { ref } from "vue";
import { ArrowRight, Dice5, ScanLine } from "@lucide/vue";
import { api, act, busy, error } from "./shared";
const email = ref(""),
  password = ref("");
function enter() {
  act(async () => {
    await api("account/login", {
      login: email.value,
      password: password.value,
    });
    localStorage.setItem("partylab.auth-change", String(Date.now()));
    const next = new URLSearchParams(location.search).get("next");
    if (
      location.pathname === "/profile" &&
      next &&
      /^\/(?:games\/\d+|editor(?:\/\d+)?|tournaments\/new)$/.test(next)
    )
      location.replace(next);
    else location.reload();
  });
}
</script>
<template>
  <main class="auth-screen">
    <section class="auth-window">
      <div class="auth-art" aria-hidden="true"></div>
      <div class="auth-body">
        <div class="brand">
          <span class="brand-mark"><Dice5 aria-hidden="true" /></span>PartyLab
        </div>
        <h1>Вход в игротеку</h1>
        <p v-if="error" class="notice" role="alert">{{ error }}</p>
        <form class="stack" @submit.prevent="enter">
          <label
            >Почта<input
              type="email"
              v-model.trim="email"
              autocomplete="username"
              maxlength="254"
              required
          /></label>
          <label
            >Пароль<input
              v-model="password"
              type="password"
              autocomplete="current-password"
              maxlength="256"
              required
          /></label>
          <button class="primary" :disabled="busy">
            Войти <ArrowRight aria-hidden="true" />
          </button>
        </form>
        <a href="/join" class="btn auth-toggle"
          ><ScanLine aria-hidden="true" />Войти в игру по коду</a
        >
      </div>
    </section>
  </main>
</template>
<style scoped>
.auth-screen {
  min-height: 100vh;
  min-height: 100svh;
  display: grid;
  place-items: center;
  padding: clamp(1rem, 4vw, 4rem);
  background: #eee9e5;
}
.auth-window {
  display: grid;
  grid-template-columns: 1.04fr 1fr;
  width: min(64rem, 100%);
  min-height: 31rem;
  overflow: hidden;
  border: 1px solid #d5cdd1;
  border-radius: 22px;
  background: var(--paper);
  box-shadow: 0 20px 70px #31243619;
}
.auth-art {
  background: #291b28 url("/art/tabletop.webp") 66% center / cover no-repeat;
}
.auth-body {
  padding: clamp(1.4rem, 4vw, 4.2rem);
  display: grid;
  align-content: center;
  gap: 1.1rem;
  min-width: 0;
}
.auth-body h1 {
  font-size: clamp(2rem, 4vw, 3rem);
}
.auth-body .brand {
  margin-bottom: 0.8rem;
}
.auth-body .primary {
  justify-content: space-between;
}
.auth-actions {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  flex-wrap: wrap;
}
.auth-toggle {
  justify-self: start;
  box-shadow: none;
}
@media (max-width: 42rem) {
  .auth-window {
    grid-template-columns: 1fr;
    min-height: 0;
    max-width: 28rem;
  }
  .auth-art {
    height: clamp(6rem, 18vh, 10rem);
    background-position: 70% 41%;
  }
  .auth-body {
    padding: 1.45rem;
  }
  .auth-body .brand {
    margin: 0;
  }
}
@media (prefers-reduced-motion: no-preference) {
  .auth-window {
    animation: round-appear 0.24s ease-out;
  }
}
</style>
