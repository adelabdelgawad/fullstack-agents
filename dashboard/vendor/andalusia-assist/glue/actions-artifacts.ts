import type { ArtifactDto, ArtifactAccessDto, GeneralAccess } from "../upstream/lib/types/api";
import { unavailable, type DeleteResult } from "./actions-chat";

export type ArtifactResult = ReturnType<typeof unavailable> | { ok: true; artifact: ArtifactDto };
export type AccessResult = ReturnType<typeof unavailable> | { ok: true; access: ArtifactAccessDto };
export type RemoveResult = DeleteResult;
export async function createArtifact(_messageId: string, _html: string): Promise<ArtifactResult> { return unavailable(); }
export async function getAccess(_id: string): Promise<AccessResult> { return unavailable(); }
export async function setGeneralAccess(_id: string, _value: GeneralAccess): Promise<AccessResult> { return unavailable(); }
export async function addPerson(_id: string, _username: string): Promise<AccessResult> { return unavailable(); }
export async function removePerson(_id: string, _username: string): Promise<RemoveResult> { return unavailable(); }
