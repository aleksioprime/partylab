<script setup lang="ts">
import { ref, watch } from "vue";
import { busy, page, type Activity } from "./shared";

const props = defineProps<{ activity: Activity; host: boolean; playing: boolean }>();
const emit = defineEmits<{ command: [action: string] }>();
const player = ref<HTMLMediaElement>();
const blocked = ref(false);
const display = page === "display";
let generation = 0;

async function sync() {
  const update = ++generation;
  const media = player.value;
  const playback = props.activity.playback;
  blocked.value = false;
  if (!display || !media || !Number.isFinite(media.duration)) return;
  if (!playback) {
    media.pause();
    return;
  }
  const elapsed = playback.playing ? Math.max(0, props.activity.serverTime - playback.at) : 0;
  const position = Math.min(media.duration, playback.position + elapsed);
  if (Math.abs(media.currentTime - position) > 0.25 || position === 0)
    media.currentTime = position;
  if (!playback.playing || position >= media.duration) {
    media.pause();
    return;
  }
  try {
    await media.play();
  } catch {
    if (update === generation) blocked.value = true;
  }
}
watch(() => props.activity.playback?.at, sync, { flush: "post" });
watch(() => props.activity.media?.url, () => { blocked.value = false; generation++; });
</script>

<template>
  <div v-if="activity.media" class="stack media-frame">
    <img v-if="activity.media.kind === 'image'" :src="activity.media.url" alt="Изображение к заданию" />
    <template v-else>
      <audio v-if="activity.media.kind === 'audio'" :key="activity.media.url" ref="player"
        :src="activity.media.url" controls preload="metadata" @loadedmetadata="sync" />
      <video v-else :key="activity.media.url" ref="player"
        :src="activity.media.url" controls playsinline preload="metadata" @loadedmetadata="sync" />
      <button v-if="blocked" type="button" class="primary" @click="sync">Разрешить воспроизведение на ТВ</button>
      <div v-if="host && activity.kind !== 'private'" class="row">
        <button type="button" :disabled="busy || !playing"
          @click="emit('command', activity.playback?.playing ? 'media_pause' : 'media_play')">
          {{ activity.playback?.playing ? "Пауза на ТВ" : "Воспроизвести на ТВ" }}
        </button>
        <button type="button" :disabled="busy || !playing" @click="emit('command', 'media_restart')">С начала на ТВ</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.media-frame {
  overflow: hidden;
  border-radius: 0.8rem;
}
.media-frame img,
.media-frame video {
  display: block;
  width: 100%;
  max-height: 48vh;
  object-fit: contain;
}
.media-frame audio { width: 100%; }
</style>
