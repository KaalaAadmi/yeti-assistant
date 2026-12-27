// Approving with this iPhone's key: ask core for a challenge, sign it with the Secure Enclave after
// Face ID, send the proof. Reject is signed too. Nothing here knows about screens.
import { SETTLED, tookEffect } from "@yeti/api-client";
import DeviceKey from "../modules/device-key";
import { DEVICE_ID, KEY_LABEL } from "./session";
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";
import type { createApi } from "@yeti/api-client";

type Api = ReturnType<typeof createApi>;
export type Decision = "approve" | "reject";
export type Kind = "approval" | "link";

export class NotRegistered extends Error {}

/** Why a signature failed, as a code the screens turn into words. */
export function failureCode(error: unknown): "NeedsRealDevice" | "KeyGone" | "Cancelled" | "Other" {
  const code = (error as { code?: string })?.code;
  return code === "NeedsRealDevice" || code === "KeyGone" || code === "Cancelled" ? code : "Other";
}

export const platform = (): "ios" | "android" => (Platform.OS === "android" ? "android" : "ios");

/** Makes a hardware key and registers its public half. Throws NeedsRealDevice in the Simulator.
 *  `fresh` signs in again when core wants a newer sign-in. */
export async function registerThisPhone(api: Api, fresh: <T extends { response: Response }>(call: () => Promise<T>) => Promise<T>) {
  const publicKey = await DeviceKey.createKey(KEY_LABEL);
  const { data } = await fresh(() => api.POST("/v1/devices/approval-key", { body: { platform: platform(), public_key: publicKey } }));
  if (!data) {
    await DeviceKey.deleteKey(KEY_LABEL).catch(() => {}); // the next createKey deletes it, or fails
    throw new Error("register failed");
  }
  await SecureStore.setItemAsync(DEVICE_ID, data.id);
  return data;
}

export const isRegistered = async () => !!(await SecureStore.getItemAsync(DEVICE_ID));
export const thisDeviceId = () => SecureStore.getItemAsync(DEVICE_ID);

/** Returns the finished approval's result text. Throws on any failure. */
/** Core answered, but the approval was already over: nothing was done. */
export class Settled extends Error {
  constructor() {
    super(SETTLED);
  }
}

export async function decide(api: Api, kind: Kind, id: string, decision: Decision): Promise<string> {
  const deviceId = await SecureStore.getItemAsync(DEVICE_ID);
  if (!deviceId) throw new NotRegistered();
  const challenge =
    kind === "approval"
      ? await api.GET("/v1/approvals/{approval_id}/device-challenge", { params: { path: { approval_id: id }, query: { decision, device_id: deviceId } } })
      : await api.GET("/v1/discord/link-requests/{request_id}/device-challenge", { params: { path: { request_id: id }, query: { decision, device_id: deviceId } } });
  if (!challenge.data) throw new Error("challenge failed");
  const { nonce, message } = challenge.data;
  const signature = await DeviceKey.sign(KEY_LABEL, message);
  const proof = { kind: "device_key", device_id: deviceId, nonce, signature };
  if (kind === "approval") {
    const res = await api.POST("/v1/approvals/{approval_id}/decision", { params: { path: { approval_id: id } }, body: { decision, proof } });
    if (!res.data) throw new Error("decision failed");
    if (!tookEffect(res.data.approval, decision)) throw new Settled();
    return res.data.approval.result ?? "";
  }
  const res = await api.POST("/v1/discord/link-requests/{request_id}/decision", { params: { path: { request_id: id } }, body: { decision, proof } });
  if (!res.data) throw new Error("decision failed");
  return "";
}
