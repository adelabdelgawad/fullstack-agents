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

export class Character extends PaperclipCharacter {
  constructor(options: Options) {
    super(walksIn(options.mapRenderer) ? options : { ...options, spawnTile: undefined });
  }
}
