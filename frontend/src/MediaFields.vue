<script setup lang="ts">
import { act, busy, type Media } from "./shared";

const media = defineModel<Media | null>();
async function upload(file?: File) {
  if (!file) return;
  await act(async () => {
    const response = await fetch("/api/media", {
      method: "POST",
      headers: { "Content-Type": file.type },
      body: file,
    });
    if (!response.ok)
      throw new Error((await response.json()).detail || "Не удалось загрузить файл");
    media.value = await response.json();
  });
}

function setKind(kind: Media["kind"] | "") {
  media.value = kind ? { kind, url: media.value?.url || "" } : null;
}
</script>

<template>
  <div class="stack">
    <label>Медиафайл до 32 МБ
      <input type="file" accept="image/png,image/jpeg,image/webp,audio/mpeg,audio/ogg,audio/wav,video/mp4,video/webm"
        :disabled="busy" @change="upload(($event.target as HTMLInputElement).files?.[0])" />
    </label>
    <label>Тип вложения
      <select :value="media?.kind || ''" @change="setKind(($event.target as HTMLSelectElement).value as Media['kind'] | '')">
        <option value="">Без вложения</option>
        <option value="image">Изображение</option>
        <option value="audio">Аудио</option>
        <option value="video">Видео</option>
      </select>
    </label>
    <label v-if="media">Ссылка на файл<input v-model.trim="media.url" required placeholder="https://…" /></label>
  </div>
</template>
