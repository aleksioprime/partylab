import { ref } from "vue";
export interface Media {
  kind: "image" | "audio" | "video";
  url: string;
}
export interface Question {
  text: string;
  options: string[];
}
export interface Card {
  prompt: string;
  answer?: string;
  kind?: "manual" | "trial" | "quiz" | "private" | "board" | "stock";
  tiles?: Tile[];
  target?: number | null;
  hints?: string[];
  media?: Media | null;
  questions?: Question[];
  seconds?: number;
  unit?: string;
}
export interface Tile {
  topic: string;
  price: number;
  prompt: string;
  answer: string;
  mode?: "oral" | "text" | "choice";
  options?: string[];
  media?: Media | null;
}
export interface Board {
  mode: NonNullable<Tile["mode"]>;
  options: string[];
  canAnswer: boolean;
  submission: string;
  phase: "pick" | "read" | "open" | "judge" | "reveal" | "done";
  chooser: string;
  used: number[];
  current: number | null;
  missed: string[];
  responder: string | null;
  speaker?: string;
  verdict: string;
  entry: string | null;
  tiles: Pick<Tile, "topic" | "price">[];
  question: string;
  answer: string;
}
export interface Stock {
  phase: "numbers" | "hint" | "trade" | "showdown" | "paid";
  entry: string | null;
  eligible: string[];
  submitted: string[];
  mine: number | null;
  active: string[];
  paidIn: Record<string, number>;
  wallets: Record<string, number>;
  pot: number;
  price: number;
  limit: number;
  hints: string[];
  turn: string | null;
  log: { entry: string; action: string; total: number; hint: number }[];
  payout: Record<string, number>;
  guesses: Record<string, number>;
  target: number | null;
}
interface Sheet {
  entry: string;
  author: string;
  answers: string[];
  points: number | null;
}
export interface Measurement {
  entry: string;
  value: number;
  unit: string;
}
export interface Activity {
  kind: Card["kind"];
  media: Media | null;
  playback: { playing: boolean; position: number; at: number } | null;
  trialAwarded: boolean;
  personal: string;
  recipient: string;
  questions: Question[];
  seconds: number;
  unit: string;
  serverTime: number;
  deadline: number | null;
  remaining: number | null;
  closed: boolean;
  canSubmit: boolean;
  board: Board | null;
  stock: Stock | null;
  mySheet: Sheet | null;
  sheets: Sheet[];
  measurements: Measurement[];
}
export interface Game {
  id: number;
  version: number;
  title: string;
  category: string;
  description: string;
  rules: string;
  equipment: string;
  minimum: number;
  maximum: number;
  minutes: number;
  cards: Card[];
}
export interface Entry {
  id: string;
  name: string;
  score: number;
  rank: number;
}
export interface Room {
  settings?: {
    score_step: number;
    chips: number;
    ante: number;
    trial_order: "manual" | "higher" | "lower";
    trial_points: number;
  };
  serverInstance: string;
  advance?: number;
  tieCandidates: string[];
  superseded?: boolean;
  tournament?: string;
  fixture?: number;
  title: string;
  phase: "playing" | "paused" | "lobby" | "finished" | "cancelled";
  round: number;
  rounds: number;
  revision: number;
  rules: string;
  prompt: string;
  answer: string;
  isHost: boolean;
  activity: Activity;
  trials: (Measurement & { round: number })[];
  teams: string[];
  standings: Entry[];
  players: {
    id: string;
    name: string;
    team: string | null;
    captain?: boolean;
    connected?: boolean;
  }[];
  events: {
    id: string;
    round: number;
    entry: string;
    delta: number;
    reason: string;
    automatic?: boolean;
  }[];
}
export const [page = "", slug = ""] = location.pathname.slice(1).split("/");
export const error = ref("");
export const busy = ref(false);
export const hostKey = (code: string) => "partylab.host." + code;
export const randomKey = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
export async function api<T>(
  url: string,
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<T> {
  const response = await fetch("/api/" + url, {
    method: body === undefined ? "GET" : "POST",
    cache: "no-store",
    headers: { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    if (response.status === 401 && !url.startsWith("account/"))
      window.dispatchEvent(new Event("partylab:signout"));
    const detail = (await response.json()).detail;
    throw new Error(
      typeof detail === "string" ? detail : "Проверьте значения полей",
    );
  }
  return response.json();
}
export async function act(work: () => Promise<unknown>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await work();
  } catch (e) {
    error.value = e instanceof Error ? e.message : "Ошибка подключения";
  } finally {
    busy.value = false;
  }
}
