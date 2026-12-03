<script setup lang="ts">
import { ref, onMounted } from "vue";
import { ArrowRight, Dice5, ChevronLeft } from "@lucide/vue";
import { slug, api, randomKey } from "./shared";
interface Entry {
  title: string;
  teams: string[];
  tournament: boolean;
  seats: { name: string; team: string | null }[];
  available: boolean;
  closed: boolean;
  returning: boolean;
}
const code = ref(slug),
  name = ref(""),
  team = ref(""),
  entry = ref<Entry>(),
  busy = ref(false),
  message = ref("");
const storageKey = "partylab.join." + slug;
onMounted(async () => {
  if (!slug) return;
  busy.value = true;
  try {
    entry.value = await api<Entry>("rooms/" + slug + "/entry", undefined, {
      "X-Player": localStorage.getItem(storageKey) || "",
    });
  } catch (e) {
    message.value =
      e instanceof Error ? e.message : "Не удалось открыть комнату";
  } finally {
    busy.value = false;
  }
});
function digits(event: Event) {
  const input = event.target as HTMLInputElement;
  code.value = input.value.replace(/[^0-9]/g, "").slice(0, 6);
  input.value = code.value;
}
async function enter() {
  if (!slug) {
    if (code.value.length === 6) location.assign("/join/" + code.value);
    return;
  }
  if (!entry.value || busy.value) return;
  if (entry.value.returning) {
    location.replace("/play/" + slug);
    return;
  }
  busy.value = true;
  message.value = "";
  try {
    const key = localStorage.getItem(storageKey) || randomKey();
    localStorage.setItem(storageKey, key);
    const data = await api<{ player: string }>("rooms/" + slug + "/join", {
      name: name.value,
      team: team.value || null,
      key,
    });
    localStorage.setItem("partylab.player." + slug, data.player);
    location.replace("/play/" + slug);
  } catch (e) {
    message.value = e instanceof Error ? e.message : "Не удалось войти";
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <main class="join-screen">
    <section class="join-card">
      <div class="join-cover">
        <div class="brand">
          <span class="brand-mark"><Dice5 aria-hidden="true" /></span>PartyLab
        </div>
      </div>
      <div class="join-content">
        <h1>{{ entry?.title || "Вход в игру" }}</h1>
        <p v-if="slug" class="room-number">
          Комната <strong>{{ slug }}</strong>
        </p>
        <p v-if="message" class="notice" role="alert">{{ message }}</p>
        <form v-if="!slug" class="stack" @submit.prevent="enter">
          <label for="entry-code">Код игры с экрана</label
          ><input
            id="entry-code"
            class="entry-code"
            :value="code"
            @input="digits"
            placeholder="000000"
            inputmode="numeric"
            pattern="[0-9]{6}"
            autocomplete="off"
            required
            autofocus
          />
          <button class="primary" :disabled="code.length !== 6">
            Продолжить <ArrowRight aria-hidden="true" />
          </button>
        </form>
        <form
          v-else-if="entry && (entry.available || entry.returning)"
          class="stack"
          @submit.prevent="enter"
        >
          <template v-if="!entry.returning"
            ><label v-if="entry.tournament"
              >Ваше место в составе<select v-model="name" required>
                <option disabled value="">Выберите имя</option>
                <option v-for="p in entry.seats" :value="p.name">
                  {{ p.name }} {{ p.team }}
                </option>
              </select></label
            >
            <label v-else
              >Ваше имя<input
                v-model.trim="name"
                maxlength="48"
                autocomplete="nickname"
                required
            /></label>
            <label v-if="!entry.tournament && entry.teams.length"
              >Команда<select v-model="team">
                <option value="">Распределить автоматически</option>
                <option v-for="t in entry.teams">{{ t }}</option>
              </select></label
            ></template
          >
          <button class="primary" :disabled="busy">
            {{ entry.returning ? "Вернуться в игру" : "Войти в игру" }}
            <ArrowRight aria-hidden="true" />
          </button>
        </form>
        <p v-else-if="entry" class="notice">
          {{ entry.closed ? "Комната закрыта ведущим." : "Приём игроков в эту комнату завершён." }}
        </p>
        <p v-else-if="busy" role="status">Подключение к комнате…</p>
        <a class="btn back" :href="slug ? '/join' : '/'"
          ><ChevronLeft aria-hidden="true" />{{
            slug ? "Изменить код" : "В игротеку"
          }}</a
        >
      </div>
    </section>
  </main>
</template>
<style scoped>
.join-screen {
  min-height: 100vh;
  min-height: 100svh;
  display: grid;
  place-items: center;
  padding: 1rem;
  background:
    radial-gradient(ellipse at 30% 10%, #52354d, transparent 58%), #251c2a;
}
.join-card {
  overflow: hidden;
  width: min(100%, 27rem);
  border-radius: 20px;
  background: var(--paper);
  box-shadow: 0 18px 70px #100a174a;
}
.join-cover {
  position: relative;
  display: flex;
  align-items: flex-start;
  height: clamp(7rem, 19vh, 10.5rem);
  padding: 1.2rem;
  background:
    linear-gradient(90deg, #251925bd, transparent 72%),
    url("/art/tabletop.webp") 60% 48% / cover;
}
.join-cover .brand {
  color: #fff8f1;
}
.join-cover .brand-mark {
  background: #ffad71;
  color: #322136;
}
.join-content {
  padding: clamp(1.35rem, 5vw, 2.15rem);
  display: grid;
  gap: 1.1rem;
}
.join-content h1 {
  font-size: clamp(2rem, 7vw, 2.65rem);
}
.room-number {
  display: flex;
  gap: 0.45rem;
  align-items: center;
  color: var(--dim);
}
.room-number strong {
  color: var(--green);
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.13em;
}
.join-content input.entry-code {
  font-family: "Rubik Variable", sans-serif;
  font-size: clamp(2.1rem, 9vw, 2.8rem);
  font-weight: 620;
  letter-spacing: 0.17em;
  text-align: center;
  padding: 0.3em 0 0.3em 0.17em;
}
.entry-code::placeholder {
  color: #b4a9b5;
}
.join-content .primary {
  justify-content: space-between;
}
.back {
  justify-self: start;
}
@media (prefers-reduced-motion: no-preference) {
  .join-card {
    animation: round-appear 0.22s ease-out;
  }
}
</style>
