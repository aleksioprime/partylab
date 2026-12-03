import { ref } from "vue";
import { api } from "./shared";
export interface Profile {
  id: string;
  name: string;
  email: string;
  is_admin: boolean;
  avatar: boolean;
  revision: number;
  games: number[];
}
export const profile = ref<Profile | null>(null);
let pending: Promise<void> | undefined;
export function loadProfile() {
  return (pending ??= api<Profile | null>("account")
    .then((p) => {
      profile.value = p;
    })
    .catch((error) => {
      pending = undefined;
      throw error;
    }));
}
export function canHost(id: number) {
  return (
    !!profile.value &&
    (profile.value.is_admin || profile.value.games.includes(id))
  );
}
export const loginLink = () =>
  "/profile?next=" + encodeURIComponent(location.pathname);
export const avatarUrl = () =>
  "/api/account/avatar?v=" + profile.value?.revision;
