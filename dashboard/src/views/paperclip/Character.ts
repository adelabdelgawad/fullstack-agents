// Dashboard layer over Paperclip's Character override. Upstream OfficeFloor spawns every character at the door
// and rebuilds the whole floor whenever its layout key changes (a department's agent count, the aspect, a remount
// after switching views). Only the first floor of a page load walks in; later floors seat everyone at once.
import { Character as PaperclipCharacter } from "../../../vendor/paperclip-office/src/overrides/Character";

export { paintCup } from "../../../vendor/paperclip-office/src/overrides/Character";

type Options = ConstructorParameters<typeof PaperclipCharacter>[0];

let firstFloor: WeakRef<Options["mapRenderer"]> | undefined;

/** True for the map renderer of the page's first floor: its characters keep the walk in from the door. */
export function walksIn(mapRenderer: Options["mapRenderer"]): boolean {
  firstFloor ??= new WeakRef(mapRenderer);
  return firstFloor.deref() === mapRenderer;
}

/** Window event a right-click on a character dispatches; the Office opens that agent's menu at the pointer. */
export const AGENT_MENU_EVENT = "office:agent-menu";
export type AgentMenuDetail = { agentId: string; x: number; y: number };

export class Character extends PaperclipCharacter {
  constructor(options: Options) {
    super(walksIn(options.mapRenderer) ? options : { ...options, spawnTile: undefined });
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
}
