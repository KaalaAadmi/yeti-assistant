import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";

import { fakeCore, json, refusal } from "./fakeCore";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

const lamp: S["DeviceOut"] = { name: "Floor Lamp", domain: "light", state: "on", area: "Living Room", brightness: 30 };
const ROOMS: S["RoomOut"][] = [{ id: "l", ha_area_id: "l", name: "Living Room", private_to: null, access: [], devices: [lamp] }];
const NONE = { "GET /v1/approvals": () => json([]), "GET /v1/discord/link-requests": () => json([]) };

let sent: unknown[];

async function open(url: string, answer: () => Response = () => json({ text: "ok", fake: true, waiting_approval: false } satisfies S["HomeActionOut"])) {
  sent = [];
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  global.fetch = fakeCore({
    ...NONE,
    "GET /v1/home/rooms": () => json(ROOMS),
    "POST /v1/home/actions": (_u: URL, body: unknown) => {
      sent.push(body);
      return answer();
    },
  }).impl;
  await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers();
}

test("tapping a light on Home opens its screen", async () => {
  await open("/home");
  await fireEvent.press(await screen.findByLabelText("Adjust Floor Lamp"));
  expect(await screen.findByText("Living Room · through Home Assistant")).toBeTruthy();
});

test("a swatch, a preset, the switch and both sliders each send one action", async () => {
  await open("/light?name=Floor%20Lamp");
  await fireEvent.press(await screen.findByLabelText("Pink"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "light_set", name: "Floor Lamp", color: "deeppink" }));
  await fireEvent.press(screen.getByLabelText("Night light"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "light_set", name: "Floor Lamp", temperature: 2500, brightness: 5 }));

  const brightness = screen.getByLabelText("Brightness");
  await fireEvent(brightness, "layout", { nativeEvent: { layout: { width: 200 } } });
  const before = sent.length;
  await fireEvent(brightness, "responderMove", { nativeEvent: { locationX: 100 } });
  await new Promise((done) => setTimeout(done, 50));
  expect(sent).toHaveLength(before); // nothing is sent while the thumb is moving
  await fireEvent(brightness, "responderRelease", { nativeEvent: { locationX: 150 } });
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "light_set", name: "Floor Lamp", brightness: 75 }));

  await fireEvent.press(screen.getByLabelText("White"));
  const warmth = screen.getByLabelText("Warm to cool");
  await fireEvent(warmth, "accessibilityAction", { nativeEvent: { actionName: "increment" } });
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "light_set", name: "Floor Lamp", temperature: 2600 }));

  await fireEvent(screen.getByLabelText("Power"), "valueChange", false);
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "turn_off", name: "Floor Lamp" }));
});

test("a refusal is shown in core's words", async () => {
  await open("/light?name=Floor%20Lamp", () => refusal("You don't have access to that.", 400));
  await fireEvent.press(await screen.findByLabelText("Pink"));
  expect(await screen.findByText("You don't have access to that.")).toBeTruthy();
});

test("a light this person may not control is not shown", async () => {
  await open("/light?name=Nightstand%20Lamp");
  expect(await screen.findByText("You can't control that light.")).toBeTruthy();
});
