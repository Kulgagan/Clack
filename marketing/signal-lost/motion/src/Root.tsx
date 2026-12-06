import React from "react";
import { Composition, Still } from "remotion";
import { Billboard } from "./Billboard";
import { Open, OPEN_FRAMES } from "./Open";
import { Drop, DROP_FRAMES, KeysAsk, KEYS_ASK_FRAMES, KeysDictate, KEYS_DICTATE_FRAMES, NoSignal, NOSIGNAL_FRAMES, Offline,
  OFFLINE_FRAMES } from "./Overlays";

export const FPS = 24, W = 1920, H = 804;
const comp = (id: string, component: React.FC, frames: number) =>
  <Composition id={id} component={component} durationInFrames={frames} fps={FPS} width={W} height={H} />;
export const Root: React.FC = () => <>
  <Still id="Billboard4K" component={Billboard} width={3840} height={1607} />
  <Still id="Billboard" component={Billboard} width={W} height={H} />
  {comp("Open", Open, OPEN_FRAMES)}
  {comp("NoSignal", NoSignal, NOSIGNAL_FRAMES)}
  {comp("KeysAsk", KeysAsk, KEYS_ASK_FRAMES)}
  {comp("KeysDictate", KeysDictate, KEYS_DICTATE_FRAMES)}
  {comp("Drop", Drop, DROP_FRAMES)}
  {comp("Offline", Offline, OFFLINE_FRAMES)}
</>;
