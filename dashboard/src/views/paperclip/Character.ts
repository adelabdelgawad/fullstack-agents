// Dashboard layer over Paperclip's Character override. Upstream OfficeFloor spawns every character at the door and
// fades a removed one out where it stands; it also rebuilds the whole floor when a department needs another pod or
// after switching views. Here an agent walks in from the door the first time this page sees it (rebuilt floors seat
// everyone already known at once), and a removed agent walks back out of the door before it fades.
import { Character as PaperclipCharacter } from "../../../vendor/paperclip-office/src/overrides/Character";

export { paintCup } from "../../../vendor/paperclip-office/src/overrides/Character";

type Options = ConstructorParameters<typeof PaperclipCharacter>[0];

/** Fade time upstream gives hide() before its own destroy timer (OfficeFloor removeCharacter: 700 ms). */
const FADE_MS = 700;
/** A walk out that has not reached the door by then fades where it is. */
const WALK_OUT_LIMIT_MS = 15000;

const known = new Set<string>();

/** True the first time this page puts `agentId` on a floor: that character walks in from the door. */
export function walksIn(agentId: string): boolean {
  if (known.has(agentId)) return false;
  known.add(agentId);
  return true;
}

/** Window event a right-click on a character dispatches; the Office opens that agent's menu at the pointer. */
export const AGENT_MENU_EVENT = "office:agent-menu";
export type AgentMenuDetail = { agentId: string; x: number; y: number };

export class Character extends PaperclipCharacter {
  private readonly door: Options["spawnTile"];
  private gone = false;
  /** Set while walking out: upstream's destroy timer waits for the walk and the fade. */
  private leaving: { done: boolean; limit: ReturnType<typeof setTimeout> } | null = null;

  constructor(options: Options) {
    super(walksIn(options.agentId) ? options : { ...options, spawnTile: undefined });
    this.door = options.spawnTile;
    // Upstream's tap handler (added later, in show()) opens the full-screen agent window, and Pixi emits pointertap
    // for the right button too, right after rightclick; registered first, this keeps a right-click from reaching it.
    this.sprite.container.on("pointertap", (event) => {
      if (event.button === 2) event.stopImmediatePropagation();
    });
    // A right-click opens the session's menu instead.
    this.sprite.container.on("rightclick", (event) => {
      event.stopPropagation();
      const detail: AgentMenuDetail = { agentId: this.agentId, x: event.clientX, y: event.clientY };
      window.dispatchEvent(new CustomEvent(AGENT_MENU_EVENT, { detail }));
    });
  }

  /** Upstream calls hide(0) only when the agent leaves the floor: walk to the door first, then fade. */
  override hide(delay = 0): void {
    if (delay > 0 || !this.door || this.leaving) return super.hide(delay);
    known.delete(this.agentId);
    const leave = () => {
      if (!this.leaving || this.leaving.done) return;
      clearTimeout(this.leaving.limit);
      this.leaving.done = true;
      if (this.gone) return;
      super.hide(0);
      setTimeout(() => this.finish(), FADE_MS);
    };
    this.leaving = { done: false, limit: setTimeout(leave, WALK_OUT_LIMIT_MS) };
    this.tickWhileLeaving();
    this.sprite.container.eventMode = "none";
    this.hideThought();
    this.walkToAndThen(this.door, leave);
    if (this.getAnimation() !== "walk") leave();
  }

  /** The floor ticks only the agents it still lists, so a leaving one drives its own frames until it is gone. */
  private tickWhileLeaving(): void {
    let last = performance.now();
    const frame = (now: number) => {
      if (this.gone) return;
      try {
        this.update(Math.min(0.1, (now - last) / 1000));
      } catch {
        return this.finish(); // the floor was torn down under it
      }
      last = now;
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }

  /** Upstream destroys 700 ms after hide(); a walk out still under way finishes itself after its fade instead. */
  override destroy(): void {
    if (this.leaving && !this.leaving.done) return;
    this.finish();
  }

  private finish(): void {
    if (this.gone) return;
    this.gone = true;
    try {
      super.destroy();
    } catch {
      // The floor was torn down while this agent walked out; its sprites went with it.
    }
  }
}
