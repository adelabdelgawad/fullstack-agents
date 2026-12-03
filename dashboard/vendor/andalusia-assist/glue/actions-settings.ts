import type { PromptDto, UserConnectorDto } from "../upstream/lib/types/api";
import { unavailable } from "./actions-chat";

export async function listPrompts(_search = ""): Promise<ReturnType<typeof unavailable> | { ok: true; items: PromptDto[]; total: number }> { return unavailable(); }
export async function setConnectorActive(_id: string, _active: boolean): Promise<ReturnType<typeof unavailable> | { ok: true; connector: UserConnectorDto }> { return unavailable(); }
export async function startConnect(_id: string): Promise<ReturnType<typeof unavailable> | { ok: true; authorizeUrl: string }> { return unavailable(); }
